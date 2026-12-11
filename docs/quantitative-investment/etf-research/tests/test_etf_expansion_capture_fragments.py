"""Keep raw capture diagnostics separate from a verified terminal receipt."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from etf_expansion_capture_fragments import read_fragments, write_fragment
from etf_research.publication import create, read, sha


class CaptureFragmentTests(unittest.TestCase):
    def setUp(self):
        scope = TemporaryDirectory()
        self.addCleanup(scope.cleanup)
        self.attempt = Path(scope.name) / 'register-attempt'
        self.started = datetime(2026, 12, 19, 0, 15, tzinfo=timezone.utc)
        self.ready = self.started + timedelta(seconds=3)
        create(self.attempt / 'started.json', dict(startedAt=self.started.isoformat(), phase='register'))

    def capture(self, stage):
        folder = self.attempt / stage
        folder.mkdir()
        # Use capture_market_sources' actual request and manifest shape, including transport failure.
        body = b'HTTP 503 unavailable'
        (folder / 'official.body').write_bytes(body)
        create(folder / 'requests.json', [dict(
            name='official', url='https://test.example/public', effective_url='https://test.example/public',
            requested_at_utc=self.started.isoformat(), status=503, exit_code=0, error='',
            bytes=len(body), sha256=sha256(body).hexdigest())])
        self.manifest(stage)

    def manifest(self, stage):
        folder = self.attempt / stage
        manifest = folder / 'manifest.json'
        manifest.unlink(missing_ok=True)
        create(manifest, {path.name: sha(path) for path in sorted(folder.iterdir())})

    def witness(self, stage, ready=None):
        return write_fragment(self.attempt, stage, clock=lambda: ready or self.ready)

    def test_witness_cutoff_and_old_fragments_without_witness(self):
        self.capture('primary')
        self.capture('retries')
        self.assertEqual(read_fragments(self.attempt, self.ready), {})
        proof = self.witness('primary')
        self.assertEqual(proof['readyAt'], self.ready.isoformat())
        self.assertEqual(proof['startedSha256'], sha(self.attempt / 'started.json'))
        self.assertEqual(proof['manifestSha256'], sha(self.attempt / 'primary/manifest.json'))
        self.assertEqual(read_fragments(self.attempt, self.ready - timedelta(microseconds=1)), {})
        self.assertEqual(read_fragments(self.attempt, self.ready), {'primary': (
            'capture-primary.json', 'primary/manifest.json', 'primary/official.body', 'primary/requests.json')})
        self.assertFalse((self.attempt / 'manifest.json').exists())

    def test_refuses_witness_before_last_bound_request(self):
        self.capture('primary')
        stage = self.attempt / 'primary'
        path = stage / 'requests.json'
        rows = read(path)
        rows[0]['requested_at_utc'] = (self.ready + timedelta(microseconds=1)).isoformat()
        path.unlink()
        create(path, rows)
        self.manifest('primary')
        with self.assertRaisesRegex(ValueError, 'readiness'):
            self.witness('primary')
        self.assertFalse((self.attempt / 'capture-primary.json').exists())

    def test_repeated_write_leaves_the_original_proof(self):
        self.capture('primary')
        proof = self.witness('primary')
        with self.assertRaises(FileExistsError):
            self.witness('primary', self.ready + timedelta(seconds=10))
        self.assertEqual(read(self.attempt / 'capture-primary.json'), proof)

    def test_excludes_stage_after_replacing_all_its_bound_raw_files(self):
        for stage in ('primary', 'retries'):
            self.capture(stage)
            self.witness(stage)
        stage = self.attempt / 'primary'
        body = stage / 'official.body'
        body.write_bytes(b'replaced body')
        rows = read(stage / 'requests.json')
        rows[0]['sha256'] = sha(body)
        rows[0]['bytes'] = body.stat().st_size
        (stage / 'requests.json').unlink()
        create(stage / 'requests.json', rows)
        self.manifest('primary')
        self.assertEqual(set(read_fragments(self.attempt, self.ready)), {'retries'})

    def test_excludes_unbound_directory_members_and_symlinks_with_other_stage_unchanged(self):
        for stage in ('primary', 'retries'):
            self.capture(stage)
            self.witness(stage)
        body = self.attempt / 'primary/official.body'
        data = body.read_bytes()
        body.unlink()
        outside = self.attempt.parent / 'external.body'
        outside.write_bytes(data)
        body.symlink_to(outside)
        self.assertEqual(set(read_fragments(self.attempt, self.ready)), {'retries'})
        body.unlink()
        body.write_bytes(data)
        (self.attempt / 'primary/extra').mkdir()
        self.assertEqual(set(read_fragments(self.attempt, self.ready)), {'retries'})

    def test_requires_original_start_and_rejects_earlier_readiness(self):
        self.capture('primary')
        with self.assertRaisesRegex(ValueError, 'readiness'):
            self.witness('primary', self.started - timedelta(microseconds=1))
        proof = self.witness('primary')
        first = self.attempt / 'started.json'
        original = first.read_bytes()
        first.write_bytes(original + b' ')
        self.assertEqual(read_fragments(self.attempt, self.ready), {})
        first.write_bytes(original)
        path = self.attempt / 'capture-primary.json'
        path.unlink()
        proof['readyAt'] = (self.started - timedelta(microseconds=1)).isoformat()
        create(path, proof)
        self.assertEqual(read_fragments(self.attempt, self.ready), {})

    def test_rejects_witness_symlink_and_manifest_paths_outside_stage(self):
        self.capture('primary')
        self.witness('primary')
        pointer = self.attempt / 'capture-primary.json'
        outside = self.attempt.parent / 'external.json'
        pointer.rename(outside)
        pointer.symlink_to(outside)
        self.assertEqual(read_fragments(self.attempt, self.ready), {})
        pointer.unlink()
        manifest = self.attempt / 'primary/manifest.json'
        manifest.unlink()
        create(manifest, {'requests.json': sha(self.attempt / 'primary/requests.json'),
                          '../started.json': sha(self.attempt / 'started.json')})
        with self.assertRaisesRegex(ValueError, 'manifest'):
            self.witness('primary')
