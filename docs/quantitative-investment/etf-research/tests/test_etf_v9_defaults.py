"""Verify offline default generation without a registered December 11 profile."""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import prepare_etf_v9_defaults as defaults
from etf_research.publication import read, sha, verify_bundle
from prepare_etf_v9_provider import CandidateProvider, THROUGH
from research_profile import API_VERSIONS, DATA_MODULES, DEC10


CUTOFF = datetime.fromisoformat('2026-12-11T18:45:14+00:00')


class IsolatedV9DefaultsTests(unittest.TestCase):
    def test_real_missing_registration_does_not_create_any_candidate_output(self):
        with TemporaryDirectory() as temp, patch.object(defaults.builder, 'build') as build:
            path = Path(temp) / 'new-parent' / 'outputs'
            result = defaults.prepare_defaults(path, None, CUTOFF)
            self.assertEqual(result['state'], 'awaiting_scheduled_registration')
            self.assertFalse(result['researchAdmission'])
            self.assertFalse(result['replayVersionPublished'])
            self.assertFalse(path.parent.exists())
            build.assert_not_called()

    def test_isolated_binding_uses_both_standard_default_operations(self):
        # A short interval with the authenticated v8 provider exercises the real cache and
        # indicator paths. It supplies no evidence of a December 11 registration.
        v8 = defaults.api.data_module(DEC10)
        versions, modules = API_VERSIONS.copy(), DATA_MODULES.copy()
        scope = 'isolated-default-binding-test'
        for name, config in (('method-windows', defaults.method_windows.DEFAULTS),
                             ('technical-factors', defaults.factor_lab.DEFAULTS)):
            params = dict(config, start='2026-09-16', end='2026-09-24')
            actual = defaults.api.calculate(name, params, DEC10)
            with defaults.isolated_inputs(v8, scope), defaults.builder.using(scope):
                isolated = defaults.api.OPERATIONS[name](params)
            self.assertEqual(isolated, {key: value for key, value in actual.items()
                                        if key not in ('dataVersion', 'admittedThrough')})
        self.assertEqual(API_VERSIONS, versions)
        self.assertEqual(DATA_MODULES, modules)

    def test_test_only_candidate_seals_and_refuses_overwriting(self):
        flags = dict(researchAdmission=False, replayVersionPublished=False)
        evidence = dict(**flags, label='test-only')
        volumes = dict(label='test-only')
        provider = CandidateProvider((None, evidence, ({}, volumes)))
        status = dict(**flags, candidateManifestSha256='a' * 64, sourceRegisterManifestSha256='b' * 64)

        def fixture_builder(folder, scope):
            folder.mkdir()
            with defaults.builder.using(scope):
                self.assertIs(defaults.work.data_module(scope), provider)
            for filename, values in defaults.DEFAULT_REPORTS.items():
                payload = dict(dataVersion=scope, admittedThrough=str(THROUGH), lastSession=str(THROUGH),
                               parameters=dict(values, end=str(THROUGH)))
                (folder / filename).write_bytes(defaults.work.encode(payload))
            for filename, payload in (('admission.json', evidence), ('volume.json', volumes),
                                      ('default-timings.json', {})):
                (folder / filename).write_bytes(defaults.work.encode(payload))

        with (TemporaryDirectory() as temp,
              patch.object(defaults, 'prepare_provider', return_value=(status, provider)),
              patch.object(defaults.builder, 'build', side_effect=fixture_builder) as build):
            path = Path(temp) / 'defaults'
            actual = defaults.prepare_defaults(path, None, CUTOFF)
            verify_bundle(path)
            self.assertEqual(read(path / 'defaults.json'), actual)
            self.assertEqual(actual['state'], 'isolated_defaults_prepared')
            self.assertFalse(actual['researchAdmission'])
            self.assertFalse(actual['replayVersionPublished'])
            self.assertEqual(actual['deterministicFiles'],
                             {key: sha(path / key) for key in defaults.STABLE_REPORTS})
            before = (path / 'manifest.json').read_bytes()
            with self.assertRaisesRegex(ValueError, 'new defaults directory'):
                defaults.prepare_defaults(path, None, CUTOFF)
            self.assertEqual((path / 'manifest.json').read_bytes(), before)
            self.assertEqual(build.call_count, 1)


if __name__ == '__main__':
    unittest.main()
