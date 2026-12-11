"""Verify append-only four-ETF admission and the former v7 boundary."""
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from audit_suspensions import validate
import dec09_market_data as prior
import dec10_market_data as release
import interactive_backtest as work
import recent_backtest as api
from research_profile import DEC09, DEC10


class December10Tests(unittest.TestCase):
    def test_prior_admission_still_matches_the_sealed_v7_receipt(self):
        archive = json.loads((ROOT / 'reports/2026-12-11-dec09-replay/admission.json').read_bytes())
        self.assertEqual(api.options(DEC09)['evidence'], archive)

    def test_only_verified_session_appended_to_all_four_price_series(self):
        old, _, _ = prior.admitted()
        new, audit, _ = release.admitted()
        base, calendar, series, halts = new
        older, old_calendar, old_series, old_halts = old
        day = release.THROUGH

        self.assertEqual(calendar, (*old_calendar, day))
        self.assertEqual(base.dividends, older.dividends)
        self.assertEqual(audit['addedSessions'], [str(day)])
        self.assertEqual(halts - old_halts, {(day, '513500')})
        for code, rows in series.items():
            self.assertEqual({d: bar for d, bar in rows.items() if d != day}, old_series[code])
            self.assertIn(day, rows)
        self.assertEqual({code: row['exactVolumeMatches'] for code, row in audit['offshoreVolumeChecks'].items()},
                         {'513500': 1, '159920': 1})
        for key in ('register_all', 'register_513500'):
            selected = audit['sources'][key]
            folder = ROOT / 'data/snapshots' / selected['snapshot']
            records = json.loads((folder / 'requests.json').read_bytes())
            meta = next(row for row in records if row['name'] == key)
            premature = dict(meta, requested_at_utc='2026-12-10T23:59:59+00:00',
                             final_url=meta['effective_url'])
            with self.assertRaisesRegex(ValueError, 'Uncompleted or invalid query interval'):
                validate(premature, (folder / (key + '.body')).read_bytes())

    def test_prior_version_rejects_new_day_and_v8_blocks_only_sp500_opening(self):
        params = dict(work.DEFAULTS, start='2026-12-09', end='2026-12-10', weights='0,1,0,1')
        with self.assertRaises(work.InputError):
            api.calculate('account', params, DEC09)
        result = api.calculate('account', params, DEC10)
        orders = {row['symbol']: row for row in result['orders']}
        self.assertEqual(result['dataVersion'], DEC10)
        self.assertEqual(orders['513500']['filled'], 0)
        self.assertEqual(orders['513500']['reason'], 'opening_halt')
        self.assertGreater(orders['511010']['filled'], 0)
        with self.assertRaises(work.InputError):
            api.calculate('account', dict(params, end='2026-12-11'), DEC10)
