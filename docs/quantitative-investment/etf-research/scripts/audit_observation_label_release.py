"""Verify a formal label from its original timer, a portable evidence interval and public history."""
from datetime import date, timedelta
from hashlib import sha256
import json
from tempfile import TemporaryDirectory
from pathlib import Path

from audit_observation_repository import CATALOG, audit, compare_verified_preseal, verify_session
from build_observation_closeout import publication_catalog_at
from observation_decision_status import decision_row
from observation_label_accounting_audit import audit_label_accounting
from observation_label_pnl import label_pnl_attribution
from observation_label_run_audit import completed_label_slot
from observation_label_status import label_row
from observation_sample_ledger import sample_ledger
from observation_training_coverage import training_coverage
from pack_observation_evidence import merge_packs, restore_ledger, verify
from etf_research.policy_events import instant
from etf_research.publication import read


def label_training_summary(report, entry):
    target, = [row for row in report['rows'] if row['entryDay'] == str(entry)]
    return dict(minimumTrainingDays=report['minimumTrainingDays'],
                readyDays={group: values['readyTrainingDays'] for group, values in report['comparisons'].items()},
                entry=target)


def label_release(project, expectation_path, pack, journal, journal_cutoff):
    expectation_bytes = expectation_path.read_bytes()
    expected = json.loads(expectation_bytes)
    if expected['schemaVersion'] != 2:
        raise ValueError('Formal label release requires a pre-seal expectation with its own evidence cutoff')
    entry = date.fromisoformat(expected['entryDay'])
    maturity = date.fromisoformat(expected['holdingDays'][-1])
    run = completed_label_slot(journal, maturity, journal_cutoff)
    original, = [row for row in run['results'] if row['entryDay'] == str(entry)]
    if original['status'] != 'evidence_complete':
        raise ValueError('The original label did not pass the evidence gate')

    interval = verify(pack)
    ready = instant(original['archiveVerifiedAt'])
    after = instant(expected['independentPublicCutoff'])
    if instant(interval['after']) != after or instant(interval['asOf']) != ready:
        raise ValueError('The label interval must link the public cutoff to the verified receipt')
    label_pointer, = [row for row in read(pack/'index.json')['receipts']
                      if row['receipt'] == original['path']+'/receipt.json']
    if label_pointer['archive'] != original['archiveSha256'] or instant(label_pointer['verifiedAt']) != ready:
        raise ValueError('The portable label disagrees with its original process output')

    catalog = publication_catalog_at(project, read(project/CATALOG), expected['independentPublicManifestSha256'])
    with TemporaryDirectory(prefix='etf-formal-label-') as temporary:
        working = Path(temporary)
        public = audit(project, catalog, destination=working/'public')
        if instant(public['publishedThrough']) != after:
            raise ValueError('The restored public chain differs from the expected preceding cutoff')
        merged = working/'verified/pack'
        merge_packs([working/'public/pack', pack], merged)
        root, store = merged.parent/'ledger', merged/'archive'
        recovery = restore_ledger(merged, root)
        before = ready-timedelta(microseconds=1)
        prior_decision = decision_row(root, store, entry, before, planned=True)
        prior = label_row(root, store, entry, before, prior_decision, details=True)
        if prior['readyAt'] is not None or (prior['latest'] or {}).get('results') is not None:
            raise ValueError('A label result was visible before its archived readiness')
        replay = verify_session(project, merged.parent, entry, ready.isoformat())
        label = replay['label']
        if label['receipt'] != original or label['status'] != 'evidence_complete':
            raise ValueError('The restored label differs from the scheduled and verified archive')
        if len(replay['opening']['receipts']) != 2 or replay['opening']['issues']:
            raise ValueError('The two ETF opening records could not be verified')
        comparison = dict(compare_verified_preseal(root, expected, label, ready),
                          expectationSha256=sha256(expectation_bytes).hexdigest())
        if comparison['status'] != 'matched':
            raise ValueError('Formal label and pre-seal accounting did not match: '+
                             json.dumps(comparison, ensure_ascii=False, allow_nan=False))
        decision = decision_row(root, store, entry, ready, planned=True)
        accounting = audit_label_accounting(project, root, store, entry, ready, decision, label)
        attribution = label_pnl_attribution(accounting)
        if attribution['status'] != 'reconciled':
            raise ValueError('The sealed label did not reconcile with the independent accounting')
        training = [label_training_summary(training_coverage(root, store, wall), entry) for wall in (before, ready)]
        pairs = sample_ledger(root, store, ready)['assessments']
    return dict(schemaVersion=1, entryDay=str(entry), process=run, interval=interval, restored=recovery,
                beforeArchive=dict(asOf=before.isoformat(), status=prior['status'], readyAt=prior['readyAt']),
                accounting=label['accountingAudit'], comparison=comparison,
                opening=replay['opening'], label=label['reproducedPayload'], attribution=attribution,
                firstFoldTraining=training, outOfSamplePairs=pairs)
