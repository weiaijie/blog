from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / folder) for folder in ('src', 'scripts')]

from compare_three_markets import simulate
from entry_hold_attribution import SYMBOLS, paired, quick_reentries
from etf_research.accounting import Dividend
from multifactor_strategy import BOND, STOCK


class EntryHoldAttributionTests(TestCase):
    def accounts(self):
        days = [date(2020, 1, 2)]
        while len(days) < 7:
            next_day = days[-1] + timedelta(days=1)
            while next_day.weekday() >= 5:
                next_day += timedelta(days=1)
            days.append(next_day)

        def series(opens, closes):
            result = {}
            for day, o, c in zip(days, opens.split(), closes.split(), strict=True):
                a, b = D(o), D(c)
                result[day] = SimpleNamespace(open=a, close=b, low=min(a, b), high=max(a, b))
            return result

        bars = {
            STOCK: series('4 4.01 4.03 4.02 4.05 4.06 4.07', '4 4.04 4.10 4.04 4.09 4.08 4.10'),
            BOND: series('100 100 100.01 99.99 100.01 100.02 100.03', '100 100.01 100 100.02 100.02 100.03 100.04'),
        }
        # The reference sells on the record date. The stock-holding comparison
        # keeps the dividend. The later blocked sell must not create a new episode.
        dividend = Dividend(STOCK, days[0], days[2], days[3], days[4], D('.06'))
        ctx = SimpleNamespace(initial=D(100000), bars=bars, events=(dividend,))
        mix = {STOCK: 2, BOND: 2}
        cash = {BOND: 1}
        halts = {(days[5], STOCK)}
        model, reference = 'both_entry', 'volume_daily'
        plans = {
            model: {days[1]: mix},
            reference: {days[1]: mix, days[2]: cash, days[4]: mix, days[5]: cash},
        }
        books = {}
        for name, plan in plans.items():
            schedule = {day: {'denominators': allocation} for day, allocation in plan.items()}
            daily, orders = simulate(days, bars, ctx.events, halts, mix, initial=ctx.initial, schedule=schedule)
            books[name] = (daily, orders, {})
        return days, ctx, books, model, reference

    def test_daily_sums_and_episode_dividend_path(self):
        days, ctx, books, model, reference = self.accounts()
        result = paired(ctx, model, reference, books)
        target, baseline = (books[name][0] for name in (model, reference))
        self.assertEqual(result['days'][0]['change'], 0)
        self.assertEqual(result['increases'][0], days[2])
        for row, left, right in zip(result['days'], target, baseline, strict=True):
            self.assertEqual(tuple(row['byEtf']), SYMBOLS)
            self.assertEqual(row['cumulative'], left['equity'] - right['equity'])
            self.assertEqual(sum(p['net'] for p in row['cumulativeByEtf'].values()), row['cumulative'])
            self.assertEqual(row['cumulativeTotals']['net'], row['cumulative'])
        summary = result['shortReentries']
        self.assertEqual((summary['count'], summary['modelCount'], summary['modelStillHeldThroughout']), (1, 0, 1))
        self.assertEqual(summary['outsideEpisodesGap'] + summary['netPathDifference'],
                         result['difference']['accountChange'])
        episode, = summary['episodes']
        self.assertEqual((episode['startingClose'], episode['exitDate'], episode['reentryDate']),
                         tuple(days[i] for i in (1, 2, 4)))
        self.assertEqual((episode['flatSessions'], episode['modelHeldSessions']), (2, 2))
        self.assertEqual(episode['staticHoldEquity'], target[4]['equity'])
        self.assertEqual(episode['staticHoldDelta'], baseline[4]['equity'] - target[4]['equity'])
        rights = target[2]['units_' + STOCK] * ctx.events[0].per_share
        self.assertGreater(rights, 0)
        self.assertEqual(episode['staticHoldDividend'][STOCK], rights)
        self.assertEqual(episode['difference']['byEtf'][STOCK]['dividend'], rights)
        self.assertEqual(sum(episode['stockPriceEffect'].values()),
                         episode['difference']['byEtf'][STOCK]['price'])
        self.assertGreater(episode['stockPriceEffect']['capturedUpside'], 0)
        self.assertLess(episode['stockPriceEffect']['extraDownside'], 0)
        self.assertGreater(episode['referenceTradingCosts'], episode['modelTradingCosts'])
        blocked = [o for o in books[reference][1] if o['day'] == days[5] and o['symbol'] == STOCK]
        self.assertEqual((blocked[0]['filled'], blocked[0]['reason']), (0, 'opening_halt'))

    def test_short_reentry_cutoff_and_unclosed_exit(self):
        holdings = (0, 100, 0, 0, 0, 0, 0, 100, 0, 0, 0, 0, 0, 0, 100, 0)
        daily = [{'units_' + STOCK: amount} for amount in holdings]
        self.assertEqual(list(quick_reentries(daily)), [(2, 7)])

    def test_compact_mode_and_inconsistent_book(self):
        _, ctx, books, model, reference = self.accounts()
        full = paired(ctx, model, reference, books)
        expected = {k: v for k, v in full.items() if k != 'days'}
        self.assertEqual(paired(ctx, model, reference, books, include_days=False), expected)
        daily, orders, decisions = books[model]
        with self.assertRaisesRegex(ValueError, 'ordered account dates'):
            paired(ctx, model, reference, dict(books, **{model: (daily[::-1], orders, decisions)}))
        wrong = [dict(row) for row in daily]
        wrong[-1]['equity'] += D('.01')
        with self.assertRaisesRegex(ValueError, 'differs from closing account'):
            paired(ctx, model, reference, dict(books, **{model: (wrong, orders, decisions)}))
