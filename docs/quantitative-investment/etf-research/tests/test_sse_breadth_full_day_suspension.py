from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_sse_market_breadth import session_suspensions, summarize_board


class FullDaySuspensionTests(unittest.TestCase):
    def test_only_full_day_single_session_record_is_recognized(self):
        known = dict(productCode='603778', type='LSTP', controlType='TR',
                     stopTime='WH', startStopDate='20261208', endStopDate='20261208')
        rows = [known, dict(known, productCode='600002', stopTime='PM'),
                dict(known, productCode='600003', endStopDate='20261209'),
                dict(known, productCode='600004', type='unknown')]
        response = dict(result=rows, pageHelp=dict(total=4,pageNo=1,pageSize=25,pageCount=1))
        self.assertEqual(session_suspensions('20261208', lambda *_: response), {'603778'})

    def test_closed_suspension_requires_consistent_no_trade_and_exchange_record(self):
        day = date(2026, 12, 8)
        code = '603778'
        roster = {code: dict(LIST_DATE='20200101', DELIST_DATE='-')}
        row = [code, '', 0,0,0, 5,5,0, 0,0, 'E010    ',0,0,'ASH','']
        result = summarize_board(day, {code: row}, roster, {code}, excluded=set())
        self.assertEqual(result['excluded']['suspended'], [code])
        self.assertEqual(result['movement'], {'up':0,'down':0,'flat':0})
        with self.assertRaisesRegex(ValueError, 'suspension evidence conflicts'):
            summarize_board(day, {code: row}, roster, set(), excluded=set())
        for index, value in ((2, 5), (8, 100), (9, 500), (10, 'E110    ')):
            with self.subTest(index=index):
                changed = row.copy()
                changed[index] = value
                with self.assertRaisesRegex(ValueError, 'suspension evidence conflicts'):
                    summarize_board(day, {code: changed}, roster, {code}, excluded=set())
