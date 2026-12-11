"""Exercise registry staging with released v7 evidence and v9 runtime binding."""

from datetime import timedelta
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from etf_expansion_release import (
    API_VERSIONS, DEC11, PRODUCTION_BASE, REGISTRY, RUNTIME_RELEASE_DIGEST, digest, evidence_hash,
    published_admission,
)
from etf_research.exchange_calendar import BASE_PATH
from etf_research.policy_events import instant
from etf_research.publication import encoded, read, seal
from prepare_etf_release_registry import prepare, verify


PROFILE = 'verified-2026-12-09'
ADMISSION = 'reports/2026-12-11-dec09-replay/admission.json'
READBACK = 'reports/2026-12-11-expansion-release-registry/live-v7'
READY = instant(read(ROOT / READBACK / 'receipt.json')['observedAt'])


class RegistryPreparationTests(unittest.TestCase):
    def copy_inputs(self, root):
        original = read(ROOT / REGISTRY)
        prior = [row for row in original['releases'] if row['profile'] != PROFILE]
        paths = [ADMISSION, BASE_PATH, *(f'{READBACK}/{member}'
                                       for member in ('receipt.json', 'response.body', 'manifest.json'))]
        paths.extend(row[key] for row in prior for key in ('admissionFile', 'readbackFile', 'responseFile') if key in row)
        for name in paths:
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            copyfile(ROOT / name, target)
        original['releases'] = prior
        path = root / REGISTRY
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encoded(original))
        return path

    def test_v7_proposal_matches_the_production_registry_and_preserves_the_v8_row(self):
        with TemporaryDirectory() as directory:
            sandbox = Path(directory)
            root, output = sandbox / 'project', sandbox / 'proposal'
            registry = self.copy_inputs(root)
            baseline = registry.read_bytes()
            result = prepare(root, output, PROFILE, ADMISSION, READBACK, READY)
            self.assertEqual(result['status'], 'prepared')
            self.assertEqual(registry.read_bytes(), baseline)
            self.assertEqual(read(output / 'registry.json'), read(ROOT / REGISTRY))
            self.assertEqual(verify(root, output, READY), result)
            self.assertIsNone(published_admission(root, '2026-12-09', READY))
            registry.write_bytes((output / 'registry.json').read_bytes())
            self.assertIsNone(published_admission(root, '2026-12-09', READY-timedelta(microseconds=1)))
            self.assertEqual(published_admission(root, '2026-12-09', READY)['profile'], PROFILE)
            self.assertEqual(published_admission(root, '2026-12-10', READY)['profile'], 'verified-2026-12-10')
            with self.assertRaisesRegex(ValueError, 'no longer matches'):
                verify(root, output, READY)

    def test_in_project_and_early_outputs_are_refused_and_existing_release_is_idempotent(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / 'proposal'
            status = prepare(ROOT, output, PROFILE, ADMISSION, READBACK, READY)
            self.assertEqual(status['status'], 'already_registered')
            self.assertFalse(output.exists())
            with self.assertRaisesRegex(ValueError, 'outside the source project'):
                prepare(ROOT, ROOT / 'temporary-registry-proposal', PROFILE, ADMISSION, READBACK, READY)
            with self.assertRaisesRegex(ValueError, 'after the verification cutoff'):
                prepare(ROOT, output, PROFILE, ADMISSION, READBACK, READY-timedelta(microseconds=1))
            self.assertFalse(output.exists())

    def test_tampered_or_overlapping_readbacks_cannot_produce_a_registry(self):
        with TemporaryDirectory() as directory:
            sandbox = Path(directory)
            root, output = sandbox / 'project', sandbox / 'proposal'
            registry = self.copy_inputs(root)
            response = root / READBACK / 'response.body'
            original_body = response.read_bytes()
            response.write_bytes(original_body + b' ')
            with self.assertRaisesRegex(ValueError, 'Bundle hash mismatch'):
                prepare(root, output, PROFILE, ADMISSION, READBACK, READY)
            response.write_bytes(original_body)
            history = read(registry)
            entry = dict(read(ROOT / REGISTRY)['releases'][-1], observedAt=(READY-timedelta(seconds=1)).isoformat())
            history['releases'].append(entry)
            registry.write_bytes(encoded(history))
            with self.assertRaisesRegex(ValueError, 'overlap'):
                prepare(root, output, PROFILE, ADMISSION, READBACK, READY)
            self.assertFalse(output.exists())

    def test_v9_registry_rejects_a_resealed_receipt_or_entry_for_a_different_runtime(self):
        ready = instant('2026-12-12T01:00:00+00:00')
        expected, replacement = 'a' * 64, 'b' * 64
        codes = ['159920', '510300', '511010', '513500']
        day = '2026-12-11'
        admission = 'reports/test-v9-admission.json'
        readback = 'reports/test-v9-readback'
        report = dict(through=day, priorThrough='2026-12-10', addedSessions=[day],
                      unchangedOverlap={code:{} for code in codes}, researchAdmission=True,
                      replayVersionPublished=True, runtimeReleaseManifestSha256=expected)
        body = encoded(dict(dataVersion=DEC11, last=day, symbols=codes, evidence=report))
        receipt = dict(source='/api/v9/backtest/options', productionBase=PRODUCTION_BASE,
                       observedAt=ready.isoformat(), httpStatus=200, profile=DEC11, through=day,
                       addedSessions=[day], fundCodes=codes, bodySha256=digest(body),
                       evidenceSha256=evidence_hash(report), runtimeReleaseManifestSha256=expected)
        with TemporaryDirectory() as directory, patch.dict(API_VERSIONS, {DEC11:'v9'}):
            folder = Path(directory)
            root, output = folder / 'project', folder / 'stage'
            registry = self.copy_inputs(root)
            original = (ROOT / REGISTRY).read_bytes()
            registry.write_bytes(original)
            (root / admission).write_bytes(encoded(report))
            bundle = root / readback
            bundle.mkdir()
            (bundle / 'response.body').write_bytes(body)
            (bundle / 'receipt.json').write_bytes(encoded(dict(receipt, runtimeReleaseManifestSha256=replacement)))
            seal(bundle)
            with self.assertRaisesRegex(ValueError, 'production readback identifies a different runtime'):
                prepare(root, output, DEC11, admission, readback, ready)
            self.assertFalse(output.exists())
            (bundle / 'manifest.json').unlink()
            (bundle / 'receipt.json').write_bytes(encoded(receipt))
            seal(bundle)
            staged = prepare(root, output, DEC11, admission, readback, ready)
            self.assertEqual(staged['entry'][RUNTIME_RELEASE_DIGEST], expected)
            self.assertEqual(verify(root, output, ready), staged)
            self.assertEqual(registry.read_bytes(), original)
            proposed = read(output / 'registry.json')
            self.assertEqual(proposed['releases'][:-1], read(registry)['releases'])
            registry.write_bytes(encoded(proposed))
            self.assertIsNone(published_admission(root, day, ready-timedelta(microseconds=1)))
            self.assertEqual(published_admission(root, day, ready)[RUNTIME_RELEASE_DIGEST], expected)
            proposed['releases'][-1][RUNTIME_RELEASE_DIGEST] = replacement
            registry.write_bytes(encoded(proposed))
            with self.assertRaisesRegex(ValueError, 'registry identifies a different runtime'):
                published_admission(root, day, ready)
