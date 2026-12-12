"""Validate staged runtime bytes using the real, previously published v8 control."""
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dec09_market_data
import dec11_release_provider as provider
import prepare_etf_v9_release as package
import recent_backtest as api
from etf_research.policy_events import instant
from etf_research.publication import create, encoded, read, seal, sha
from interactive_backtest import encode
from test_etf_v9_release import v8_comparison_with_drawdowns


ROOT = Path(__file__).resolve().parents[1]
REGISTRATION = dict(receipt='etf-expansion-2026-12-11-register-20261212T001500Z-1234abcd',
                    readyAt='2026-12-12T00:15:04+00:00', manifestSha256='a' * 64)
AT = instant('2026-12-12T01:00:00+00:00')
VERSION = 'verified-2026-12-10'  # Existing published data, deliberately outside the v9 release.
CANDIDATE = 'b' * 64


class Dec11ReleaseRuntimeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / 'reports/fixture/runtime'
        notices = self.root / 'reports/fixture/notices'
        verified_notice = dict(registration=REGISTRATION, marketDay='2026-12-10', readyAt='2026-12-12T00:35:00+00:00',
                               postRegistrationNoticeGate=True)
        create(notices / 'verification.json', verified_notice)
        seal(notices)
        audit = dict(registration=dict(receiptManifestSha256=REGISTRATION['manifestSha256'], readyAt=REGISTRATION['readyAt']),
                     researchAdmission=False, replayVersionPublished=False)
        volumes = {'510300': 'test-only'}
        self.folder.mkdir(parents=True)
        (self.folder / 'admission.json').write_bytes(encode(audit))
        (self.folder / 'volume.json').write_bytes(encode(volumes))
        for filename in provider.REPORTS.values():
            result = read(ROOT / 'reports/2026-12-11-dec10-replay' / filename)
            result['dataVersion'] = 'isolated-2026-12-10-' + CANDIDATE
            create(self.folder / filename, result)
        comparison = v8_comparison_with_drawdowns()
        prior_cohorts = {row['id']: {year: part['before'] for year,part in row['periods'].items()}
                         for row in comparison['scenarios']}
        create(self.folder / 'comparison.json', comparison)
        create(self.folder / 'release.json', dict(
            schemaVersion=1, state='isolated_release_prepared', profile=VERSION, through='2026-12-10',
            registration={key: REGISTRATION[key] for key in ('receipt', 'readyAt')},
            candidateManifestSha256=CANDIDATE, sourceRegisterManifestSha256=REGISTRATION['manifestSha256'],
            defaultsManifestSha256='c' * 64, noticeRefreshManifestSha256=sha(notices / 'manifest.json'),
            comparisonManifestSha256='d' * 64, observedAt='2026-12-12T00:50:00+00:00',
            maturityReplay=dict(windows=22, closingObservations=8019),
            researchAdmission=False, replayVersionPublished=False,
            runtimeFileSha256={name: sha(self.folder / name) for name in provider.MEMBERS},
        ))
        seal(self.folder)
        self.marker = dict(schemaVersion=1, profile=VERSION, releaseDirectory='reports/fixture/runtime',
                           releaseManifestSha256=sha(self.folder / 'manifest.json'),
                           noticeRefreshDirectory='reports/fixture/notices')
        for repl in (patch.object(provider, 'DEC11', VERSION), patch.object(provider, 'THROUGH', date(2026, 12, 10)),
                     patch.object(package, 'previous', dec09_market_data),
                     patch.object(package, 'published_cohorts', return_value=prior_cohorts),
                     patch.object(provider.dec11_market_data, 'admitted', return_value=((), audit, ({}, volumes))),
                     patch.object(provider, 'verify', return_value=verified_notice)):
            repl.start()
            self.addCleanup(repl.stop)

    def test_preserves_metrics_and_changes_only_served_profile_fields(self):
        release = provider.verify_release(self.root, self.marker, AT)
        self.assertTrue(release.inputs[1]['researchAdmission'])
        self.assertTrue(release.inputs[1]['replayVersionPublished'])
        self.assertEqual(release.inputs[1]['runtimeReleaseManifestSha256'], self.marker['releaseManifestSha256'])
        self.assertIs(read(self.folder / 'admission.json')['researchAdmission'], False)
        with patch.object(provider, 'runtime', return_value=release):
            for operation, filename in provider.REPORTS.items():
                expected = read(ROOT / 'reports/2026-12-11-dec10-replay' / filename)
                self.assertEqual(provider.default_report(operation, expected['parameters']), expected)
            self.assertEqual(provider.report(), json.loads((self.folder / 'comparison.json').read_bytes()))

    def test_runtime_rejects_a_changed_member_or_early_cutoff(self):
        with self.assertRaisesRegex(ValueError, 'assembled outside'):
            provider.verify_release(self.root, self.marker, instant('2026-12-12T00:49:59+00:00'))
        (self.folder / 'comparison.json').write_text('{}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Bundle hash mismatch'):
            provider.verify_release(self.root, self.marker, AT)

    def test_runtime_rejects_pretty_printed_admission_or_volume_even_if_resealed(self):
        release = self.folder / 'release.json'
        original_release = release.read_bytes()
        for filename in ('admission.json', 'volume.json'):
            with self.subTest(filename=filename):
                file = self.folder / filename
                raw = file.read_bytes()
                payload = json.loads(raw)
                pretty = encoded(payload)
                self.assertNotEqual(raw, pretty)
                self.assertEqual(payload, json.loads(pretty))
                file.write_bytes(pretty)
                result = json.loads(original_release)
                result['runtimeFileSha256'][filename] = sha(file)
                release.write_bytes(encoded(result))
                (self.folder / 'manifest.json').unlink()
                seal(self.folder)
                marker = dict(self.marker, releaseManifestSha256=sha(self.folder / 'manifest.json'))
                with self.assertRaisesRegex(ValueError, 'artifacts do not reproduce'):
                    provider.verify_release(self.root, marker, AT)
                file.write_bytes(raw)

    def test_runtime_requires_the_offline_replay_receipt(self):
        result = read(self.folder / 'release.json')
        del result['maturityReplay']
        path = self.folder / 'release.json'
        path.unlink()
        create(path, result)
        (self.folder / 'manifest.json').unlink()
        seal(self.folder)
        marker = dict(self.marker, releaseManifestSha256=sha(self.folder / 'manifest.json'))
        with self.assertRaisesRegex(ValueError, 'lacks its complete daily maturity replay receipt'):
            provider.verify_release(self.root, marker, AT)

    def test_marker_uses_the_same_reviewed_notice_and_rechecks_the_replay_receipt(self):
        comparison = read(self.folder / 'comparison.json')
        with (tempfile.TemporaryDirectory() as temporary,
              patch.object(provider, 'ROOT', self.root),
              patch.object(provider, 'clock', return_value=AT),
              patch.object(provider, 'reviewed_halts', return_value=comparison['haltNotices']),
              patch.object(provider, 'verify_maturity_paths', return_value=dict(windows=22, closingObservations=8018)) as replay):
            output = Path(temporary) / 'marker.json'
            with self.assertRaisesRegex(ValueError, 'replay counts differ'):
                provider.stage_marker(self.marker['releaseDirectory'], self.marker['noticeRefreshDirectory'], output)
            self.assertFalse(output.exists())
            replay.return_value = dict(windows=22, closingObservations=8019)
            self.assertEqual(provider.stage_marker(self.marker['releaseDirectory'], self.marker['noticeRefreshDirectory'], output),
                             self.marker)
            self.assertEqual(read(output), self.marker)

    def test_normal_api_requires_the_matching_provider_and_defaults(self):
        expected = read(ROOT / 'reports/2026-12-11-dec10-replay/default-methods.json')
        with (patch.object(api, 'DEC11', VERSION), patch.object(api, 'data_module', return_value=provider),
              patch.object(provider, 'admitted', return_value=((), {}, ())),
              patch.object(provider, 'default_report', return_value=expected) as load):
            actual = api.calculate('method-windows', expected['parameters'], VERSION)
            self.assertEqual(actual, expected)
            load.assert_called_once_with('method-windows', expected['parameters'])
