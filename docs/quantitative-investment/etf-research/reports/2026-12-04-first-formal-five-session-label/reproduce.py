"""Reproduce the first formal five-session label from verified portable evidence."""
import argparse
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, compare_verified_preseal, verify_session, verify_session_label
from build_observation_closeout import publication_catalog_at
from etf_research.policy_events import instant
from etf_research.publication import read, sha
from observation_decision_status import decision_row
from pack_observation_evidence import merge_packs, restore_ledger, verify

ENTRY = date(2026, 11, 30)
EXPECTATION = 'reports/2026-12-04-first-label-preseal/verification.json'


def run(project, pack):
    expectation_path = project/EXPECTATION
    expected = read(expectation_path)
    catalog = publication_catalog_at(project, read(project/CATALOG), expected['independentPublicManifestSha256'])
    interval = verify(pack)
    cut = instant(interval['asOf'])
    if instant(interval['after']) != instant(expected['independentPublicCutoff']):
        raise ValueError('The evidence interval must start at the pinned prior public cutoff')
    label_records = [row for row in read(pack/'index.json')['receipts'] if row['kind']=='labels']
    if len(label_records) != 1 or instant(label_records[0]['verifiedAt']) != cut:
        raise ValueError('Expected one formal label at the evidence interval end')

    with TemporaryDirectory(prefix='etf-first-formal-label-') as temporary:
        scratch = Path(temporary)
        public = audit(project, catalog, destination=scratch/'public')
        destination = scratch/'verified'
        merged = destination/'pack'
        merge_packs([scratch/'public/pack',pack], merged)
        root, store = destination/'ledger', merged/'archive'
        recovery = restore_ledger(merged,root)
        prior = cut-timedelta(microseconds=1)
        prior_decision = decision_row(root,store,ENTRY,prior,planned=True)
        before = verify_session_label(project,root,store,ENTRY,prior,prior_decision)
        if before['receipt'] is not None or before['readyAt'] is not None:
            raise ValueError('The label was visible before its verification time')
        proven = verify_session(project,destination,ENTRY,interval['asOf'])
        if (proven['status'] != 'eligible_inputs' or proven['decision']['reproducedFeatures'] != 10
                or len(proven['opening']['receipts']) != 2 or proven['opening']['issues']):
            raise ValueError('The first decision and both opening records must reproduce')
        label = proven['label']
        receipt = label['receipt']
        pointer = label_records[0]
        if (not receipt or receipt['archiveSha256'] != pointer['archive']
                or receipt['path']+'/receipt.json' != pointer['receipt']
                or instant(receipt['archiveVerifiedAt']) != cut
                or receipt['timerEvidence']['status'] != 'manager_clock_verified'):
            raise ValueError('The formal label does not match the scheduled archived receipt')
        comparison = compare_verified_preseal(root,expected,label,cut)
        comparison['expectationSha256'] = sha(expectation_path)
        return dict(schemaVersion=1, entryDay=str(ENTRY), nativeStatus=label['status'],
                    publicThrough=public['publishedThrough'], interval=interval, restored=recovery,
                    beforeArchive=dict(asOf=prior.isoformat(), status=before['status'], readyAt=before['readyAt']),
                    archive=receipt, accounting=label['accountingAudit'], comparison=comparison,
                    decision=proven['decision'], opening=proven['opening'],
                    sealedOutcome=label['reproducedPayload'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path.cwd())
    parser.add_argument('--pack', type=Path, default=Path(__file__).resolve().with_name('pack'))
    args = parser.parse_args()
    print(json.dumps(run(args.project.resolve(), args.pack.resolve()), ensure_ascii=False, allow_nan=False, indent=2))
