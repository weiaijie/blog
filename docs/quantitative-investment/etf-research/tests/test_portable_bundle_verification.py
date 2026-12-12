import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from etf_research.archived_bundle import verify_archived_bundle


class PortableBundleVerificationTests(unittest.TestCase):
    def test_existing_manifests_verify_without_rewriting(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            child = folder / 'primary' / 'sample.body'
            child.parent.mkdir()
            child.write_bytes(b'archived\r\n')
            digest = hashlib.sha256(child.read_bytes()).hexdigest()
            # Keep the portable Ubuntu form and the verifier's previous native form.
            for name in {'primary/sample.body', str(child.relative_to(folder))}:
                with self.subTest(name=name):
                    blob = json.dumps({name: digest}, indent=4).encode()
                    manifest = folder / 'manifest.json'
                    manifest.write_bytes(blob)
                    verify_archived_bundle(folder)
                    self.assertEqual(manifest.read_bytes(), blob)

    def test_exact_nested_file_set_and_digests_are_required(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'primary').mkdir()
            child = folder / 'primary' / 'sample.body'
            child.write_bytes(b'original')
            manifest = folder / 'manifest.json'
            digest = hashlib.sha256(b'original').hexdigest()
            manifest.write_text(json.dumps({'primary/sample.body': digest}), encoding='utf-8')
            extra = child.with_name('extra.body')
            extra.write_bytes(b'original')
            with self.assertRaisesRegex(ValueError, 'file set changed'):
                verify_archived_bundle(folder)
            extra.unlink()
            child.write_bytes(b'modified')
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                verify_archived_bundle(folder)
            child.unlink()
            with self.assertRaisesRegex(ValueError, 'file set changed'):
                verify_archived_bundle(folder)
