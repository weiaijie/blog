"""Test exact quarterly sources, visible dates and known portfolio exposure."""
from datetime import date
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import etf_expansion_holdings as holdings


class QuarterlyExpansionHoldingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audit = holdings.build(date(2026, 12, 11))

    def test_fund_rows_cover_the_reports_and_reconcile_to_nav(self):
        self.assertEqual(len(self.audit['funds']), 12)
        self.assertEqual(sum(len(fund['positions']) for fund in self.audit['funds'].values()), 113)
        for code, fund in self.audit['funds'].items():
            with self.subTest(code=code):
                expected = sum(row['fair_value_cny'] for row in fund['positions']) / fund['net_assets_cny']
                self.assertLess(abs(expected - fund['disclosed_nav_fraction']), D('1e-24'))
                self.assertEqual(fund['remaining_nav_fraction'] + fund['disclosed_nav_fraction'], 1)
                self.assertIsNone(fund['index_top_ten'])
                self.assertTrue(fund['source']['captured_at_utc'])
        self.assertEqual(len(self.audit['funds']['511160']['positions']), 5)
        self.assertEqual([row['code'] for row in self.audit['funds']['518880']['positions']], ['Au9999'])

    def test_release_date_only_cannot_supply_same_day_holdings(self):
        self.assertEqual(holdings.build(date(2026, 10, 27))['funds'], {})
        self.assertEqual(holdings.build(date(2026, 10, 27))['status'], 'not_yet_available')

    def test_overlapping_positions_and_keep_distinct_markets(self):
        us = self.audit['portfolios']['us_equity']
        alphabet = us['direct_positions']['US:Alphabet']
        self.assertEqual(len(us['repeated_across_funds']), 9)
        self.assertEqual(set(alphabet['funds']['513100']['securities']), {'GOOG', 'GOOGL'})
        self.assertEqual(set(alphabet['funds']['513500']['securities']), {'GOOG', 'GOOGL'})
        self.assertEqual(alphabet['portfolio_fraction'].quantize(D('.000001')), D('.026735'))
        hk = self.audit['portfolios']['hk_equity']
        self.assertEqual(hk['repeated_across_funds'], ['HK:00700', 'HK:09988', 'HK:01810'])
        self.assertEqual(hk['direct_positions']['HK:00700']['portfolio_fraction'].quantize(D('.000001')), D('.038703'))
        self.assertIsNone(self.audit['funds']['513180']['complementary_disclosure']['nested_fund']['underlying_positions'])

    def test_treasury_aliases_merge_and_do_not_expand_coverage(self):
        case = self.audit['portfolios']['government_duration']
        issues = [item for key, item in case['direct_positions'].items() if key.startswith('GB:')]
        self.assertEqual(len(issues), 13)
        overlap = case['direct_positions']['GB:2026年记账式附息（八期）国债']
        self.assertEqual(set(overlap['funds']['511010']['securities']), {'019834', '260008'})
        self.assertEqual(case['repeated_across_funds'], [])
        with self.assertRaisesRegex(ValueError, 'must sum to one'):
            holdings.portfolio_exposure(self.audit['funds'], {'510300': '0.2'}, {})
