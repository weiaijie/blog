from datetime import date, time
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

from etf_research.policy_events import instant
from etf_research.publication import create

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from audit_daily_source_timing import (
    DAILY_SERVICE, START_REQUEST_BLOCKED, UNIT_STARTING, audit_service_journal, close_readiness, daily_source_view,
)


class DailySourceTimingTests(unittest.TestCase):
    def test_service_journal_distinguishes_refused_start_from_executed_attempt(self):
        at = instant('2026-12-03T16:12:04+08:00')
        later = instant('2026-12-03T16:14:04+08:00')
        def stamp(value):
            return {'__REALTIME_TIMESTAMP': str(int(value.timestamp())*1_000_000)}

        path = 'reports/operations/first'
        missing = 'reports/operations/second'
        view = dict(day='2026-12-03', attempts=[dict(operation=key) for key in (path,missing)])
        record = dict(operation=path, started_at_utc='2026-12-03T16:12:00+08:00',
                      finished_at_utc=at.isoformat(), result={'status':'blocked'},
                      systemd_trigger={'invocation_id':'a'*32})
        process = dict(stamp(at), _SYSTEMD_USER_UNIT=DAILY_SERVICE, _TRANSPORT='stdout',
                       _SYSTEMD_INVOCATION_ID='a'*32, MESSAGE=json.dumps(record))
        manager = dict(stamp(at), USER_UNIT=DAILY_SERVICE, _COMM='systemd', MESSAGE_ID=UNIT_STARTING,
                       JOB_TYPE='start')
        refused = dict(stamp(later), USER_UNIT=DAILY_SERVICE, _COMM='systemd', MESSAGE=START_REQUEST_BLOCKED)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            create(root/path/'result.json',record)
            audited = audit_service_journal(root,view,later,[manager,process,refused])
            self.assertEqual(audited['verifiedPriceOperations'],[path])
            self.assertEqual(audited['withoutJournalMatch'],[missing])
            self.assertEqual(len(audited['managerStarts']),1)
            self.assertEqual(len(audited['processResults']),1)
            self.assertEqual(len(audited['startRequestsRefused']),1)
            self.assertEqual(audit_service_journal(root,view,at,[refused])['startRequestsRefused'],[])

    def test_close_readiness_keeps_the_cutoff_separate_from_later_evidence(self):
        day = date(2026, 12, 4)
        earlier = instant('2026-12-04T20:14:59.999999+08:00')
        cutoff = instant('2026-12-04T20:15:00+08:00')
        later = instant('2026-12-04T20:15:00.000001+08:00')
        proof = dict(availableAt=later.isoformat(), evidence=[{'sha256':'a'*64}])
        with patch('audit_daily_source_timing.admitted_prices', side_effect=[None,None,None,proof]) as lookup:
            self.assertEqual(close_readiness(ROOT,[day],earlier,time(20,15))['counts'], {'awaiting_cutoff':1})
            self.assertEqual(close_readiness(ROOT,[day],cutoff,time(20,15))['counts'], {'publication_missing':1})
            late = close_readiness(ROOT,[day],later,time(20,15))['sessions'][0]
            self.assertEqual((late['status'],late['availableAt']), ('verified_later',later.isoformat()))
            self.assertEqual(late['evidence'], proof['evidence'])
            updated = dict(proof,availableAt=cutoff.isoformat())
            lookup.side_effect = None
            lookup.return_value = updated
            self.assertEqual(close_readiness(ROOT,[day],cutoff,time(20,15))['counts'], {'verified_by_cutoff':1})
            lookup.assert_called_with(ROOT,day,cutoff,allow_catchup=True)

    def test_default_date_advances_at_close_without_requiring_publication(self):
        prior, today = date(2026, 12, 3), date(2026, 12, 4)
        before = instant('2026-12-04T15:59:59+08:00')
        closed = instant('2026-12-04T16:00:00+08:00')
        with (patch('audit_daily_source_timing.calendar_at', return_value=SimpleNamespace(ranges={'2026': []})),
              patch('audit_daily_source_timing.day_view') as check):
            check.return_value = dict(day=str(prior), scheduledPublishAt='2026-12-03T17:10:13+08:00',
                                      blockedAttempts=6, attempts=[{'result':'published'}])
            self.assertEqual(daily_source_view(ROOT, before)['status'], 'published')
            check.assert_called_once_with(ROOT, prior, before)
            self.assertEqual(daily_source_view(ROOT, before, today)['status'], 'waiting_close')
            check.assert_called_once()
            check.return_value = dict(day=str(today), scheduledPublishAt=None,
                                      blockedAttempts=0, attempts=[])
            current = daily_source_view(ROOT, closed)
            self.assertEqual((current['day'], current['status']), (str(today), 'no_receipts'))
            check.assert_called_with(ROOT, today, closed)
