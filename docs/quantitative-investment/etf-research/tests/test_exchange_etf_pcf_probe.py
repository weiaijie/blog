from datetime import date, timedelta
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from etf_research.policy_events import instant
from etf_research.publication import create, encoded, read, sha, verify_bundle
from probe_exchange_etf_pcf import EXCHANGE_SQL, analyze, capture_plan

SOURCE=ROOT/'data/snapshots/20261127-disclosure-followup'


class ExchangePcfProbeTests(unittest.TestCase):
    def replay(self,name):
        sample=SOURCE/name
        verify_bundle(sample)
        saved=read(sample/'result.json')
        self.assertEqual(analyze(sample,instant(saved['checkedAt'])),saved)
        return saved

    def test_sse_and_manager_match_for_the_same_two_dates(self):
        control=self.replay('pcf-positive-control')
        self.assertEqual((control['valuationOn'],control['effectiveOn']),('2026-11-26','2026-11-27'))
        self.assertEqual(control['exchange']['navCny'],'141.3710')
        self.assertEqual(control['manager']['navCny'],'141.371')
        self.assertTrue(control['matched'])

    def test_public_prior_valuation_does_not_match_current_manager_nav(self):
        today=self.replay('pcf-1127')
        self.assertEqual((today['valuationOn'],today['effectiveOn']),('2026-11-27','2026-11-30'))
        self.assertEqual(today['exchange']['state'],'different_dates')
        self.assertEqual(today['exchange']['valuationOn'],'2026-11-26')
        self.assertEqual(today['manager']['state'],'exact_dates')
        self.assertEqual(today['manager']['navCny'],'141.339')
        self.assertIsNone(today['matched'])

    def test_huatai_nav_compares_only_against_the_exact_exchange_dates(self):
        manager_snapshot=ROOT/'data/snapshots/20261203T165934Z-ec8e25a5-policy-etf-day'
        day=date(2026,12,3)
        started=instant('2026-12-04T08:34:00+08:00')
        checked=started+timedelta(seconds=1)
        calendar,effective,urls=capture_plan(day,started,symbol='510300')
        nav=(manager_snapshot/'nav_510300.body').read_bytes()
        with TemporaryDirectory() as temp:
            folder=Path(temp)
            create(folder/'run.json',dict(symbol='510300',valuationOn=str(day),effectiveOn=str(effective),
                                          startedAt=started.isoformat(),calendarSha256=calendar.digest))
            (folder/'nav_510300.body').write_bytes(nav)
            exchange=folder/'exchange.body'
            for valuation,pcf_date,nav_value,basket,expected in (
                ('20261202','20261203','4.1529','3737610',None),
                ('20261203','20261204','4.1366','3722940',True),
                ('20261203','20261204','4.1367','3723030',False),
            ):
                data=dict(sqlId=EXCHANGE_SQL,fieldErrors={},actionErrors=[],actionMessages=[],result=[
                    dict(TRADE_CODE='510300',FUND_COMP_NAME='华泰柏瑞基金管理有限公司',
                         NAV='￥'+nav_value,NAVPERCU='￥'+basket,CREATION_REDEMPTION_UNIT='900000',
                         PRE_TRADING_DAY=valuation,TRADING_DAY=pcf_date)])
                exchange.write_bytes(encoded(data))
                requests=[dict(name=name,url=url,final_url=url,requested_at_utc=started.isoformat(),
                               receivedAt=checked.isoformat(),sha256=sha(folder/(name+'.body')),
                               status=200,curl_exit=0,metrics={'ssl_verify_result':0}) for name,url in urls.items()]
                (folder/'requests.json').write_bytes(encoded(requests))
                report=analyze(folder,checked)
                self.assertEqual(report['symbol'],'510300')
                self.assertEqual(report['manager']['state'],'exact_valuation')
                self.assertEqual(report['manager']['valuationOn'],str(day))
                self.assertIs(report['matched'],expected)
