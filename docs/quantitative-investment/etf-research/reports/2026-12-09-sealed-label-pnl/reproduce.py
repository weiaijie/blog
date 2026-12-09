"""Reconcile each comparison against the public chain that contains its formal label."""
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, verify_session_label
from build_observation_closeout import publication_catalog_at
from observation_decision_status import decision_row
from observation_label_accounting_audit import audit_label_accounting
from observation_label_pnl import label_pnl_attribution
from observation_sample_ledger import sample_ledger
from etf_research.policy_events import instant
from etf_research.publication import read


PUBLIC_MANIFEST = '97eb644e8ce2c6b6d6e847f3fbb5505b718d72e8a2d2192d6e4f1de2705055b6'
ENTRIES = tuple(map(date.fromisoformat, ('2026-11-30', '2026-12-01', '2026-12-02')))


def run(project):
    catalog = publication_catalog_at(project, read(project/CATALOG), PUBLIC_MANIFEST)
    with TemporaryDirectory(prefix='etf-label-pnl-') as temporary:
        restored = Path(temporary)/'evidence'
        publication = audit(project, catalog, destination=restored)
        root, store = restored/'ledger', restored/'pack/archive'
        observed = instant(publication['publishedThrough'])
        rows = []
        for entry in ENTRIES:
            decision = decision_row(root, store, entry, observed, planned=True)
            label = verify_session_label(project, root, store, entry, observed, decision)
            accounting = audit_label_accounting(project, root, store, entry, observed, decision, label)
            result = label_pnl_attribution(accounting)
            if result['status'] != 'reconciled':
                raise ValueError(f'The public formal label for {entry} did not reconcile')
            rows.append(dict(entryDay=str(entry), readyAt=label['readyAt'],
                             archiveSha256=accounting['labelArchiveSha256'], **result))
        counts = sample_ledger(root, store, observed)['assessments']
    return dict(schemaVersion=1, publication=publication, windows=rows, outOfSamplePairs=counts)


if __name__ == '__main__':
    project = Path(__file__).resolve().parents[2]
    print(json.dumps(run(project), ensure_ascii=False, allow_nan=False, indent=2))
