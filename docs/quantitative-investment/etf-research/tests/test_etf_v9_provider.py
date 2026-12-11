"""Guard the isolated provider without constructing evidence of a real registration."""

from copy import deepcopy
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import prepare_etf_v9_provider as staging
import recent_backtest as api
from etf_research.publication import create, read, seal, sha
from interactive_backtest import encode
from research_profile import API_VERSIONS, DATA_MODULES, DEC10


THROUGH = staging.THROUGH
OBSERVED = datetime.fromisoformat('2026-12-12T00:16:00+00:00')
READY = '2026-12-12T00:15:06+00:00'
RECEIPT = 'etf-expansion-2026-12-11-register-20261212T001500Z-123abcde'


class IsolatedV9ProviderTests(unittest.TestCase):
    def test_real_preregistration_does_not_open_a_provider_or_add_a_profile(self):
        as_of = datetime.fromisoformat('2026-12-11T18:18:28+00:00')
        versions, modules = API_VERSIONS.copy(), DATA_MODULES.copy()
        result, provider = staging.prepare_provider(None, as_of)
        self.assertEqual(result['state'], 'awaiting_scheduled_registration')
        self.assertFalse(result['researchAdmission'])
        self.assertFalse(result['replayVersionPublished'])
        self.assertIsNone(provider)
        self.assertNotIn('v9', API_VERSIONS.values())
        self.assertEqual(API_VERSIONS, versions)
        self.assertEqual(DATA_MODULES, modules)
        previous = api.options(DEC10)
        self.assertEqual(previous['last'], '2026-12-10')
        live = read(staging.ROOT / 'reports/2026-12-11-expansion-admission-ledger/live-v8.json')
        self.assertEqual(sha256(encode(previous)).hexdigest(), live['bodySha256'])

    def test_sealed_fixture_can_enter_standard_options_without_exposing_a_profile(self):
        # Only the market contract is exercised here. The mocked receipt is not a production capture.
        with TemporaryDirectory() as temp:
            path = Path(temp)
            directory, bundle, day, proof, inputs = self.fixture(path)
            versions, modules = API_VERSIONS.copy(), DATA_MODULES.copy()
            with (patch.object(staging, 'ROOT', directory),
                  patch.object(staging, 'clock', return_value=OBSERVED),
                  patch.object(staging, 'daily_status', return_value=day),
                  patch.object(staging, 'verify_registration', return_value=proof) as verify,
                  patch.object(staging, 'admitted', return_value=inputs) as admitted):
                result, provider = staging.prepare_provider(path / 'candidate', OBSERVED)
                verify.assert_called_once_with(directory, bundle, require_scheduled=True)
                admitted.assert_called_once_with(bundle)
            self.assertEqual(result['state'], 'isolated_provider_ready')
            self.assertFalse(result['researchAdmission'])
            with (patch.object(api, 'data_module', return_value=provider),
                  patch.dict(API_VERSIONS, {'isolated-dec11-test': 'v9'})):
                options = api.options('isolated-dec11-test')
            self.assertEqual(options['last'], str(THROUGH))
            self.assertEqual(options['evidence'], inputs[1])
            self.assertFalse(options['evidence']['replayVersionPublished'])
            self.assertEqual(API_VERSIONS, versions)
            self.assertEqual(DATA_MODULES, modules)

    def test_bad_path_session_manifest_cutoff_and_fund_conflicts_are_rejected(self):
        for case in ('path', 'session', 'manifest', 'candidate_cutoff', 'blocked_fund', 'shenzhen_assumed'):
            with self.subTest(case=case), TemporaryDirectory() as temp:
                path = Path(temp)
                directory, _, day, proof, inputs = self.fixture(path, case=case)
                with (patch.object(staging, 'ROOT', directory),
                      patch.object(staging, 'clock', return_value=OBSERVED),
                      patch.object(staging, 'daily_status', return_value=day),
                      patch.object(staging, 'verify_registration', return_value=proof),
                      patch.object(staging, 'admitted', return_value=inputs) as admitted):
                    with self.assertRaises(ValueError):
                        staging.prepare_provider(path / 'candidate', OBSERVED)
                    admitted.assert_not_called()

    def test_valid_seal_does_not_replace_independent_volume_replay(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            directory, bundle, day, proof, frozen = self.fixture(path)
            history, audit, (volume, _) = frozen
            different = (history, audit, (volume, {'510300': {'checked': 3}}))
            with (patch.object(staging, 'ROOT', directory),
                  patch.object(staging, 'clock', return_value=OBSERVED),
                  patch.object(staging, 'daily_status', return_value=day),
                  patch.object(staging, 'verify_registration', return_value=proof),
                  patch.object(staging, 'admitted', return_value=different) as admitted):
                with self.assertRaisesRegex(ValueError, 'independently checked history or volume'):
                    staging.prepare_provider(path / 'candidate', OBSERVED)
                admitted.assert_called_once_with(bundle)

    def fixture(self, path, *, case=None):
        root = path / 'project'
        register = root / 'data/snapshots' / RECEIPT
        create(register / 'started.json', {'label': 'test-only'})
        seal(register)
        checksum = sha(register / 'manifest.json')
        registration = dict(state='captured', coverage='partial', readyAt=READY, receipt=RECEIPT,
                            dueAt='2026-12-12T08:15:00+08:00')
        funds = {code: {'admission': 'unreviewed'} for code in staging.CODES}
        day = dict(phases={'register': registration}, evidence={'funds': funds})
        proof = dict(day=str(THROUGH), readyAt=READY, receiptManifestSha256=checksum, scheduled=True,
                     registrationChecks={'registrationVersion': 2},
                     coveredFundIntervals={'159920': None})
        if case in ('session', 'shenzhen_assumed'):
            if case == 'session':
                proof['day'] = '2026-12-10'
            else:
                proof['coveredFundIntervals']['159920'] = []
        audit = dict(registration=proof, researchAdmission=False, replayVersionPublished=False,
                     replayOpeningBlocked=['513500'])
        volume_checks = {'510300': {'checked': 2}}
        data = (None, (date(2026, 12, 10), THROUGH), {}, set())
        inputs = (data, audit, ({}, volume_checks))
        record = dict(through=str(THROUGH), observedAt=OBSERVED.isoformat(),
                      registration=deepcopy(registration), researchAdmission=False,
                      replayVersionPublished=False, state='candidate_prepared', historicalSessionCount=2,
                      sourceRegisterManifestSha256=checksum, fundCodes=sorted(staging.CODES),
                      blockedAtOpening=['513500'])
        if case == 'path':
            record['registration']['receipt'] = RECEIPT.replace('123abcde', '234abcde')
        elif case == 'manifest':
            record['sourceRegisterManifestSha256'] = '0' * 64
        elif case == 'candidate_cutoff':
            record['observedAt'] = (OBSERVED + timedelta(microseconds=1)).isoformat()
        elif case == 'blocked_fund':
            funds['159920']['admission'] = 'blocked'
        folder = path / 'candidate'
        create(folder / 'candidate.json', record)
        create(folder / 'admission.json', audit)
        create(folder / 'volume.json', volume_checks)
        seal(folder)
        return root, register, day, proof, inputs


if __name__ == '__main__':
    unittest.main()
