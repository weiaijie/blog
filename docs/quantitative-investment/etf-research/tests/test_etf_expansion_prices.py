"""Guard the candidate release's historical and volume evidence boundaries."""
from datetime import date
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from etf_expansion_prices import audit_prices, tencent_bars


class CandidatePriceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bars, cls.volumes, cls.report = audit_prices()

    def test_report_reproduces_and_only_qualified_rows_are_exposed(self):
        archived = json.loads((ROOT / 'reports/2026-12-11-expansion-prices/prices.json').read_bytes())
        self.assertEqual(self.report, archived)
        self.assertEqual(sum(len(rows) for rows in self.bars.values()), 5485)
        for code, bars in self.bars.items():
            self.assertEqual(bars.keys(), self.volumes[code].keys())
            self.assertEqual(max(bars), date(2026, 12, 10))
        self.assertFalse(self.report['researchAdmission'])
        self.assertTrue(all(not row['researchAdmission'] for row in self.report['funds'].values()))

    def test_liquidity_cutoff_and_historical_exception(self):
        funds = self.report['funds']
        self.assertEqual(sum(fund['priceAndLiquidityPassed'] for fund in funds.values()), 7)
        self.assertEqual(sum(len(fund['failedResponses']) for fund in funds.values()), 53)
        for fund in funds.values():
            self.assertTrue(fund['liquidity']['passed'])
            self.assertEqual(fund['liquidity']['days'], 60)
            self.assertEqual(fund['liquidity']['thresholdCny'], '10000000')
        self.assertEqual(funds['513100']['threeSourcePriceDays'], 727)
        self.assertFalse(funds['513100']['priceAndLiquidityPassed'])
        self.assertEqual(set(funds['513100']['volumeIssues']), {'2025-04-07'})
        self.assertNotIn(date(2025, 4, 7), self.bars['513100'])
        self.assertFalse(funds['511160']['hasTwoYearCalendarSpan'])
        self.assertEqual(min(self.bars['511160']), date(2025, 1, 6))

    def test_tencent_default_raw_rejects_mismatched_or_adjusted_identity(self):
        raw = [['2026-12-10', '1.0', '1.0', '1.0', '1.0', '10']]
        with self.assertRaisesRegex(ValueError, 'response symbol'):
            tencent_bars(json.dumps({'code': 0, 'data': {'sh510300': {'day': raw}}}), 'sh', '518880')
        with self.assertRaisesRegex(ValueError, 'adjusted'):
            tencent_bars(json.dumps({'code': 0, 'data': {'sh518880': {'qfqday': raw}}}), 'sh', '518880')
        funds = self.report['funds']
        self.assertEqual(funds['511130']['tencentOnlyThirdSourceDays'], 406)
        self.assertEqual(funds['518880']['tencentOnlyThirdSourceDays'], 727)
        self.assertEqual(funds['513180']['tencentOnlyThirdSourceDays'], 727)
