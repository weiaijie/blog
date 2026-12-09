from copy import deepcopy
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from audit_forward_ledger import (
    audit_anniversaries, audit_opening_history, audit_progress, published_forward_inputs, reconcile_account,
)
from etf_research.accounting import Dividend
from etf_research.policy_events import instant
from forward_milestones import screen


class ForwardLedgerAuditTests(unittest.TestCase):
    def test_opening_reconciles_original_marks_and_first_bound_predecessor(self):
        cutoff = instant('2026-11-09T17:10:08.583372+08:00')
        state, _, prices, _, _ = published_forward_inputs(ROOT,cutoff)
        result = audit_opening_history(ROOT,state,prices['data'],cutoff)
        anchor, following = result['checkpoints']
        self.assertEqual((anchor['valuationSessions'],anchor['accounts'],anchor['trades']),(1,18,0))
        self.assertEqual([D(value) for value in anchor['initialBalancesCny']],[D('100000')])
        self.assertEqual(following['trades'],21)
        self.assertFalse(following['earliestOperation']['hasAccountPointers'])
        self.assertEqual(result['firstBoundPublication']['predecessorSha256'],following['checkpointSha256'])
        self.assertEqual(result['firstBoundPublication']['availableAt'],cutoff.isoformat())
        altered = deepcopy(state)
        next(iter(altered['portfolios'].values()))['daily'][0]['equity'] = '90000'
        with self.assertRaisesRegex(ValueError,'Opening ledger or input prefix differs'):
            audit_opening_history(ROOT,altered,prices['data'],cutoff)
        self.assertIsNone(published_forward_inputs(ROOT,instant('2026-11-09T17:10:08.583371+08:00')))

    def test_anniversaries_use_the_bound_close_and_check_targets_and_benchmarks(self):
        days = tuple(map(date.fromisoformat, ('2026-11-05','2027-05-04','2027-05-05','2027-11-04',
                                             '2027-11-05','2027-11-08','2028-11-03','2028-11-06','2028-11-07')))
        balances = {
            'monthly_50_50': ('100000','98000','101000','88000','104000','92000','106900','87000','119000'),
            'bond_hold': ('100000','100300','101400','103900','105000','106000','110550','110600','111000'),
            'cash': ('100000',)*len(days),
        }
        accounts, portfolios = {}, {}
        for strategy, equities in balances.items():
            name = strategy+'_base'
            journal = []
            rows = []
            for index,(day,equity) in enumerate(zip(days,equities,strict=True)):
                traded = strategy=='monthly_50_50' and index in (1,5)
                commission, tax, slippage = ('5','1','0.5') if traded else ('0','0','0')
                rows.append(dict(day=str(day),endingEquityCny=equity,trades=int(traded),
                                 symbols={'510300':dict(commissionCny=commission,sellTaxCny=tax,slippageCny=slippage)}))
                if traded:
                    journal.append(dict(day=str(day),kind='trade',commission=commission,tax=tax,
                                        fill_price='4.005', raw_price='4.000', units=100))
            accounts[name] = dict(days=rows)
            portfolios[name] = dict(summary=dict(initial_cash='100000',strategy=strategy,scenario='base'),
                                    daily=[dict(equity=equity) for equity in equities],journal=journal)
        publication = dict(checkpointSha256='a'*64)
        windows = [
            dict(months=6,anniversary=str(days[2]),state='complete',endSession=str(days[2]),valuationSessions=3,
                 accounts=screen(portfolios,days[:3]),publication=publication),
            dict(months=12,anniversary=str(days[4]),state='complete',endSession=str(days[4]),valuationSessions=5,
                 accounts=screen(portfolios,days[:5],annualized=True),publication=publication),
            dict(months=24,anniversary='2028-11-05',state='accumulating'),
        ]
        six, year, two = audit_anniversaries(accounts,windows)
        self.assertEqual(six['checkedAccounts'],3)
        self.assertIsNone(six['accounts']['monthly_50_50_base']['netAnnualized'])
        self.assertEqual(year['publication'],publication)
        self.assertTrue(year['accounts']['monthly_50_50_base']['atLeast4Pct'])
        self.assertFalse(year['accounts']['monthly_50_50_base']['atLeast5Pct'])
        self.assertTrue(year['accounts']['bond_hold_base']['atLeast5Pct'])
        annual = year['accounts']['monthly_50_50_base']
        self.assertEqual((annual['trades'],D(annual['totalCostCny'])),(1,D('6.5')))
        self.assertEqual(annual['recovery']['recoveredOn'],str(days[4]))
        self.assertEqual(annual['recovery']['troughToRecoverySessions'],1)
        self.assertEqual(two['checkedAccounts'],0)
        progress = screen(portfolios,days)
        self.assertIsNone(audit_progress(accounts,progress)['accounts']['monthly_50_50_base']['netAnnualized'])
        cases = (
            ('netAnnualized', .04, 'return, drawdown or threshold differs'),
            ('maxCloseDrawdown', 0.0, 'return, drawdown or threshold differs'),
            ('recovery', None, 'drawdown recovery differs'),
            ('netReturnVsBond', 0.0, 'Progress benchmark differs'),
        )
        for field, altered, reason in cases:
            with self.subTest(progress=field):
                changed = deepcopy(progress)
                changed['monthly_50_50_base'][field] = altered
                with self.assertRaisesRegex(ValueError, reason):
                    audit_progress(accounts,changed)
        with self.assertRaisesRegex(ValueError,'Incomplete anniversary exposes account results'):
            audit_anniversaries(accounts,[dict(windows[2],accounts=progress)])
        windows[2].update(state='complete',endSession=str(days[7]),valuationSessions=8,
                          accounts=screen(portfolios,days[:8],annualized=True),publication=publication)
        two = audit_anniversaries(accounts,windows)[2]
        self.assertEqual(two['endSession'],'2028-11-06')
        self.assertFalse(two['accounts']['monthly_50_50_base']['atLeast4Pct'])
        self.assertTrue(two['accounts']['bond_hold_base']['atLeast5Pct'])
        two_year = two['accounts']['monthly_50_50_base']
        self.assertEqual((two_year['trades'],D(two_year['totalCostCny'])),(2,D('13.0')))
        self.assertIsNone(two_year['recovery']['recoveredOn'])
        self.assertEqual(two_year['recovery']['troughOn'],str(days[7]))
        row = windows[1]['accounts']['monthly_50_50_base']
        for field in ('commissionsCny','taxCny','slippageCny','totalCostCny','trades'):
            with self.subTest(field=field):
                before = row[field]
                row[field] = 2 if field=='trades' else str(D(before)+D('.01'))
                with self.assertRaisesRegex(ValueError,'trades or costs differ'):
                    audit_anniversaries(accounts,windows)
                row[field] = before
        windows[2]['accounts']['monthly_50_50_base']['recovery']['recoveredOn'] = str(days[8])
        with self.assertRaisesRegex(ValueError,'drawdown recovery differs'):
            audit_anniversaries(accounts,windows)
        windows[2]['accounts']['monthly_50_50_base']['recovery']['recoveredOn'] = None
        windows[1]['accounts']['monthly_50_50_base']['atLeast4Pct'] = False
        with self.assertRaisesRegex(ValueError,'threshold differs'):
            audit_anniversaries(accounts,windows)
        windows[1]['accounts']['monthly_50_50_base']['atLeast4Pct'] = True
        windows[1]['accounts']['monthly_50_50_base']['netReturnVsBond'] = 0
        with self.assertRaisesRegex(ValueError,'benchmark differs'):
            audit_anniversaries(accounts,windows)

    def test_accrual_payment_day_lock_and_buy_sell_attribution(self):
        days = tuple(map(date.fromisoformat, ('2026-11-05','2026-11-06','2026-11-09','2026-11-10','2026-11-11')))
        symbol = '510300'
        bars = {symbol:{day:SimpleNamespace(open=D(open_), close=D(close), low=D(9), high=D(12))
                        for day, (open_,close) in zip(days, (('10','10'),('10','11'),('10.2','10.2'),
                                                            ('10.2','10.2'),('10.2','10.2')), strict=True)},
                '511010':{day:SimpleNamespace(close=D(100)) for day in days}}
        events = (Dividend(symbol, days[0], days[1], days[2], days[3], D('.8')),)
        data = SimpleNamespace(bars=bars, dividends=events)

        def row(day, cash, available, receivable, units, equity):
            return dict(date=str(day), cash=cash, available_cash=available, receivables=receivable,
                        units_510300=units, units_511010=0, equity=equity)

        def trade(day, side, raw, fill, notional):
            return dict(day=str(days[day]), signal_date=str(days[day-1]), kind='trade', symbol=symbol,
                        side=side, units=100, raw_price=raw, fill_price=fill, notional=notional, commission='5', tax='0')

        portfolio = dict(summary=dict(scenario='base',initial_cash='100000'),
                         daily=[row(days[0],'100000','100000','0',0,'100000'),
                                row(days[1],'98994.5','98994.5','0',100,'100094.5'),
                                row(days[2],'98994.5','98994.5','80',100,'100094.5'),
                                row(days[3],'100088.9','100008.9','0',0,'100088.9'),
                                row(days[4],'100088.9','100088.9','0',0,'100088.9')],
                         journal=[trade(1,'buy','10','10.005','1000.5'),
                                  dict(day=str(days[1]),kind='record_entitlement',symbol=symbol,units=100),
                                  dict(day=str(days[2]),kind='dividend_receivable',symbol=symbol,amount='80'),
                                  dict(day=str(days[3]),kind='dividend_paid',symbol=symbol,amount='80'),
                                  trade(3,'sell','10.2','10.194','1019.4')])
        metrics = dict(trades=2,netPnlCny='88.9',commissionsCny='10',taxCny='0',slippageCny='1.1')
        result = reconcile_account(data, days, portfolio, metrics)
        self.assertEqual(D(result['totals']['netPnlCny']), D('88.9'))
        self.assertEqual(D(result['totals']['dividendIncomeCny']), D(80))
        self.assertEqual(D(result['days'][2]['netPnlCny']), D(0))
        self.assertEqual(D(result['days'][3]['netPnlCny']), D('-5.6'))
        bars[symbol][days[3]].low = D('10.195')
        outside = reconcile_account(data, days, portfolio, metrics)
        self.assertEqual(outside['totals'], result['totals'])
        self.assertEqual(D(outside['fillsOutsideDailyRange'][0]['rangeExcessCny']), D('.1'))
        portfolio['daily'][3]['available_cash'] = portfolio['daily'][3]['cash']
        with self.assertRaisesRegex(ValueError, 'daily P/L do not reconcile'):
            reconcile_account(data, days, portfolio, metrics)
