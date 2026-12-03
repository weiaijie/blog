from datetime import date
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from audit_forward_ledger import reconcile_account
from etf_research.accounting import Dividend


class ForwardLedgerAuditTests(unittest.TestCase):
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
