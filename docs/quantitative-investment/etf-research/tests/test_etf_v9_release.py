"""Check isolated release packaging without fabricating a production registration."""

from datetime import date, datetime
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import dec10_change as bridge
from etf_research.publication import create, read, seal, sha, verify_bundle
import prepare_etf_v9_release as release
from recent_backtest import DEC10_REPORT


CUTOFF = datetime.fromisoformat('2026-12-11T19:30:00+00:00')


class V9ReleaseTests(unittest.TestCase):
    def test_current_preregistration_writes_no_output_and_consumes_no_fixture(self):
        with TemporaryDirectory() as temporary:
            missing = Path(temporary) / 'missing'
            result = release.prepare_release(missing/'release', missing, missing, missing, missing, CUTOFF)
            self.assertEqual(result['state'], 'awaiting_scheduled_registration')
            self.assertFalse(result['researchAdmission'])
            self.assertFalse(result['replayVersionPublished'])
            self.assertFalse(missing.exists())

    def test_runtime_package_retains_actual_v8_bytes_with_only_test_registration_binding(self):
        status = dict(state='isolated_provider_ready', through='2026-12-10', observedAt=CUTOFF.isoformat(),
                      sourceRegisterManifestSha256='a' * 64, candidateManifestSha256='b' * 64,
                      researchAdmission=False, replayVersionPublished=False, historicalSessionCount=1,
                      registration=dict(receipt='synthetic-binding-only', readyAt=CUTOFF.isoformat()))
        provider = SimpleNamespace(THROUGH=date(2026, 12, 10))
        metrics = bridge.default_metrics(read(DEC10_REPORT/'default-methods.json'), read(DEC10_REPORT/'default-technical.json'))
        with (TemporaryDirectory() as temporary,
              patch.object(release, 'prepare_provider', return_value=(status, provider)),
              patch.object(release, 'previous', SimpleNamespace(THROUGH=date(2026, 12, 9))),
              patch.object(release, 'isolated_defaults') as check_defaults,
              patch.object(release, 'notice_refresh_digest') as check_notices):
            root = Path(temporary)
            defaults, notices, comparison, output = (root/name for name in ('defaults', 'notices', 'comparison', 'output'))
            defaults.mkdir()
            for name in release.STABLE_REPORTS:
                copyfile(DEC10_REPORT/name, defaults/name)
            seal(defaults)
            defaults_digest = sha(defaults/'manifest.json')
            check_defaults.return_value = ('isolated-v8-control', metrics, defaults_digest)
            check_notices.return_value = 'c' * 64

            waiting = release.prepare_release(output, None, defaults, notices, None, CUTOFF)
            self.assertEqual(waiting['missing'], ['comparison'])
            self.assertFalse(output.exists())

            metadata = dict(status, state='isolated_comparison_prepared', defaultsManifestSha256=defaults_digest,
                            noticeRefreshManifestSha256='c' * 64, comparisonSha256=bridge.REPORT_SHA,
                            scenarioCount=11, maturityCount=22, newHaltBlockedOrders=0, shortControls=2)

            def comparison_bundle(path, new_metadata):
                path.mkdir()
                copyfile(bridge.REPORT, path/'comparison.json')
                create(path/'change.json', new_metadata)
                seal(path)

            mismatch = root/'mismatched-comparison'
            comparison_bundle(mismatch, dict(metadata, noticeRefreshManifestSha256='d' * 64))
            with self.assertRaisesRegex(ValueError, 'post-registration notices differ'):
                release.prepare_release(output, None, defaults, notices, mismatch, CUTOFF)
            self.assertFalse(output.exists())

            comparison_bundle(comparison, metadata)
            result = release.prepare_release(output, None, defaults, notices, comparison, CUTOFF)
            verify_bundle(output)
            self.assertEqual({path.name for path in output.iterdir()}, release.RELEASE_FILES | {'manifest.json'})
            self.assertEqual(read(output/'release.json'), result)
            self.assertEqual(result['comparisonManifestSha256'], sha(comparison/'manifest.json'))
            self.assertEqual(result['noticeRefreshManifestSha256'], 'c' * 64)
            self.assertFalse(result['researchAdmission'])
            for name in release.RUNTIME_FILES:
                source = comparison if name == 'comparison.json' else defaults
                self.assertEqual((output/name).read_bytes(), (source/name).read_bytes(), name)
                self.assertEqual(result['runtimeFileSha256'][name], sha(output/name))

            with self.assertRaisesRegex(ValueError, 'new release directory'):
                release.prepare_release(output, None, defaults, notices, comparison, CUTOFF)


if __name__ == '__main__':
    unittest.main()
