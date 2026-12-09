from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from audit_publication_progress import audit, classify, expected_batch, independent_catalog


class PublicationProgressTests(unittest.TestCase):
    def test_storage_and_registration_states_are_separate(self):
        files = {'source.body':'source'}
        cases = (
            (None, None, None, False, 'awaiting_publication'),
            ('source', None, None, True, 'awaiting_publication'),
            ('source', None, None, False, 'awaiting_readback'),
            ('source', None, 'proof', False, 'receipt_not_published'),
            ('source', 'proof', None, False, 'remote_receipt_not_installed'),
            ('source', 'proof', 'proof', False, 'verified'),
            ('source', 'modified', 'proof', False, 'evidence_conflict'),
            ('modified', 'proof', 'proof', False, 'evidence_conflict'),
        )
        for source, proof, local, pending, state in cases:
            with self.subTest(state=state):
                observed = {'source.body':source,'receipt.json':proof}
                result = classify(files,observed,'receipt.json',local,catalog_pending=pending)
                self.assertEqual(result['status'],state)
                self.assertEqual(result['missingFiles'],['source.body'] if source is None else [])
                self.assertEqual(bool(result['conflictingFiles']),state=='evidence_conflict')

    def test_catalog_must_match_the_host_prefix_including_the_legacy_layout(self):
        seed = dict(pack='reports/seed',manifestSha256='seed')
        legacy = dict(batchId='first',pack='reports/legacy/pack',receipt='reports/legacy/batch-receipt.json',
                      manifestSha256='first-hash', files={'reports/legacy/batch-receipt.json':'first-receipt'})
        new_path = 'reports/research-observation-publication/batches/second/receipt.json'
        upcoming = dict(batchId='second',pack='reports/research-observation-publication/batches/second/pack',
                        receipt=new_path,manifestSha256='second-hash',files={new_path:'second-receipt'})
        remote = dict(schemaVersion=1,seed=seed,batches=[expected_batch(legacy)],
                      head=dict(batchId='first',manifestSha256='first-hash'))

        def compare(value, live):
            raw = json.dumps(value).encode()
            with patch('audit_publication_progress.subprocess.check_output',return_value=raw):
                return independent_catalog(ROOT,'a'*40,sha256(raw).hexdigest(),seed,live)

        checked = compare(remote,[legacy,upcoming])
        self.assertEqual(checked['status'],'prefix_verified')
        self.assertEqual(checked['pendingBatchIds'],['second'])
        self.assertEqual(compare(remote,[])['status'],'host_inventory_behind')
        changed = deepcopy(remote)
        changed['batches'][0]['receiptSha256'] = 'other'
        self.assertEqual(compare(changed,[legacy])['status'],'catalog_conflict')
        malformed = dict(remote,batches=None)
        self.assertEqual(compare(malformed,[legacy])['status'],'catalog_conflict')

    def test_reports_clock_order_separately_from_byte_verification(self):
        commit = 'a'*40
        captured = dict(observedAt='2026-12-10T01:00:42+08:00')
        with (patch('audit_publication_progress.fetch_public_tip',return_value=commit),
              patch('audit_publication_progress.require_public_ancestor'),
              patch('audit_publication_progress.audit_commit',return_value={'status':'verified'}),
              patch('audit_publication_progress.datetime') as clock):
            clock.now.return_value = datetime(2026,12,9,17,tzinfo=timezone.utc)
            result = audit(ROOT,captured,'origin')
        self.assertEqual(result['clockOrder'],'inventory_clock_ahead')
        self.assertEqual(result['results'],[{'status':'verified'}])


if __name__ == '__main__':
    unittest.main()
