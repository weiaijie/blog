"""Pin the new published maturity cohort and replay the only threshold crossing."""
from decimal import Decimal
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from nov20_dec10_change import detail, report


class LongVersionChangeTests(unittest.TestCase):
    def test_matured_and_short_controls_have_separate_denominators(self):
        evidence = report()
        self.assertEqual(len(evidence['newSessions']), 14)
        self.assertEqual(len(evidence['openingHalts']), 7)
        self.assertEqual(len(evidence['scenarios']), 11)
        self.assertEqual(len(evidence['controls']), 14)
        self.assertEqual(evidence['openingHaltBreakdown'],
                         [dict(day='2026-12-01', symbol='513500', blockedOrders=30)])
        total = 0
        for scenario in evidence['scenarios']:
            periods = scenario['periods']
            self.assertEqual(sum(window['blockedOrders'] for period in periods.values()
                                 for window in period['newWindows']), scenario['newHaltBlockedOrders'])
            for period in periods.values():
                self.assertEqual(period['addedMaturities'], 14)
                self.assertEqual(len(period['newWindows']), 14)
                self.assertEqual(period['after']['count']-period['before']['count'], 14)
                self.assertEqual(period['haltEffect']['reached'],
                                 sum(item['haltTargetDelta'] for item in period['newWindows']))
                total += len(period['newWindows'])
        self.assertEqual(total, 308)
        self.assertTrue(all(evidence['cases'][row['case']]['years'] == 0 for row in evidence['controls']))

    def test_actual_replay_and_counterfactual_cross_four_percent_in_one_window(self):
        evidence = report()
        crossing, = [window for scenario in evidence['scenarios'] for period in scenario['periods'].values()
                     for window in period['newWindows'] if window['haltTargetDelta']]
        self.assertEqual(crossing['case'], 'market-sp500-1-new-2025-12-09')
        self.assertGreaterEqual(Decimal(crossing['annualized_return']), Decimal('0.04'))
        self.assertLess(Decimal(crossing['withoutHaltAnnualizedReturn']), Decimal('0.04'))
        replay = detail({'case':crossing['case']})
        actual = replay['actual']['frames'][-1]['equity']
        alt = replay['counterfactual']['curve'][-1]['equity']
        self.assertEqual(actual-alt, Decimal('10.60'))
        day, = [frame for frame in replay['actual']['frames'] if str(frame['date']) == '2026-12-01']
        order, = [row for row in day['orders'] if row['reason'] == 'opening_halt']
        self.assertEqual((order['symbol'], order['requested'], order['filled']), ('513500', 400, 0))
