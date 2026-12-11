"""Check the sealed December comparison and independently replay blocked orders."""
from decimal import Decimal
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from dec10_change import detail, report
from interactive_backtest import InputError


class Dec10VersionChangeTests(unittest.TestCase):
    def test_only_matured_windows_use_the_published_count_denominator(self):
        proof = report()
        self.assertEqual(proof['newSessions'], ['2026-12-10'])
        self.assertEqual(proof['openingHalts'], ['2026-12-10'])
        self.assertEqual(len(proof['scenarios']), 11)
        achieved = []
        for case in proof['scenarios']:
            for year, window in case['periods'].items():
                with self.subTest(case=case['id'], year=year):
                    older, newer = window['before'], window['after']
                    self.assertEqual(newer['count']-older['count'], 1)
                    self.assertEqual(window['oldMaturitiesUnchanged'], older['count'])
                    new, = window['newWindows']
                    self.assertEqual(new['end'], proof['newThrough'])
                    self.assertEqual(new['blockedOrders'], 0)
                    self.assertEqual(Decimal(new['haltEffectPnl']), 0)
                    self.assertEqual(Decimal(window['delta']['worstPnl']), 0)
                    if window['delta']['reached']:
                        achieved.append((case['id'], year))
        self.assertEqual(achieved, [('market-sp500','2')])

    def test_short_transparent_controls_reproduce_their_simulated_account_difference(self):
        proof = report()
        self.assertEqual({row['scenario'] for row in proof['controls']}, {'market-equal','market-sp500'})
        for row in proof['controls']:
            with self.subTest(case=row['case']):
                replay = detail({'case':row['case']})
                self.assertEqual(replay['case']['kind'], 'diagnostic')
                self.assertEqual(replay['case']['years'], 0)
                actual = replay['actual']['frames'][-1]
                alt = replay['counterfactual']
                blocked, = [o for o in actual['orders'] if o['reason'] == 'opening_halt']
                self.assertEqual(blocked['symbol'], '513500')
                self.assertEqual(blocked['filled'], 0)
                self.assertEqual(blocked['requested'], row['order']['requested'])
                self.assertEqual(Decimal(actual['equity'])-Decimal(alt['curve'][-1]['equity']), alt['effect'])
                self.assertEqual(alt['effect'], Decimal(row['endingEffect']))
        with self.assertRaises(InputError):
            detail({'case':'unknown'})
