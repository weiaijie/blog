from datetime import date
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

from etf_research.policy_events import instant

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from audit_daily_source_timing import daily_source_view


class DailySourceTimingTests(unittest.TestCase):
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
