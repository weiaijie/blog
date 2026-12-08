"""Reproduce every completed five-session window at the pinned public cutoff."""

from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, verify_session
from build_observation_closeout import publication_catalog_at
from observation_decision_status import decision_row
from observation_label_status import label_row
from observation_sample_ledger import sample_ledger
from seal_observation_labels import LOG
from etf_research.observation_experiment import CAPITAL
from etf_research.policy_events import instant
from etf_research.publication import read


PUBLIC_MANIFEST = '97eb644e8ce2c6b6d6e847f3fbb5505b718d72e8a2d2192d6e4f1de2705055b6'
PUBLIC_CUTOFF = '2026-12-08T22:20:00.656876+08:00'


def case_summary(case):
    end = Decimal(case['marks'][-1])
    net = end - CAPITAL
    fees = Decimal(case['commission']) + Decimal(case['slippage'])
    return dict(endCny=str(end), netPnlCny=str(net), netReturn=case['terminalReturn'],
                maxDrawdown=case['maxDrawdown'], commissionCny=case['commission'],
                slippageCny=case['slippage'], totalCostCny=str(fees), orders=case['orders'])


def compare_mature_windows(project, restored, observed):
    root, store = restored/'ledger', restored/'pack/archive'
    rows = []
    for folder in sorted((root/LOG).iterdir()):
        entry = date.fromisoformat(folder.name)
        decision = decision_row(root, store, entry, observed, planned=True)
        current = label_row(root, store, entry, observed, decision)
        if current['status'] != 'evidence_complete':
            continue
        proof = verify_session(project, restored, entry, observed.isoformat())['label']
        receipt, payload = proof['receipt'], proof['reproducedPayload']
        ready = instant(proof['readyAt'])
        before = ready - timedelta(microseconds=1)
        previous = label_row(root, store, entry, before, decision)
        if (previous['readyAt'] is not None or previous['status']=='evidence_complete'
                or receipt['timerEvidence']['status'] != 'manager_clock_verified'):
            raise ValueError(f'Formal label clock failed for {entry}')
        cases = {allocation: {fee: case_summary(case) for fee, case in by_fee.items()}
                 for allocation, by_fee in payload['labels'].items()}
        differences = {fee: str(Decimal(mix['netPnlCny']) - Decimal(cases['bond_100'][fee]['netPnlCny']))
                       for fee, mix in cases['stock_bond_50_50'].items()}
        rows.append(dict(entryDay=str(entry), sessions=payload['sessions'], readyAt=proof['readyAt'],
                         beforeArchive=previous['status'], archiveSha256=receipt['archiveSha256'],
                         accountingAudit=proof['accountingAudit'], cases=cases,
                         stockBondMinusBondNetPnlCny=differences))
    return rows


def run(project):
    cutoff = instant(PUBLIC_CUTOFF)
    catalog = publication_catalog_at(project, read(project/CATALOG), PUBLIC_MANIFEST)
    with TemporaryDirectory(prefix='etf-mature-labels-') as temporary:
        restored = Path(temporary)/'evidence'
        recovery = audit(project, catalog, destination=restored)
        if instant(recovery['publishedThrough']) != cutoff:
            raise ValueError('Label comparison cutoff differs from the pinned public evidence')
        rows = compare_mature_windows(project, restored, cutoff)
        assessment = sample_ledger(restored/'ledger', restored/'pack/archive', cutoff)
    days = sorted({day for row in rows for day in row['sessions']})
    return dict(schemaVersion=1, publication=recovery, principalCny=str(CAPITAL),
                completedWindows=len(rows), uniqueHoldingSessions=days, windows=rows,
                outOfSamplePairs=assessment['assessments'])


if __name__ == '__main__':
    project = Path(__file__).resolve().parents[2]
    print(json.dumps(run(project), ensure_ascii=False, allow_nan=False, indent=2))
