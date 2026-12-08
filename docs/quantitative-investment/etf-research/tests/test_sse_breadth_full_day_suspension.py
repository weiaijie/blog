from datetime import date
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_sse_market_breadth import session_suspensions, summarize_board
from observation_breadth_status import breadth_view
from etf_research.policy_events import instant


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

    def test_dashboard_reference_uses_verified_same_day_manual_sample(self):
        project = Path(__file__).resolve().parents[1]
        day = date(2026, 12, 8)
        ready = instant('2026-12-08T23:35:42+08:00')
        run = 'a'*32
        summary = dict(day=str(day), eligibleStocks=2315)
        row = dict(run=run, mode='manual', state='verified', slot=None, readyAt=ready.isoformat(),
                   sample=summary, snapshot='b'*64)
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root/'runs'/str(day)/run).mkdir(parents=True)
            with patch('observation_breadth_status.attempt_at', return_value=row), patch(
                'observation_breadth_status.reference_sample', return_value=None,
            ):
                result = breadth_view(project, root, root, root, day, ready)
                self.assertEqual(result['referenceSample']['eligibleStocks'], 2315)
                self.assertEqual(result['referenceSample']['readyAt'], ready.isoformat())
                self.assertIsNone(result['scheduledSample'])
                self.assertEqual(result['state'], 'missing_receipt')
