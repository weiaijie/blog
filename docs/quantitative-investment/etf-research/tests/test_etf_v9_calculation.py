"""Verify v8 controls and the isolated calculation, using no live v9 inputs."""

from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from research_profile import API_VERSIONS, DATA_MODULES, DEC10
import verify_etf_v9_calculation as check


class IsolatedV9CalculationTests(unittest.TestCase):
    def test_current_v9_waiting_does_not_run_any_account(self):
        cutoff = datetime.fromisoformat('2026-12-11T18:29:11+00:00')
        with (patch.object(check, 'verify_v8_control') as v8,
              patch.object(check, 'candidate_calculate') as v9):
            result = check.verify_candidate(None, cutoff)
        self.assertEqual(result['state'], 'awaiting_scheduled_registration')
        self.assertFalse(result['researchAdmission'])
        self.assertFalse(result['replayVersionPublished'])
        self.assertNotIn('openingControl', result)
        v8.assert_not_called()
        v9.assert_not_called()

    def test_published_v8_reconciles_trade_holdings_dividends_and_default_reports(self):
        result = check.verify_v8_control()
        opening = result['controls']['openingHalt']
        dividend = result['controls']['officialDividend']
        self.assertEqual(result['profile'], DEC10)
        self.assertEqual(result['through'], '2026-12-10')
        self.assertEqual((opening['haltedOrder']['requested'], opening['haltedOrder']['filled']), (19600, 0))
        self.assertEqual(opening['filledTreasuryOrder']['filled'], 300)
        self.assertEqual(opening['prefixSteps'], opening['sessions'] - 1)
        self.assertEqual(dividend['dividendPayments'][0]['symbol'], '511010')
        self.assertEqual(dividend['paymentDayCashHeld'], 1)
        self.assertEqual(len(dividend['dailyBalances']), dividend['sessions'])
        self.assertEqual(set(result['defaultArchiveSha256']), {'method-windows', 'technical-factors'})

    def test_private_operation_binding_matches_real_v8_fixture_without_profile_mutation(self):
        # Use the published December 10 provider solely to exercise the generic binding,
        # and keep this fixture out of the December 11 candidate workflow.
        fixture = check.api.data_module(DEC10)
        versions, modules = API_VERSIONS.copy(), DATA_MODULES.copy()
        raw = dict(check.HALT_CONTROL, model='allocation', step='all')
        actual = check.candidate_calculate(fixture, 'replay', raw)
        standard = check.api.calculate('replay', check.checked_parameters('replay', raw), DEC10)
        self.assertEqual(actual, {key: value for key, value in standard.items()
                                  if key not in ('dataVersion', 'admittedThrough')})
        self.assertEqual(API_VERSIONS, versions)
        self.assertEqual(DATA_MODULES, modules)

    def test_cash_and_order_mismatches_block_the_calculation(self):
        provider = check.api.data_module(DEC10)
        inputs, _, _ = provider.admitted()
        events = inputs[0].dividends
        raw = check.HALT_CONTROL
        account = check.api.calculate('account', check.checked_parameters('account', raw), DEC10)
        frames = dict(raw, model='allocation', step='all')
        replay = check.api.calculate('replay', check.checked_parameters('replay', frames), DEC10)
        altered = deepcopy(replay)
        altered['frames'][-1]['availableCash'] += Decimal('0.01')
        with self.assertRaisesRegex(ValueError, 'cash do not reconcile'):
            check.reconcile(account, altered, events)
        altered = deepcopy(replay)
        altered['frames'][-1]['orders'][0]['filled'] += 100
        with self.assertRaisesRegex(ValueError, 'orders disagree'):
            check.reconcile(account, altered, events)


if __name__ == '__main__':
    unittest.main()
