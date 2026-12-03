from datetime import date
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from etf_research.backtrader_adapter import replay_targets
from etf_research.data import Dataset, RawBar


class ForwardFillRangeTests(unittest.TestCase):
    def test_rejected_open_has_no_fill_and_next_rebalance_uses_its_own_prior_equity(self):
        anchor, entry, prior, month = days = tuple(map(date.fromisoformat,
            ('2026-11-05','2026-11-06','2026-11-30','2026-12-01')))
        stocks = {day: RawBar(day,D(10),D(11),D(9),D(10)) for day in days}
        bonds = {day: RawBar(day,D(100),D(105),D(99),D(104) if day>=prior else D(100))
                 for day in days}
        bonds[entry] = RawBar(entry,D(100),D('100.040'),D(99),D(100))
        bonds[month] = RawBar(month,D(104),D(105),D(103),D(104))
        data = Dataset(days, {'510300':stocks,'511010':bonds}, (), {})
        weights = {'510300': D('.5'), '511010': D('.5')}
        schedule = {entry:(anchor,weights), month:(prior,weights)}
        unrestricted = replay_targets(data, {}, target_weights=schedule)
        ranged = replay_targets(data, {}, target_weights=schedule, reject_outside_daily_range=True)

        unguarded = next(row for row in unrestricted['journal'] if row['day']==entry and row['symbol']=='511010')
        self.assertEqual(unguarded['fill_price'], D('100.050'))
        blocked = next(row for row in ranged['decisions'] if row['day']==entry and row['symbol']=='511010')
        self.assertEqual(blocked['filled_units'], 0)
        self.assertEqual(blocked['reason'], 'modeled_fill_outside_daily_range')
        self.assertEqual(ranged['daily'][2]['units_511010'], 0)
        stock_rebalance = next(row for row in ranged['decisions'] if row['day']==month and row['symbol']=='510300')
        self.assertEqual((stock_rebalance['side'],stock_rebalance['target_units']), ('sell',4900))
        self.assertFalse(any(row['day']==month and row['symbol']=='510300' for row in unrestricted['decisions']))
