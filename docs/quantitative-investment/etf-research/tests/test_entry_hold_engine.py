"""Regression checks for daily versus entry-only ETF confirmations."""
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from compare_three_markets import simulate
from entry_hold_engine import Context, MODELS, prepare, run
from etf_research.data import Dataset, RawBar
from multifactor_strategy import BOND, STOCK, factor_schedule
from technical_factors import technical_schedule


def market(days):
    return {
        s: {day: RawBar(day, price, price, price, price) for day in days}
        for s, price in ((STOCK, Decimal(5)), (BOND, Decimal(100)))
    }


class EntryHoldTests(unittest.TestCase):
    def setUp(self):
        self.days = tuple(date(2024, 1, 8) + timedelta(days=i) for i in range(5))
        signals = {day: {'votes': 2, 'volumeRatio': 1, 'return': 0, 'k': 50, 'd': 50}
                   for day in self.days}
        signals[self.days[0]].update({'volumeRatio': 1.1, 'return': .01, 'k': 51})
        self.ctx = Context(self.days, Decimal(100000), market(self.days), (), signals, set(), 'base')

    def test_entry_gate_is_released_only_after_a_fill_and_resets_each_window(self):
        first, second, third, fourth, fifth = self.days
        self.ctx.signals[fourth]['votes'] = 1
        for model in ('volume_entry', 'rise_entry', 'both_entry', 'kdj_entry'):
            with self.subTest(model=model):
                rows, orders, decisions = run(self.ctx, model)
                self.assertFalse(decisions[first]['holding'])
                self.assertEqual(decisions[second], dict(
                    regime='balanced', transition='hold', holding=True, passed=False))
                self.assertTrue(decisions[fourth]['holding'])
                self.assertEqual(decisions[fourth]['regime'], 'bonds')
                self.assertEqual(rows[-1]['units_510300'], 0)
                self.assertEqual([(o['signal'], o['day']) for o in orders if o['symbol'] == STOCK],
                                 [(first, second), (fourth, fifth)])
                fresh, _, new = run(self.ctx, model, self.days[1:])
                self.assertEqual(fresh[0]['equity'], self.ctx.initial)
                self.assertEqual(new[second], dict(
                    regime='bonds', transition='initial', holding=False, passed=False))
                self.assertEqual(fresh[1]['units_510300'], 0)
                self.assertGreater(rows[2]['units_510300'], 0)
        for model in ('volume_daily', 'kdj_daily'):
            _, orders, _ = run(self.ctx, model)
            self.assertEqual([o['day'] for o in orders if o['symbol'] == STOCK], [second, third])

    def test_volume_and_return_are_separate_strict_conditions(self):
        for ratio, gain, volume, rise in [(1.2, 0, True, False), (1, .01, False, True)]:
            self.ctx.signals[self.days[0]].update({'volumeRatio': ratio, 'return': gain})
            for model, check in [('volume_entry', volume), ('rise_entry', rise), ('both_entry', False)]:
                with self.subTest(model=model, ratio=ratio):
                    _, orders, decisions = run(self.ctx, model, self.days[:1])
                    self.assertEqual(orders, [])
                    self.assertIs(decisions[self.days[0]]['passed'], check)

    def test_blocked_buy_cannot_start_holding_or_trigger_automatic_retry(self):
        first, second, third, fourth, fifth = self.days
        self.ctx.halts.add((second, STOCK))
        self.ctx.signals[second].update(self.ctx.signals[first])
        self.ctx.signals[fourth].update(self.ctx.signals[first])
        _, orders, decisions = run(self.ctx, 'both_entry')
        self.assertEqual(orders[0]['reason'], 'opening_halt')
        self.assertFalse(decisions[second]['holding'])
        self.assertEqual(decisions[third]['regime'], 'bonds')
        self.assertEqual([o['day'] for o in orders if o['symbol'] == STOCK], [second, fifth])

    def test_blocked_sale_keeps_actual_exposure_for_next_close(self):
        _, second, third, *_ = self.days
        self.ctx.signals[second]['votes'] = 1
        self.ctx.halts.add((third, STOCK))
        _, orders, decisions = run(self.ctx, 'kdj_entry')
        blocked = next(o for o in orders if o['day'] == third and o['symbol'] == STOCK)
        self.assertEqual((blocked['side'], blocked['filled']), ('sell', 0))
        self.assertEqual(decisions[third], dict(
            regime='balanced', transition='switch', holding=True, passed=False))

    def test_conflicting_schedules_and_noncontiguous_sessions_are_rejected(self):
        with self.assertRaises(ValueError):
            simulate(self.days, self.ctx.bars, (), set(), {BOND: 1}, schedule={}, on_close=lambda _: None)
        for days in ((), self.days[::2], self.days[::-1]):
            with self.assertRaises(ValueError):
                run(self.ctx, 'base', days)
        with self.assertRaises(ValueError):
            run(self.ctx, 'unregistered')

    def test_prepared_prefix_and_legacy_schedule_equivalence(self):
        history = tuple(self.days[0] - timedelta(days=i) for i in range(120, 0, -1))
        calendar = history + self.days
        bars = market(calendar)
        volumes = {STOCK: dict.fromkeys(calendar, 100)}
        for day, price in zip(self.days, ('5.1', '5.1', '4.9', '5.1', '4.9'), strict=True):
            bars[STOCK][day] = RawBar(day, *([Decimal(price)] * 4))
            volumes[STOCK][day] = 200 if price == '5.1' else 100
        data = Dataset(calendar, bars, (), {})
        with patch('interactive_backtest.inputs', return_value=(data, calendar, bars, set())), \
                patch('technical_factors.volume_inputs', return_value=(volumes, {})):
            ctx = prepare(str(self.days[0]), str(self.days[-1]))
            clipped = prepare(str(self.days[0]), str(self.days[2]))
            with self.assertRaises(ValueError):
                prepare(str(history[-1]), str(self.days[-1]))
        for model in MODELS:
            with self.subTest(model=model):
                rows, orders, decisions = run(ctx, model)
                self.assertEqual(run(clipped, model), (
                    rows[:3], [o for o in orders if o['day'] <= self.days[2]],
                    {day: decisions[day] for day in self.days[:3]}))
        args = history, self.days, self.days, bars, ()
        for model, schedule in (
            ('base', factor_schedule(*args)[1]),
            ('volume_daily', technical_schedule(*args, 'multifactor_volume_v1', volumes)[1]),
            ('kdj_daily', technical_schedule(*args, 'multifactor_kdj_v1', volumes)[1]),
        ):
            expected = simulate(self.days, bars, (), set(), {STOCK: 2, BOND: 2}, schedule=schedule)
            self.assertEqual(run(ctx, model)[:2], expected)
