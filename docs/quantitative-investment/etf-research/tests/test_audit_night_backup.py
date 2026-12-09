from datetime import timedelta
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))

from audit_night_backup import receipt_coverage
from etf_research.policy_events import instant


class NightBackupReceiptTests(unittest.TestCase):
    def test_missing_at_cutoff_is_distinct_from_arriving_later(self):
        cutoff = instant('2026-12-09T22:20:00+08:00')
        before = cutoff - timedelta(microseconds=1)
        after = cutoff + timedelta(microseconds=1)
        prior = dict(receipt='prior', verifiedAt=before.isoformat(), archive='a'*64)
        omitted = dict(receipt='omitted', verifiedAt=cutoff.isoformat(), archive='b'*64)
        late = dict(receipt='late', verifiedAt=after.isoformat(), archive='c'*64)
        public = dict(asOf=cutoff.isoformat(), receipts=[prior])
        backup = dict(asOf=after.isoformat(), receipts=[late, prior, omitted])

        result = receipt_coverage(public, backup)

        self.assertEqual(result['matchingReceipts'], 1)
        self.assertEqual(result['readyButAbsentFromExport'], [omitted])
        self.assertEqual(result['readyAfterExportCutoff'], [late])

    def test_a_changed_public_receipt_is_rejected(self):
        cutoff = '2026-12-09T22:20:00+08:00'
        prior = dict(receipt='prior', verifiedAt=cutoff, archive='a'*64)
        public = dict(asOf=cutoff, receipts=[prior])
        backup = dict(asOf=cutoff, receipts=[dict(prior, archive='b'*64)])

        with self.assertRaisesRegex(ValueError, 'receipt index differs'):
            receipt_coverage(public, backup)
