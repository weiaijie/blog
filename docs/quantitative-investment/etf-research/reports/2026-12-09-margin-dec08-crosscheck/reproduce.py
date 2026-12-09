"""Cross-check the sealed December 8 margin and fund data against dated disclosures."""

import argparse
from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path

from xlrd import open_workbook

from audit_sse_margin_workbook import audit as audit_workbook
from observation_archive import archive_for_day
from observation_decision_status import decision_row
from observation_fund_flow_audit import audit_fund_cell
from observation_margin_reconciliation import BUY_SHARE, decision_evidence, decompose, read_capture
from observation_status import archive_index
from etf_research.baselines import SYMBOLS
from etf_research.observation_decision_receipt import DECISIONS
from etf_research.observation_experiment import GROUPS
from etf_research.observation_slots import scheduled_slot
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle


PROJECT = Path(__file__).resolve().parents[2]
SNAPSHOTS = PROJECT / 'data/snapshots'
NEW = '20261209T093202Z-sse-margin-workbooks-recheck'
OLD = '20261208T160946Z-sse-margin-workbooks'
PRIOR, DAY, ENTRY = (date(2026, 12, day) for day in (7, 8, 9))


def workbook_receipt(folder, day):
    key = 'margin_overview_' + day.strftime('%Y%m%d')
    attempt, = [row for row in read(folder/'requests.json') if row['name'] == key]
    if (sha(folder/(key+'.body')) != attempt['sha256']
            or instant(attempt['receivedAt']) < instant(attempt['requested_at_utc'])):
        raise ValueError('Workbook bytes or receipt clocks do not verify')
    return {field: attempt[field] for field in ('status', 'url', 'requested_at_utc', 'receivedAt', 'sha256')}


def reproduce(root, store, snapshot):
    verify_bundle(snapshot)
    verify_bundle(SNAPSHOTS/OLD)
    latest = {day: workbook_receipt(snapshot, day) for day in (PRIOR, DAY, ENTRY)}
    initial = workbook_receipt(SNAPSHOTS/OLD, DAY)
    prior_reference = workbook_receipt(SNAPSHOTS/OLD, PRIOR)
    if (initial['status'] != 404 or latest[DAY]['status'] != 200 or latest[ENTRY]['status'] != 404
            or latest[PRIOR]['sha256'] != prior_reference['sha256']):
        raise ValueError('Dated workbooks do not match the saved availability observations')

    observed = max(instant(row['receivedAt']) for row in latest.values())
    config = read(root/'config/research_observation.json')
    decisions = decision_row(root, store, ENTRY, observed, planned=True)
    if decisions['status'] != 'eligible_inputs':
        raise ValueError('Expected the sealed December 9 decision')
    decision = decisions['latest']
    decision_folder = root/DECISIONS/str(ENTRY)/decision['id']
    inputs = read(decision_folder/'records/inputs.json')
    cell = inputs['cells'][BUY_SHARE]
    cutoff = instant(inputs['evidenceCutoff'])
    if observed < instant(decision['archivedAt']) or instant(latest[DAY]['receivedAt']) <= cutoff:
        raise ValueError('Workbook recheck must follow the original decision cutoff')

    records, _ = archive_index(root, store, config, cutoff, days=(PRIOR, DAY))
    listed = {item['sha256'] for item in cell['evidence'] if item['root'] == 'archive'}
    receipt, record = next((receipt, record) for receipt, record in records[str(DAY)]
                           if receipt['forwardEligible'] and receipt['archive'] in listed)
    prior_receipt, prior_record = next((receipt, record) for receipt, record in records[str(PRIOR)]
                                       if scheduled_slot(record) and record['coverage']['market']['margin'])
    current = read_capture(root, receipt, record)
    previous = read_capture(root, prior_receipt, prior_record)
    ready = instant(current['archivedAt'])
    before, _ = archive_index(root, store, config, ready-timedelta(microseconds=1), days=(DAY,))
    prior_version_receipt, prior_version = before[str(DAY)][-1]
    check = decision_evidence(root, store, DAY, ENTRY, [current], observed)
    buy_share = Decimal(current['margin']['stockFinancingBuyCny']) / Decimal(current['turnover'])
    source_ready = max(map(instant, (cell['receivedAt'], *cell['dependencyReadyAt'])))
    computed = instant(inputs['computedAt'])
    if (scheduled_slot(record) is None or prior_version['coverage']['market']['margin'] is not None
            or check['status'] != 'reproduced' or buy_share != Decimal(cell['value'])
            or instant(cell['readyAt']) != computed
            or not ready <= source_ready <= cutoff <= computed <= instant(decision['archivedAt'])
                       <= instant(inputs['deadline'])):
        raise ValueError('Official source version, archive or input clock does not reconcile')

    source, _ = archive_for_day(root, store, DAY, cutoff, config,
                                recover_transport=inputs.get('transportRecoveryVersion') == 1)
    funds = [audit_fund_cell(root, store, config, DAY, source, symbol, name, inputs['cells'][name])
             for symbol, name in zip(SYMBOLS, GROUPS['etf'], strict=True)]
    workbooks = [audit_workbook(snapshot, store, item['archive'], item['day'], open_workbook)
                 for item in (previous, current)]

    return dict(schemaVersion=1, asOf=observed.isoformat(), snapshot=snapshot.name,
                snapshotManifestSha256=sha(snapshot/'manifest.json'), firstWorkbookMiss=initial,
                currentWorkbookRequests={str(day): evidence for day, evidence in latest.items()},
                workbooks=workbooks, sealedMargin=current['margin'], turnoverCny=current['turnover'],
                balanceDecomposition=decompose(current, previous),
                originalSourceState=dict(archiveSha256=prior_version_receipt['archive'],
                                         archivedAt=prior_version_receipt['archiveVerifiedAt'], margin='missing'),
                recapture=dict(archiveSha256=current['archive'], archivedAt=current['archivedAt'],
                               scheduledSlot=str(scheduled_slot(record))),
                decision=dict(cutoff=inputs['evidenceCutoff'], marginSourcesReadyAt=source_ready.isoformat(),
                              computedAt=inputs['computedAt'], archivedAt=decision['archivedAt'],
                              receiptSha256=decision['receiptSha256'], margin=check, etf=funds))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--observation-root', type=Path, required=True)
    parser.add_argument('--archive-store', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, default=SNAPSHOTS/NEW)
    args = parser.parse_args()
    print(json.dumps(reproduce(args.observation_root.resolve(), args.archive_store.resolve(), args.snapshot.resolve()),
                     ensure_ascii=False, indent=2, allow_nan=False))
