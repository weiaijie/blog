from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from audit_mof_policy_versions import audit
from etf_research.policy_events import instant
from etf_research.publication import create, read


PROJECT = Path(__file__).resolve().parents[1]
SNAPSHOTS = PROJECT / 'data/snapshots'
REPORTS = PROJECT / 'reports'
FIRST = (SNAPSHOTS / '20261209T110718Z-1d0c9c60-mof-shadow-policy',
         REPORTS / '2026-12-09-mof-policy-shadow-collector/archive-receipt.json')
SECOND = (SNAPSHOTS / '20261209T192615Z-17aefd90-mof-shadow-policy',
          REPORTS / '2026-12-10-mof-policy-version-timeline/archive-receipt.json')


class MofPolicyVersionAuditTests(unittest.TestCase):
    def test_repeated_body_appears_once_and_keeps_both_actual_receipts(self):
        first_ready = instant(read(FIRST[1])['agreementVerifiedAt'])
        second_ready = instant(read(SECOND[1])['agreementVerifiedAt'])
        microsecond = timedelta(microseconds=1)
        before = audit(PROJECT, [FIRST, SECOND], first_ready - microsecond)
        self.assertEqual(before['captures'], [])
        initial = audit(PROJECT, [SECOND, FIRST], second_ready - microsecond)
        current = audit(PROJECT, [SECOND, FIRST], second_ready)
        self.assertEqual((len(initial['captures']), len(current['captures'])), (1, 2))
        self.assertEqual(current['distinctVersions'], 1)
        self.assertFalse(current['admittedToFrozenInput'])
        document, = current['documents']
        version, = document['versions']
        self.assertEqual(version['firstArchiveAvailableAt'], first_ready.isoformat())
        self.assertEqual(len(version['receipts']), 2)
        first, second = version['receipts']
        self.assertEqual(version['firstBodyReceivedAt'], first['bodyReceivedAt'])
        self.assertEqual(version['latestBodyReceivedAt'], second['bodyReceivedAt'])
        self.assertLess(instant(second['checkedAt']), second_ready)
        self.assertEqual(version['reviewStatus'], 'reviewed_diagnostic')
        review, = version['reviews']
        self.assertEqual(review['sourceUrl'], document['url'])
        self.assertFalse(review['admittedToFrozenInput'])

    def test_mismatched_archive_receipt_is_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'receipt.json'
            receipt = dict(read(SECOND[1]), collectionManifestSha256='0' * 64)
            create(path, receipt)
            with self.assertRaisesRegex(ValueError, 'archive receipt differs'):
                audit(PROJECT, [(SECOND[0], path)], instant(receipt['agreementVerifiedAt']))

    def test_duplicate_archive_input_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate Ministry collection manifest'):
            audit(PROJECT, [FIRST, FIRST], instant(read(FIRST[1])['agreementVerifiedAt']))
