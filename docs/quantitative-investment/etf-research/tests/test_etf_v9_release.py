"""Check isolated release packaging without fabricating a production registration."""

from copy import deepcopy
from datetime import date, datetime
from hashlib import sha256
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
from interactive_backtest import encode
from recent_backtest import DEC10_REPORT


CUTOFF = datetime.fromisoformat('2026-12-11T19:30:00+00:00')


def v8_comparison_with_drawdowns():
    archived = read(ROOT / 'reports/2026-12-12-v8-maturity-drawdowns/drawdowns.json')
    frozen = deepcopy(bridge.report())
    assert archived['comparisonSha256'] == bridge.REPORT_SHA
    for row in frozen['scenarios']:
        for period in row['periods'].values():
            for window in period['newWindows']:
                risk = archived['windows'][window['case']]
                assert all(risk[key] == window[key] for key in ('start', 'end', 'years', 'pnl'))
                window['drawdown'] = {key: value for key, value in risk.items() if key in release.DRAWDOWN_FIELDS}
    return frozen


class V9ReleaseTests(unittest.TestCase):
    def test_current_preregistration_writes_no_output_and_consumes_no_fixture(self):
        with TemporaryDirectory() as temporary:
            missing = Path(temporary) / 'missing'
            result = release.prepare_release(missing/'release', missing, missing, missing, missing, CUTOFF)
            self.assertEqual(result['state'], 'awaiting_scheduled_registration')
            self.assertFalse(result['researchAdmission'])
            self.assertFalse(result['replayVersionPublished'])
            self.assertFalse(missing.exists())

    def test_runtime_package_replays_authentic_v8_paths_with_only_test_registration_binding(self):
        status = dict(state='isolated_provider_ready', through='2026-12-10', observedAt=CUTOFF.isoformat(),
                      sourceRegisterManifestSha256='a' * 64, candidateManifestSha256='b' * 64,
                      researchAdmission=False, replayVersionPublished=False, historicalSessionCount=1,
                      registration=dict(receipt='synthetic-binding-only', readyAt=CUTOFF.isoformat()))
        provider = release.previous
        frozen = v8_comparison_with_drawdowns()
        before = {row['id']: {year: values['before'] for year, values in row['periods'].items()}
                  for row in frozen['scenarios']}
        raw = encode(frozen)
        metrics = bridge.default_metrics(read(DEC10_REPORT/'default-methods.json'), read(DEC10_REPORT/'default-technical.json'))
        with (TemporaryDirectory() as temporary,
              patch.object(release, 'prepare_provider', return_value=(status, provider)),
              patch.object(release, 'previous', SimpleNamespace(THROUGH=date(2026, 12, 9))),
              patch.object(release, 'published_cohorts', return_value=before),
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
                            noticeRefreshManifestSha256='c' * 64, comparisonSha256=sha256(raw).hexdigest(),
                            scenarioCount=11, maturityCount=22, newHaltBlockedOrders=0, shortControls=2)

            def comparison_bundle(path, new_metadata, contents=raw):
                path.mkdir()
                (path/'comparison.json').write_bytes(contents)
                create(path/'change.json', dict(new_metadata, comparisonSha256=sha256(contents).hexdigest()))
                seal(path)

            mismatch = root/'mismatched-comparison'
            comparison_bundle(mismatch, dict(metadata, noticeRefreshManifestSha256='d' * 64))
            with self.assertRaisesRegex(ValueError, 'post-registration notices differ'):
                release.prepare_release(output, None, defaults, notices, mismatch, CUTOFF)
            self.assertFalse(output.exists())

            bad = v8_comparison_with_drawdowns()
            window = bad['scenarios'][0]['periods']['1']['newWindows'][0]
            risk = window.pop('drawdown')
            missing_risk = root/'missing-risk'
            comparison_bundle(missing_risk, metadata, encode(bad))
            with self.assertRaisesRegex(ValueError, 'missing its complete drawdown'):
                release.prepare_release(output, None, defaults, notices, missing_risk, CUTOFF)
            self.assertFalse(output.exists())

            window['drawdown'] = dict(risk, max_drawdown='-0.111')
            altered_risk = root/'altered-risk'
            comparison_bundle(altered_risk, metadata, encode(bad))
            with self.assertRaisesRegex(ValueError, 'drawdown differs from the daily replay'):
                release.prepare_release(output, None, defaults, notices, altered_risk, CUTOFF)
            self.assertFalse(output.exists())

            for field in ('before', 'after', 'withoutNewHalts', 'sampleEffect', 'haltEffect'):
                with self.subTest(field=field):
                    altered = deepcopy(frozen)
                    # This was compatible with the old structural counts for a market scenario.
                    period = next(row for row in altered['scenarios'] if row['id'] == 'market-sp500')['periods']['1']
                    period[field]['profitable'] += 1
                    corrupt = root / ('changed-' + field)
                    comparison_bundle(corrupt, metadata, encode(altered))
                    with self.assertRaisesRegex(ValueError, 'Cohort statistics differ'):
                        release.prepare_release(output, None, defaults, notices, corrupt, CUTOFF)
                    self.assertFalse(output.exists())

            counterfactual = deepcopy(frozen)
            period = next(row for row in counterfactual['scenarios'] if row['id'] == 'market-sp500')['periods']['1']
            # A one-cent edit leaves all threshold and worst-window summaries consistent.
            period['newWindows'][0]['haltEffectPnl'] = '0.01'
            period['haltChangedWindows'] = 1
            altered_halt = root/'altered-halt-effect'
            comparison_bundle(altered_halt, metadata, encode(counterfactual))
            with self.assertRaisesRegex(ValueError, 'differs from the daily replay'):
                release.prepare_release(output, None, defaults, notices, altered_halt, CUTOFF)
            self.assertFalse(output.exists())

            diagnostics = deepcopy(frozen)
            diagnostics['controls'][0]['closeEffect'] = '99.99'
            wrong_short_control = root/'wrong-short-control'
            comparison_bundle(wrong_short_control, metadata, encode(diagnostics))
            with self.assertRaisesRegex(ValueError, 'Short opening-halt controls differ'):
                release.prepare_release(output, None, defaults, notices, wrong_short_control, CUTOFF)
            self.assertFalse(output.exists())

            comparison_bundle(comparison, metadata)
            result = release.prepare_release(output, None, defaults, notices, comparison, CUTOFF)
            verify_bundle(output)
            self.assertEqual({path.name for path in output.iterdir()}, release.RELEASE_FILES | {'manifest.json'})
            self.assertEqual(read(output/'release.json'), result)
            self.assertEqual(result['comparisonManifestSha256'], sha(comparison/'manifest.json'))
            self.assertEqual(result['noticeRefreshManifestSha256'], 'c' * 64)
            self.assertFalse(result['researchAdmission'])
            self.assertEqual(result['maturityReplay'], dict(windows=22, closingObservations=8019))
            self.assertEqual(sha(bridge.REPORT), bridge.REPORT_SHA)
            for name in release.RUNTIME_FILES:
                source = comparison if name == 'comparison.json' else defaults
                self.assertEqual((output/name).read_bytes(), (source/name).read_bytes(), name)
                self.assertEqual(result['runtimeFileSha256'][name], sha(output/name))

            with self.assertRaisesRegex(ValueError, 'new release directory'):
                release.prepare_release(output, None, defaults, notices, comparison, CUTOFF)


if __name__ == '__main__':
    unittest.main()
