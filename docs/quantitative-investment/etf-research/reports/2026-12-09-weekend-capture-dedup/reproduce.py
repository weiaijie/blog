"""Distinguish repeated official captures from new trading and training samples."""

from collections import Counter
from datetime import date
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from observation_archive import archive_for_day, open_attempt, request_groups
from observation_inputs import date_context
from observation_sample_ledger import sample_ledger
from observation_training_coverage import training_coverage
from etf_research.admission import catalog_rows
from etf_research.evidence_archive import safe_path
from etf_research.observation_decision_receipt import DECISIONS
from etf_research.observation_experiment import GROUPS
from etf_research.observation_slots import scheduled_slot
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'
POLL_AUDIT = REPORT.parent/'2026-12-09-observation-retry-continuity/verification.json'
FIELDS = ('previousShares', 'totalShares', 'previousUnitNav', 'unitNav', 'relativeIntensity')
FEATURE_IDENTITIES = dict(margin=GROUPS['margin'][0], **dict(zip(('510300','511010'), GROUPS['etf'], strict=True)))


def normalized_sha(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read_poll(root, store, config, row):
    target = row['scheduledCollection']['target']
    day = row['targetDay']
    folder = safe_path(root, f'reports/research-observation/runs/{day}/{target["attempt"]}')
    original = open_attempt(root, store, folder, config)
    slot = scheduled_slot(read(folder/'result.json'))
    if (original['refs'][-1]['sha256'] != target['archiveSha256'] or
            instant(original['readyAt']) != instant(target['archiveVerifiedAt']) or
            slot is None or str(slot.date()) != row['day'] or row['optionalRetry']['state'] != 'already_qualified'):
        raise ValueError(f'Polling run did not match its authenticated evidence on {row["day"]}')
    proof_groups = {}
    for group, (value, _, _, requests, source) in request_groups(root, folder, original, missing_only=False).items():
        if group == 'turnover':
            continue
        bodies = {name: req['sha256'] for name, req in requests.items()}
        if any(sha(source/(name+'.body')) != digest for name, digest in bodies.items()):
            raise ValueError(f'Unverified source body on {row["day"]}: {group}')
        proof = dict(value=value, bodies=bodies)
        if group != 'margin':
            catalog = read(source/(f'catalog_{group}.body'))
            notices = catalog_rows(catalog, group)
            rows = catalog['result']
            non_sequence = {row['URL']: {key: val for key, val in row.items() if key != 'NUM'} for row in rows}
            page_meta = {key: val for key, val in catalog['pageHelp'].items() if key != 'data'}
            proof['normalizedNotices'] = dict(count=len(notices), admissionSha256=normalized_sha(notices),
                                              noticeFieldsExcludingSequenceSha256=normalized_sha(non_sequence))
            proof['catalogFields'] = {name: normalized_sha(field) for name, field in sorted(catalog.items())
                                      if name != 'pageHelp'}
            proof['catalogFields'].update(pageMetadata=normalized_sha(page_meta),
                                          pageData=normalized_sha(catalog['pageHelp']['data']))
        proof_groups[group] = proof
    if proof_groups.keys() != FEATURE_IDENTITIES.keys():
        raise ValueError(f'Required source group missing on {row["day"]}')
    funds = {row['symbol']: {key: row[key] for key in FIELDS} for row in original['policyEtf']['etf']}
    market = original['sse']
    return dict(pollDay=row['day'], tradingDay=row['exchangeSession'], scheduledAt=slot.isoformat(),
                archiveVerifiedAt=instant(original['readyAt']).astimezone(TZ).isoformat(),
                archiveSha256=target['archiveSha256'], attempt=target['attempt'],
                sourceGroups=proof_groups, funds=funds, turnoverCny=market['turnoverCny'], margin=market['margin'])


def turnover_sources(root, store, config, entry, inputs):
    cutoff = instant(inputs['evidenceCutoff'])
    calendar = date_context(PROJECT, date.fromisoformat(entry), cutoff)
    cell = inputs['cells']['turnover20']
    if list(map(str, calendar)) != inputs['lookbackSessions'] or cell is None:
        raise ValueError(f'Unverified lookback in the original decision on {entry}')
    observations = Counter(Path(ref['path']).parts[-3] for ref in cell['evidence'] if ref['root'] == 'observations')
    if any(count != 1 or day not in inputs['lookbackSessions'] for day, count in observations.items()):
        raise ValueError(f'Repeated or non-trading source in the turnover lookback on {entry}')
    selected = {}
    for day in observations:
        source, issue = archive_for_day(root, store, date.fromisoformat(day), cutoff, config,
                                        recover_transport=inputs.get('transportRecoveryVersion') == 1)
        if issue or not all(item in cell['evidence'] for item in source['refs']):
            raise ValueError(f'Turnover references a different archive for {day} on {entry}')
        selected[day] = source['refs'][-1]['sha256']
    return selected


def check_weekend(anchor, captures, decisions, ledger):
    first, second, used = captures
    entry = used['pollDay']
    decision_row, inputs, _ = decisions[entry]
    if (any(row['tradingDay'] for row in (first, second)) or not used['tradingDay'] or
            inputs['anchorDay'] != anchor or len({row['archiveSha256'] for row in captures}) != 3 or
            ledger['anchorDay'] != anchor or
            ledger['anchorQualification']['firstQualified']['archiveSha256'] != first['archiveSha256']):
        raise ValueError(f'Trading day, decision anchor or archive chronology does not match {anchor}')
    for group, feature in FEATURE_IDENTITIES.items():
        cell = inputs['cells'][feature]
        referenced = {item['sha256'] for item in cell['evidence'] if item['root'] == 'archive'}
        if referenced != {used['archiveSha256']} or cell['value'] != used['sourceGroups'][group]['value']:
            raise ValueError(f'{group} decision did not use the original weekday capture for {anchor}')
    equal = {}
    for group in FEATURE_IDENTITIES:
        initial = first['sourceGroups'][group]
        equal[group] = dict(sameAllValues=all(row['sourceGroups'][group]['value'] == initial['value'] for row in captures),
                            matchingRawRequests=[name for name, digest in initial['bodies'].items()
                                                 if all(row['sourceGroups'][group]['bodies'].get(name) == digest
                                                        for row in captures)])
        if group != 'margin':
            entries = [row['sourceGroups'][group] for row in captures]
            fields = set().union(*(proof['catalogFields'] for proof in entries))
            equal[group].update(sameNormalizedNotices=all(proof['normalizedNotices']==initial['normalizedNotices']
                                                          for proof in entries),
                                changingCatalogFields=sorted(name for name in fields
                                    if len({proof['catalogFields'].get(name) for proof in entries})>1))
    consumers = [day for day, (_, _, sources) in decisions.items() if anchor in sources]
    if any(decisions[day][2][anchor] != used['archiveSha256'] for day in consumers):
        raise ValueError(f'An original turnover lookback used a different archive for {anchor}')
    return dict(anchorDay=anchor, decisionDay=entry, decisionArchiveSha256=decision_row['archiveSha256'],
                decisionCutoff=inputs['evidenceCutoff'], turnoverLookbackConsumers=consumers,
                sameFinancingFields=all(row['margin'] == first['margin'] for row in captures),
                sameFundBasis=all(row['funds'] == first['funds'] for row in captures),
                comparison=equal, captures=captures)


def reproduce():
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), MANIFEST)
    with TemporaryDirectory(prefix='etf-weekend-source-audit-') as temporary:
        restored = Path(temporary)/'verified'
        chain = audit(PROJECT, catalog, destination=restored)
        root, store = restored/'ledger', restored/'pack/archive'
        observed = instant(chain['publishedThrough'])
        config = read(root/'config/research_observation.json')
        polls = read(POLL_AUDIT)
        if polls['manifestSha256'] != MANIFEST or instant(polls['publishedThrough']) != observed:
            raise ValueError('Polling audit and evidence archive have different cutoffs')
        ledger = sample_ledger(root, store, observed)
        rows = {row['day']: row for row in ledger['rows']}
        training = training_coverage(root, store, observed)
        training_days = [row['entryDay'] for row in training['rows']]
        if training_days != sorted(set(training_days)) or set(training_days)-rows.keys():
            raise ValueError('Training coverage repeats a day or falls outside the verified study calendar')
        decisions = {}
        for entry, row in rows.items():
            state = row['decision']
            if state['status'] != 'eligible_inputs':
                continue
            decision = state['latest']
            inputs = read(safe_path(root, f'{DECISIONS}/{entry}/{decision["id"]}/records/inputs.json'))
            decisions[entry] = (decision, inputs, turnover_sources(root, store, config, entry, inputs))

        repeated = Counter(row['targetDay'] for row in polls['rows'])
        weekends = []
        for anchor, count in repeated.items():
            if count <= 1:
                continue
            group = [row for row in polls['rows'] if row['targetDay'] == anchor]
            captures = [read_poll(root, store, config, row) for row in group]
            closed_days = {row['pollDay'] for row in captures if not row['tradingDay']}
            if closed_days & (rows.keys() | set(training_days)):
                raise ValueError(f'A market-closed date entered decision or training evidence for {anchor}')
            weekends.append(check_weekend(anchor, captures, decisions, rows[captures[-1]['pollDay']]))
        return dict(schemaVersion=1, publishedThrough=chain['publishedThrough'], publishedManifestSha256=MANIFEST,
                    pollingEvidenceSha256=sha(POLL_AUDIT), studyOrigin=ledger['studyOrigin'],
                    sealedDecisionDays=len(decisions), completeLabels=sum(row['label']['status']=='evidence_complete'
                                                                         for row in rows.values()),
                    trainingCoverage=training['comparisons'], assessmentPairs=ledger['assessments'],
                    distinctTurnoverArchiveDaysByDecision={day:len(values) for day, (_, _, values) in decisions.items()},
                    weekends=weekends)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
