"""Guard the December 9 evidence gate and the archived November 27 behavior."""
from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from audit_suspensions import validate
import dec09_market_data as release
import interactive_backtest as work
import nov27_market_data
import recent_backtest as api
from research_profile import DEC09, NOV27


class December9Tests(unittest.TestCase):
    def test_new_evidence_appends_eight_complete_sessions_to_all_four_quotes(self):
        (base, calendar, bars, halts), audit, _ = release.admitted()
        (old_base, old_calendar, old_bars, old_halts), _, _ = nov27_market_data.admitted()
        added = calendar[len(old_calendar):]
        self.assertEqual(list(map(str, added)), audit['addedSessions'])
        self.assertEqual(len(added), 8)
        self.assertEqual(added[-1], date(2026, 12, 9))
        self.assertEqual(calendar[:len(old_calendar)], old_calendar)
        self.assertEqual(base.dividends, old_base.dividends)
        for symbol, history in old_bars.items():
            self.assertEqual({day: bars[symbol][day] for day in history}, history)
            self.assertEqual(set(bars[symbol]) - set(history), set(added))
        self.assertEqual({(str(day), code) for day, code in halts - old_halts},
                         {(day, '513500') for day in
                          ('2026-11-30', '2026-12-01', '2026-12-04', '2026-12-09')})
        self.assertEqual(len(audit['domesticDailyChecks']), 8)
        self.assertEqual(audit['noticesReviewed'], 16)
        self.assertEqual(len(audit['failedResponses']), 5)

    def test_register_still_requires_next_utc_date(self):
        records, _, _ = release.response_records()
        for key in ('register_all', 'register_513500'):
            with self.subTest(key=key):
                path, meta = records[key]
                same_utc_day = dict(meta, requested_at_utc='2026-12-09T23:59:59+00:00')
                with self.assertRaisesRegex(ValueError, 'Uncompleted or invalid query interval'):
                    validate(same_utc_day, path.read_bytes())

    def test_v7_rejects_unadmitted_day_and_blocks_only_the_stopped_leg(self):
        self.assertEqual(api.options(NOV27)['last'], '2026-11-27')
        self.assertEqual(api.options(DEC09)['replayEndpoint'], '/api/v7/backtest/replay')
        for start, end in (('2026-11-27', '2026-11-30'), ('2026-11-30', '2026-12-01'),
                           ('2026-12-03', '2026-12-04'), ('2026-12-08', '2026-12-09')):
            with self.subTest(end=end):
                params = dict(work.DEFAULTS, start=start, end=end, weights='0,1,0,1')
                with self.assertRaises(work.InputError):
                    api.calculate('account', params, NOV27)
                result = api.calculate('account', params, DEC09)
                orders = {row['symbol']: row for row in result['orders']}
                self.assertEqual(orders['513500']['filled'], 0)
                self.assertEqual(orders['513500']['reason'], 'opening_halt')
                self.assertGreater(orders['511010']['filled'], 0)
        with self.assertRaises(work.InputError):
            api.calculate('account', dict(params, end='2026-12-10'), DEC09)
