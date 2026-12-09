"""Verify each original financing input and its raw receipt and archive clocks."""

from datetime import date, datetime, time
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, margin_timing
from build_observation_closeout import publication_catalog_at
from observation_archive import archive_for_day, request_groups
from observation_decision_status import decision_row
from observation_margin_reconciliation import BUY_SHARE, read_capture
from observation_status import archive_index
from etf_research.evidence_archive import safe_path
from etf_research.observation_decision_receipt import DECISIONS, deadline
from etf_research.observation_slots import scheduled_slot
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha


PROJECT = Path(__file__).resolve().parents[2]
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'


def local(when):
    clock = when if isinstance(when, datetime) else instant(when)
    return clock.astimezone(TZ).isoformat()


def request_proof(name, row, folder):
    if (row['name'] != name or row['status'] != 200 or row['curl_exit'] != 0
            or sha(folder/(name+'.body')) != row['sha256']
            or instant(row['requested_at_utc']) > instant(row['receivedAt'])):
        raise ValueError(f'Raw Shanghai exchange response did not verify: {name}')
    return dict(name=name, url=row['url'], finalUrl=row['final_url'], httpStatus=row['status'],
                requestedAt=local(row['requested_at_utc']), receivedAt=local(row['receivedAt']),
                sha256=row['sha256'])


def missing_date_proofs(timing):
    return {name: dict(proof, receivedAt=local(proof['receivedAt']))
            for name, proof in timing['lastResponseMissingDate'].items()}


def capture_by_archive(records, archive):
    receipt, record = next((receipt, record) for receipt, record in records if receipt['archive'] == archive)
    return receipt, record


def check_day(root, store, config, entry, decision, timing, records):
    folder = safe_path(root, f'{DECISIONS}/{entry}/{decision["id"]}')
    inputs_file = folder/'records/inputs.json'
    inputs = read(inputs_file)
    anchor = date.fromisoformat(inputs['anchorDay'])
    cutoff = instant(inputs['evidenceCutoff'])
    cell = inputs['cells'][BUY_SHARE]
    if cell is None or cell['asOf'] != str(anchor) or cell['verified'] is not True:
        raise ValueError(f'Expected a verified financing input on {entry}')

    candidate, issue = archive_for_day(root, store, anchor, cutoff, config,
                                      recover_transport=inputs.get('transportRecoveryVersion') == 1)
    if issue or candidate['refs'] != cell['evidence']:
        raise ValueError(f'Original direct financing source does not match the sealed references on {entry}')
    archive, = [ref['sha256'] for ref in candidate['refs'] if ref['root'] == 'archive']
    receipt, record = capture_by_archive(records, archive)
    slot = scheduled_slot(record)
    if slot is None or slot.time() != time(8, 25):
        raise ValueError(f'Original input on {entry} was not from the regular morning slot: {slot}')

    value, received, checked, requests, source = request_groups(
        root, safe_path(root, candidate['id']), candidate, missing_only=False)['margin']
    raw = [request_proof(name, row, source) for name, row in requests.items()]
    capture = read_capture(root, receipt, record)
    margin = capture['margin']
    buying, turnover = map(Decimal, (margin['stockFinancingBuyCny'], capture['turnover']))
    first = timing['firstScheduledVerified']
    first_receipt, first_record = capture_by_archive(records, first['archiveSha256'])
    initial = capture if first_receipt['archive'] == archive else read_capture(root, first_receipt, first_record)
    first_value = Decimal(initial['margin']['financingBuyShare'])
    verified = instant(candidate['readyAt'])
    computed, sealed = map(instant, (inputs['computedAt'], decision['archivedAt']))
    last_raw = max(instant(row['receivedAt']) for row in raw)
    dependencies = {instant(clock) for clock in cell['dependencyReadyAt']}
    if (inputs['entryDay'] != str(entry) or
            buying/turnover != Decimal(value) or Decimal(value) != Decimal(cell['value']) or
            last_raw != instant(received) or last_raw != instant(cell['receivedAt']) or
            instant(checked) != instant(candidate['sse']['checkedAt']) or
            dependencies != {instant(checked), verified} or instant(cell['readyAt']) != computed or
            cutoff != instant(decision['startedAt']) or
            instant(first['readyAt']) > verified or
            not last_raw <= instant(checked) <= verified <= cutoff <= computed <= sealed <= deadline(entry)):
        raise ValueError(f'Financing value or chronology did not reconcile on {entry}')

    evening = datetime.combine(anchor, time(22, 20), TZ)
    return dict(anchorDay=str(anchor), entryDay=str(entry), eveningCutoffAt=evening.isoformat(),
                verifiedByEveningCutoff=instant(first['readyAt']) <= evening,
                firstScheduledArchive=dict(first, readyAt=local(first['readyAt']), plannedAt=local(first['plannedAt']),
                                           financingBuyShare=str(first_value),
                                           shareMatchesUsedArchive=first_value == Decimal(value)),
                lastHttp200MissingDate=missing_date_proofs(timing),
                source=dict(archiveSha256=archive, attempt=receipt['attempt'], scheduledAt=slot.isoformat(),
                            evidence=cell['evidence'], receivedAt=local(received), checkedAt=local(checked),
                            archiveVerifiedAt=local(verified), requests=raw, detailRows=len(capture['detail']),
                            stockFinancingBuyCny=str(buying), turnoverCny=str(turnover),
                            financingBuyShare=cell['value'],
                            balanceResidualCny=margin['balanceIdentity']['residualCny'],
                            reconciledFinancingNetCny=margin['reconciledFinancingNetCny']),
                decision=dict(archiveSha256=decision['archiveSha256'], receiptSha256=decision['receiptSha256'],
                              inputsSha256=sha(inputs_file), evidenceCutoffAt=local(cutoff),
                              computedAt=local(computed), archivedAt=local(sealed),
                              sealDeadlineAt=local(deadline(entry)),
                              archiveLeadSeconds=round((cutoff-verified).total_seconds(), 6)))


def reproduce():
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), MANIFEST)
    with TemporaryDirectory(prefix='etf-margin-clocks-') as directory:
        restored = Path(directory)/'verified'
        chain = audit(PROJECT, catalog, destination=restored)
        observed = instant(chain['publishedThrough'])
        root, store = restored/'ledger', restored/'pack/archive'
        config = read(root/'config/research_observation.json')
        timing = margin_timing(restored, observed.isoformat())
        records, issues = archive_index(root, store, config, observed, days=[r['day'] for r in timing['days']])
        days, unresolved = [], []
        for row in timing['days']:
            entry = date.fromisoformat(row['nextDecisionCutoffAt'][:10])
            decision = decision_row(root, store, entry, observed, planned=True)
            if decision['status'] != 'eligible_inputs':
                unresolved.append(dict(anchorDay=row['day'], entryDay=str(entry), decisionStatus=decision['status'],
                                       scheduledSealDeadlineAt=row['nextDecisionCutoffAt'],
                                       firstScheduledArchive=row['firstScheduledVerified'],
                                       lastHttp200MissingDate=missing_date_proofs(row), archiveIssues=row['archiveIssues']))
                continue
            days.append(check_day(root, store, config, entry, decision['latest'], row, records[row['day']]))
        return dict(schemaVersion=1, publishedThrough=local(observed), publishedManifestSha256=MANIFEST,
                    verifiedDecisions=len(days), rawVerifiedRequests=sum(len(row['source']['requests']) for row in days),
                    verifiedByEveningCutoff=sum(row['verifiedByEveningCutoff'] for row in days),
                    minimumArchiveLeadSeconds=min(row['decision']['archiveLeadSeconds'] for row in days),
                    maximumArchiveLeadSeconds=max(row['decision']['archiveLeadSeconds'] for row in days),
                    calendarUnknownYear=timing['calendarUnknownYear'],
                    archiveIssues=issues, days=days, unresolved=unresolved)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
