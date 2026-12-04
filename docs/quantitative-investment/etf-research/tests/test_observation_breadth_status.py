from datetime import date, timedelta
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from etf_research.policy_events import instant
from etf_research.publication import create
from observation_breadth_status import SERVICE, TIMER, breadth_view

DAY = date(2026,12,4)
RUN = '4'*32


def stamp(clock):
    return instant('2026-12-04T'+clock+'+08:00')


def fake_attempt(root, *, scheduled=True, first_mirror_status='verified'):
    attempt = root/'runs'/str(DAY)/RUN
    phase = stamp('18:10:00.250000')
    started = phase+timedelta(milliseconds=50)
    invoked = (phase-instant('1970-01-01T00:00:00Z'))//timedelta(microseconds=1)
    trigger=dict(invocationId=RUN,activatedAt=phase.isoformat(),manager_clock_checked_at=started.isoformat(),
                 manager_clock_error=None, manager_clock=dict(invocation_id=RUN,timer=TIMER,service=SERVICE,
                     last_trigger_usec=invoked,start_limit_interval_usec=60_000_000))
    create(attempt/'evidence/started.json',dict(day=str(DAY),startedAt=started.isoformat(),
           mode='scheduled' if scheduled else 'manual',trigger=trigger if scheduled else None))
    create(attempt/'evidence/result.json',dict(day=str(DAY),status='verified_pilot',checkedAt=stamp('18:11:00').isoformat(),
           breadth=dict(eligibleStocks=5,movement=dict(up=3,down=1,flat=1),advancingShare='0.6',
                        exchangeSnapshotAt=stamp('16:29:03').isoformat())))
    create(attempt/'delivery/first.json',dict(checkedAt=stamp('18:12:00').isoformat(),snapshot='a'*64, mirrorStatus=first_mirror_status))
    return attempt


class BreadthCoverageTests(unittest.TestCase):
    def test_waits_for_the_schedule_and_marks_a_missed_collection_only_after_retry(self):
        with TemporaryDirectory() as folder, patch('observation_breadth_status.reference_sample',return_value=None):
            root=Path(folder)
            states={'15:59:59':'awaiting_close','16:00:00':'awaiting_first_slot','18:10:00':'awaiting_receipt',
                    '18:22:00':'awaiting_retry','18:35:00':'awaiting_receipt','18:47:00':'missing_receipt'}
            for clock,value in states.items():
                self.assertEqual(breadth_view(ROOT,root,root,root,DAY,stamp(clock))['state'],value)
            self.assertEqual(breadth_view(ROOT,root,root,root,date(2026,12,5),stamp('18:47:00'))['state'],'non_trading_day')
            self.assertEqual(breadth_view(ROOT,root,root,root,date(2026,12,3),stamp('18:47:00'))['state'],'before_pilot')

    def test_as_of_hides_the_result_until_its_visible_dual_archive_receipt(self):
        with TemporaryDirectory() as folder, patch('observation_breadth_status.reference_sample',return_value=None):
            root=Path(folder)
            fake_attempt(root)
            with patch('observation_breadth_status.check_delivery',return_value=True) as receipt:
                hidden = breadth_view(ROOT,root,root,root,DAY,stamp('18:11:59.999999'))
                self.assertIsNone(hidden['scheduledSample'])
                self.assertEqual(hidden['attempts'][0]['state'],'pending_receipt')
                receipt.assert_not_called()
                ready = breadth_view(ROOT,root,root,root,DAY,stamp('18:12:00'))
                self.assertEqual(ready['state'],'verified')
                self.assertEqual(ready['scheduledSample']['sample']['eligibleStocks'],5)
                self.assertEqual(ready['scheduledSample']['slot'],stamp('18:10:00').isoformat())
                receipt.return_value=False
                mirrored = breadth_view(ROOT,root,root,root,DAY,stamp('18:12:01'))
                self.assertEqual(mirrored['state'],'mirror_pending')
                self.assertIsNone(mirrored['attempts'][0]['sample'])
                self.assertIsNone(mirrored['scheduledSample'])
                receipt.side_effect=ValueError('mirror changed')
                invalid = breadth_view(ROOT,root,root,root,DAY,stamp('18:12:01'))
                self.assertEqual(invalid['state'],'evidence_unverified')
                self.assertIsNone(invalid['scheduledSample'])

    def test_same_snapshot_recheck_keeps_the_first_verified_time(self):
        with TemporaryDirectory() as folder, patch('observation_breadth_status.reference_sample', return_value=None):
            root = Path(folder)
            attempt = fake_attempt(root)
            first = stamp('18:12:00')
            later = stamp('18:35:05')
            create(attempt/'delivery/recheck.json', dict(checkedAt=later.isoformat(),
                   snapshot='a'*64, mirrorStatus='verified'))
            with patch('observation_breadth_status.check_delivery', return_value=True):
                for observed, checked in ((later, later), (later-timedelta(microseconds=1), first)):
                    row = breadth_view(ROOT, root, root, root, DAY, observed)['scheduledSample']
                    self.assertEqual(row['readyAt'], first.isoformat())
                    self.assertEqual(row['lastCheckedAt'], checked.isoformat())

    def test_unverified_historical_receipt_cannot_backdate_a_valid_recheck(self):
        for status in ('failed', 'verified'):
            with self.subTest(status=status), TemporaryDirectory() as folder, patch(
                    'observation_breadth_status.reference_sample', return_value=None):
                root = Path(folder)
                attempt = fake_attempt(root, first_mirror_status=status)
                later = stamp('18:35:05')
                create(attempt/'delivery/recheck.json', dict(checkedAt=later.isoformat(),
                       snapshot='a'*64, mirrorStatus='verified'))

                def verify(_attempt, delivery, *_):
                    if delivery['checkedAt'] == later.isoformat():
                        return True
                    if status == 'failed':
                        return False
                    raise ValueError('Historical mirror receipt is invalid')

                with patch('observation_breadth_status.check_delivery', side_effect=verify):
                    before = breadth_view(ROOT, root, root, root, DAY, later-timedelta(microseconds=1))
                    self.assertIsNone(before['scheduledSample'])
                    row = breadth_view(ROOT, root, root, root, DAY, later)['scheduledSample']
                    self.assertEqual(row['readyAt'], later.isoformat())
                    self.assertEqual(row['lastCheckedAt'], later.isoformat())

    def test_manual_run_stays_visible_without_filling_a_scheduled_gap(self):
        with TemporaryDirectory() as folder, patch('observation_breadth_status.reference_sample',return_value=None):
            root=Path(folder)
            fake_attempt(root,scheduled=False)
            with patch('observation_breadth_status.check_delivery',return_value=True):
                view = breadth_view(ROOT,root,root,root,DAY,stamp('18:47:01'))
            self.assertEqual(view['state'],'missing_receipt')
            self.assertIsNone(view['scheduledSample'])
            self.assertEqual(view['attempts'][0]['mode'],'manual')
            self.assertEqual(view['attempts'][0]['state'],'verified')
