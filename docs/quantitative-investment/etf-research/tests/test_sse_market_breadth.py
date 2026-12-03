from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_sse_market_breadth import query_day, session_suspensions, summarize_board
from etf_research.policy_events import instant
from etf_research.publication import read
import run_sse_market_breadth_pilot as pilot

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

    def test_suspension_pagination_requires_every_distinct_row(self):
        rows = [dict(productCode=f'600{offset:03d}',type='LXTP',startStopDate='20261201',endStopDate='')
                for offset in range(26)]
        first = dict(result=rows[:25],pageHelp=dict(total=26,pageNo=1,pageSize=25,pageCount=2))
        last = dict(result=rows[25:],pageHelp=dict(total=26,pageNo=2,pageSize=25,pageCount=2))
        seen=[]
        def request(name,url):
            seen.append(name)
            return first if len(seen)==1 else last
        self.assertEqual(len(session_suspensions('20261203',request)),26)
        self.assertEqual(seen,['suspensions','suspensions_02'])
        last['result']=[rows[0]]
        with self.assertRaisesRegex(ValueError,'Duplicate stock suspension'):
            session_suspensions('20261203',lambda name,url:first if name=='suspensions' else last)
        last['result']=[]
        with self.assertRaisesRegex(ValueError,'incomplete'):
            session_suspensions('20261203',lambda name,url:first if name=='suspensions' else last)

    def test_retry_reuses_sealed_success_but_manual_run_never_fills_the_schedule(self):
        stamp = instant('2026-12-03T18:10:01+08:00')
        followup = instant('2026-12-03T18:35:01+08:00')
        first = dict(invocationId='1'*32,activatedAt=stamp.isoformat())
        second = dict(invocationId='2'*32,activatedAt=followup.isoformat())
        complete = dict(status='verified_pilot',checkedAt=stamp.isoformat(),breadth={'eligibleStocks':2314})
        with TemporaryDirectory() as directory:
            root=Path(directory)/'pilot'
            last=dict(mirrorStatus='verified',snapshot='a'*64)
            with patch.object(pilot,'collect',return_value=complete) as collect_sample, patch.object(pilot,'deliver',return_value=last) as archive:
                manual = pilot.run(root,None,None,DAY,stamp)
                verified = pilot.run(root,None,None,DAY,stamp,first)
                retry = pilot.run(root,None,None,DAY,followup,second)
            self.assertEqual(collect_sample.call_count,2)
            self.assertEqual(archive.call_count,3)
            self.assertEqual(manual['mode'],'manual')
            self.assertEqual(verified['run'],retry['run'])
            self.assertEqual(retry['status'],'retained_existing_sample')
            self.assertEqual(retry['trigger'],second)
            proof=read(root/'runs'/str(DAY)/verified['run']/'evidence/started.json')
            self.assertEqual(proof['trigger'],first)

    def test_timer_uses_current_manager_invocation_and_explicit_iso_cutoff(self):
        activated = instant('2026-12-03T18:10:01.125+08:00')
        checked = activated + timedelta(milliseconds=20)
        started = checked + timedelta(milliseconds=30)
        micros = (activated-instant('1970-01-01T00:00:00+00:00'))//timedelta(microseconds=1)
        invocation = '3'*32
        clock = dict(manager_clock=dict(timer=pilot.TIMER,service=pilot.SERVICE,invocation_id=invocation,
                                       last_trigger_usec=micros,start_limit_interval_usec=60_000_000),
                     manager_clock_error=None,manager_clock_checked_at=checked.isoformat())
        env = {'TRIGGER_UNIT':pilot.TIMER,'INVOCATION_ID':invocation,'TRIGGER_TIMER_REALTIME_USEC':'1'}
        with patch.object(pilot,'capture_service_clock',return_value=clock), patch.object(pilot,'datetime') as runtime:
            runtime.now.return_value = started
            day, cutoff, evidence = pilot.scheduled_activation(env)
            self.assertEqual(day,DAY)
            self.assertEqual(cutoff,started)
            self.assertEqual(instant(evidence['activatedAt']),activated)
            clock['manager_clock']['invocation_id'] = '4'*32
            with self.assertRaisesRegex(ValueError,'clock could not be verified'):
                pilot.scheduled_activation(env)
