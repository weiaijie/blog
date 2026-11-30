from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from prepare_forward_failures import stage_failures
from etf_research.publication import read

DAY = date(2026, 11, 30)
FIRST = datetime.fromisoformat('2026-11-30T08:10:03.672393+00:00')
LAST = datetime.fromisoformat('2026-11-30T08:14:11.270689+00:00')
PROOF = ROOT / 'reports/2026-11-30-initial-forward-attempts/attempts.json'


class PrepareForwardFailuresTests(unittest.TestCase):
    def test_first_receipt_visible_only_after_finish(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'stage'
            before = stage_failures(ROOT, output, DAY, FIRST - timedelta(microseconds=1))
            self.assertEqual(before['status'], 'no_failed_daily_receipts')
            self.assertFalse(output.exists())
            report = stage_failures(ROOT, output, DAY, FIRST)
            self.assertEqual(report['status'], 'prepared')
            self.assertEqual([r['finishedAt'] for r in report['attempts']], [FIRST.isoformat()])

    def test_failed_runs_preserve_original_bytes_and_no_active_pointer(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'stage'
            report = stage_failures(ROOT, output, DAY, LAST)
            proof = read(PROOF)['attempts']
            self.assertEqual([r['operation'] for r in report['attempts']], [r['operation'] for r in proof])
            self.assertEqual(len(report['fileSha256']),120)
            self.assertFalse((output / 'project/config/active_run.json').exists())
            for name, expected in report['fileSha256'].items():
                captured = (output / 'project' / name).read_bytes()
                self.assertEqual(captured, (ROOT / name).read_bytes())
                self.assertEqual(sha256(captured).hexdigest(), expected)
            self.assertEqual(read(output / 'preparation.json'), report)

    def test_modified_failure_record_cannot_be_staged(self):
        item = read(PROOF)['attempts'][0]
        with TemporaryDirectory() as tmp:
            root, output = Path(tmp) / 'source', Path(tmp) / 'stage'
            for name in (item['operation'], item['bundle']):
                copytree(ROOT / name, root / name)
            path = root / item['bundle'] / 'failure.json'
            path.write_bytes(path.read_bytes().replace(b'false',b'true'))
            with self.assertRaisesRegex(ValueError,'Inconsistent scheduled failure'):
                stage_failures(root, output, DAY, FIRST)
            self.assertFalse(output.exists())
