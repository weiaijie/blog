from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

import archive_evidence
from etf_research.evidence_archive import verify
from etf_research.publication import create


@unittest.skipUnless(sys.platform == 'linux', 'Ubuntu archive locks')
class ScheduledArchiveMirrorTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.project, self.store, self.destination = (base/name for name in ('project','archive','mirror'))
        create(self.project/'config/archive_inventory.json',dict(files=['public.json']))
        create(self.project/'public.json',dict(value='verified'))

    def capture_with_mirror(self):
        output = StringIO()
        args = ['archive_evidence.py','capture','--compress-manifest','--store',str(self.store),
                '--mirror-store',str(self.destination)]
        with (patch.object(sys,'argv',args),patch.object(archive_evidence,'ROOT',self.project),redirect_stdout(output)):
            status = archive_evidence.main()
        return status,json.loads(output.getvalue())

    def test_same_disk_mirror_failure_leaves_a_verified_primary_and_failure_receipt(self):
        code, captured = self.capture_with_mirror()
        self.assertEqual(code,archive_evidence.MIRROR_FAILED)
        self.assertFalse(self.destination.exists())
        snapshot = captured['snapshot']
        self.assertEqual(len(verify(self.store,snapshot)['files']),1)
        receipt = archive_evidence.mirror_status(self.store,snapshot)
        self.assertEqual(receipt,captured['mirror'])
        self.assertEqual(receipt['status'],'failed')
        self.assertIn('different filesystem',receipt['error'])

    def test_verified_mirror_uses_exact_new_snapshot_and_receipt_binds_the_manifest(self):
        filesystem = self.project.stat().st_dev
        other = SimpleNamespace(stat=lambda:SimpleNamespace(st_dev=filesystem+1))
        with patch.object(archive_evidence,'existing_directory',return_value=other):
            code,captured = self.capture_with_mirror()
        self.assertEqual(code,0)
        snapshot = captured['snapshot']
        self.assertEqual(verify(self.store,snapshot),verify(self.destination,snapshot))
        self.assertEqual(archive_evidence.mirror_status(self.store,snapshot),captured['mirror'])
        receipt = next((self.store/'mirror-receipts'/snapshot).glob('*.json'))
        receipt.write_bytes(receipt.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError,'Mirror receipt differs'):
            archive_evidence.mirror_status(self.store,snapshot)
