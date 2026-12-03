from datetime import date
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_sse_market_breadth import query_day, summarize_board

DAY = date(2026,12,3)


def quote(code, close, previous, volume=1, phase='E110    '):
    close, previous = Decimal(close), Decimal(previous)
    return (code,'',0,0,0,close,previous,0,volume,0,phase,close-previous,0,'ASH','')


class ShanghaiBreadthTests(unittest.TestCase):
    def test_scope_exclusions_keep_flat_trades_in_denominator(self):
        quotes = {row[0]:row for row in (
            quote('600001','11','10'), quote('600002','9','10'), quote('600003','10','10'),
            quote('600004','10','10',volume=0,phase='P010    '), quote('600005','11','10'),
            quote('600006','11','0'), quote('689009','11','10'),
        )}
        roster = {code:dict(LIST_DATE='20261101',DELIST_DATE='-') for code in quotes}
        roster['600005']['LIST_DATE']='20261203'
        breadth = summarize_board(DAY,quotes,roster,{'600004'},excluded={'689009'})
        self.assertEqual(breadth['movement'],dict(up=1,down=1,flat=1))
        self.assertEqual(breadth['listedStocks'],6)
        self.assertEqual(breadth['excluded'],dict(depositaryReceipts=['689009'],suspended=['600004'],
                                                 firstListingDay=['600005'],withoutPositiveReference=['600006']))
        with self.assertRaisesRegex(ValueError,'suspension evidence conflicts'):
            summarize_board(DAY,quotes,roster,set(),excluded={'689009'})
        roster['600004']['DELIST_DATE']='20261203'
        with self.assertRaisesRegex(ValueError,'listed universe differ'):
            summarize_board(DAY,quotes,roster,{'600004'},excluded={'689009'})

    def test_latest_quote_cannot_be_replayed_as_an_earlier_session(self):
        response = dict(date=20261203,time=162903,total=1,begin=0,end=1,list=[quote('600001','11','10')])
        with self.assertRaisesRegex(ValueError,'dates or publication clocks differ'):
            query_day(date(2026,12,2),lambda name,url:response)
        response['end']=0
        with self.assertRaisesRegex(ValueError,'Incomplete quote page'):
            query_day(DAY,lambda name,url:response)
