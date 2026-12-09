"""Reconcile every sealed decision and its four data groups at the original cutoff."""

from collections import Counter
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from observation_baseline_audit import audit_baseline
from observation_decision_status import decision_row
from observation_fund_flow_audit import audit_fund_flows
from observation_margin_reconciliation import margin_reconciliation
from observation_policy_input_audit import audit_policy_input
from etf_research.evidence_archive import safe_path
from etf_research.observation_decision_receipt import DECISIONS, deadline
from etf_research.observation_experiment import BASE, GROUPS, VARIANTS
from etf_research.policy_events import TZ, instant
from etf_research.publication import read


PROJECT = Path(__file__).resolve().parents[2]
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'
INPUTS = set(BASE).union(*GROUPS.values())
POLICY = GROUPS['policy'][0]
MARGIN = GROUPS['margin'][0]


def clock_proofs(inputs, selected, entry):
    cutoff = instant(inputs['evidenceCutoff'])
    computed = instant(inputs['computedAt'])
    archived = instant(selected['archivedAt'])
    if not cutoff == instant(selected['startedAt']) <= computed <= archived <= deadline(entry):
        raise ValueError(f'Decision clock does not reconcile on {entry}')
    present = {}
    for name, cell in inputs['cells'].items():
        if cell is None:
            continue
        sources = [cell['receivedAt'], *cell['dependencyReadyAt']]
        if (max(map(instant, sources)) > cutoff or computed != instant(cell['readyAt'])
                or cell['verified'] is not True or cell['asOf'] != inputs['anchorDay']):
            raise ValueError(f'Input {name} is not bound to the original decision clock on {entry}')
        present[name] = {key:cell[key] for key in ('value','receivedAt','dependencyReadyAt','evidence')}
    available = {name:set(fields)<=present.keys() for name, fields in VARIANTS.items()}
    if selected['availableVariants'] != available or set(selected['featureGaps']) != INPUTS-present.keys():
        raise ValueError(f'Input availability differs from the archived decision on {entry}')
    return present


def verify_decision(restored, observed, baseline, funds, margin):
    root, store = restored/'ledger', restored/'pack/archive'
    day = baseline['entryDay']
    entry = date.fromisoformat(day)
    selected = decision_row(root, store, entry, observed, planned=True, details=True)['latest']
    inputs = read(safe_path(root, f'{DECISIONS}/{day}/{selected["id"]}/records/inputs.json'))
    verified = clock_proofs(inputs, selected, entry)
    policy = audit_policy_input(PROJECT, restored, entry, observed)
    margin_proof = margin['decision']
    archive = selected['archiveSha256']
    cutoff = instant(inputs['evidenceCutoff'])
    if (any(row['decisionArchive']!=archive for row in (baseline, funds, policy))
            or any(instant(clock)!=cutoff for clock in (baseline['evidenceCutoff'],funds['cutoff'],
                                                         policy['evidenceCutoff']))
            or margin_proof.get('decisionArchiveSha256')!=archive or margin['day']!=inputs['anchorDay']):
        raise ValueError(f'The four input audits concern different decisions on {day}')
    recomputed = {name for name, cell in baseline['cells'].items() if cell['status']=='reproduced'}
    for cell in funds['funds']:
        if cell['status']=='reproduced':
            if cell['navValuationOn']!=inputs['anchorDay'] or (cell['symbol']=='511010'
                    and cell['navPcfEffectiveOn']!=day):
                raise ValueError(f'Fund disclosure refers to a different session on {day}')
            recomputed.add(cell['feature'])
    event_count = policy.get('eventCount')
    if policy['policyStatus']=='complete':
        if event_count is None or Decimal(verified[POLICY]['value']) != event_count:
            raise ValueError(f'Policy count differs from the sealed input on {day}')
        recomputed.add(POLICY)
    if margin_proof['status']=='reproduced':
        if Decimal(margin_proof['value'])!=Decimal(verified[MARGIN]['value']):
            raise ValueError(f'Financing buy share differs from the sealed input on {day}')
        recomputed.add(MARGIN)
    if recomputed != verified.keys():
        raise ValueError(f'The four original-source audits did not reproduce every sealed input on {day}')
    return dict(day=day, anchorDay=inputs['anchorDay'], evidenceCutoff=inputs['evidenceCutoff'],
                computedAt=inputs['computedAt'], archivedAt=selected['archivedAt'], deadline=deadline(entry).isoformat(),
                decisionArchive=archive, decisionReceipt=selected['receiptSha256'],
                availableVariants=selected['availableVariants'], featureGaps=selected['featureGaps'], cells=verified,
                policy=dict(status=policy['policyStatus'], eventCount=event_count,
                            coveredIntervals=policy.get('coveredIntervals'), expectedIntervals=policy.get('expectedIntervals'),
                            reviewedEventIds=policy.get('observedReviewedEventIds'), slotStatuses=policy.get('statusCounts')),
                financing=dict(verifiedSourceArchives=margin_proof['matchedArchives'], balanceResidualCny=margin['balanceResidualCny']))


def reproduce():
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), MANIFEST)
    with TemporaryDirectory(prefix='etf-original-cutoff-inputs-') as directory:
        restored = Path(directory)/'verified'
        chain = audit(PROJECT, catalog, destination=restored)
        observed = instant(chain['publishedThrough']).astimezone(TZ)
        baseline = audit_baseline(PROJECT, restored, observed)['decisions']
        funds = {row['entryDay']:row for row in audit_fund_flows(restored, observed)['decisions']}
        financing = {row['decision'].get('entryDay'):row
                     for row in margin_reconciliation(restored, observed)['days']}
        days = [verify_decision(restored, observed, row, funds[row['entryDay']], financing[row['entryDay']])
                for row in baseline if row['decisionStatus']=='eligible_inputs']
    counts = Counter(name for day in days for name in day['cells'])
    return dict(schemaVersion=1, publishedThrough=observed.isoformat(), publishedManifestSha256=MANIFEST,
                decisionDays=len(days), verifiedCells=sum(counts.values()), cellsByName=dict(counts),
                policyStates=dict(Counter(row['policy']['status'] for row in days)), decisions=days)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
