"""Test the common-window comparison on a deterministic synthetic exchange calendar."""
from datetime import date
from decimal import Decimal as D
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from compare_three_markets import simulate
from etf_expansion_replay import common_sessions, compare
from etf_research.accounting import InstrumentRules
from etf_research.data import RawBar


class ExpansionReplayTests(unittest.TestCase):
    def setUp(self):
        self.days = tuple(date(year, month, 5) for year in (2024, 2025, 2026) for month in range(1, 13))
        self.codes = ('510300', '510500', '511010')
        self.rules = {code: InstrumentRules(100, D('.001'), False) for code in self.codes}
        self.bars = {}
        for code in self.codes:
            self.bars[code] = {}
            for i, day in enumerate(self.days):
                price = D('2') - D('.001') * i if code == '510500' else D('2') + D('.001') * i
                self.bars[code][day] = RawBar(day, price, price + D('.02'), price - D('.02'), price)
        self.windows = {code: (self.days[0], self.days[-1]) for code in self.codes}

    def test_common_clock_candidate_and_reference_have_identical_endpoints(self):
        config = json.loads((ROOT/'config/etf_expansion_comparisons.json').read_bytes())
        self.windows['510500'] = (self.days[2], self.days[-1])
        report = compare(config, config['comparisons'][0], calendar=self.days, bars=self.bars,
                         windows=self.windows, events=(), halts=(), instruments=self.rules)
        self.assertEqual(report['firstSession'], '2024-03-05')
        self.assertEqual(report['sessionCount'], 34)
        for duration, reference in report['periods']['reference'].items():
            other = report['periods']['candidate'][duration]
            self.assertEqual(other['count'], reference['count'])
            self.assertLess(other['maximumDrawdown'], reference['maximumDrawdown'])
            self.assertIsNone(other['worstWindow']['recovery'])

    def test_missing_official_day_or_instrument_stops_comparison(self):
        pivot = self.days[7]
        self.bars['510500'].pop(pivot)
        with self.assertRaisesRegex(ValueError, 'quote gap'):
            common_sessions(self.days, self.bars, self.windows, self.codes)
        self.windows.pop('510500')
        with self.assertRaisesRegex(ValueError, 'no reviewed'):
            common_sessions(self.days, self.bars, self.windows, self.codes)

    def test_new_symbol_uses_same_halt_and_cash_accounting(self):
        days, orders = simulate(self.days[:2], self.bars, (), {(self.days[1], '510500')},
                                {'510500': 2, '511010': 2}, instruments=self.rules)
        self.assertIn('units_510500', days[-1])
        stock, treasury = orders
        self.assertEqual(stock['symbol'], '510500')
        self.assertEqual(stock['reason'], 'opening_halt')
        self.assertEqual(stock['filled'], 0)
        self.assertGreater(treasury['filled'], 0)
        self.assertGreater(days[-1]['available_cash'], 0)
