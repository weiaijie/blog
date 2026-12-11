"""Test the isolated December 11 candidate without publishing a new profile."""
from datetime import datetime, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import dec11_market_data as candidate
import interactive_backtest as work
import recent_backtest as api
from research_profile import DEC10, API_VERSIONS
from verify_dec11_replay_inputs import checked_inputs


class December11CandidateTests(unittest.TestCase):
    def test_actual_close_waits_for_scheduled_registration_before_creating_output(self):
        versions = API_VERSIONS.copy()
        with TemporaryDirectory() as directory:
            output = Path(directory) / 'candidate'
            cutoff = datetime(2026, 12, 11, 11, 10, tzinfo=timezone.utc)
            result = candidate.prepare(output, cutoff)
            self.assertEqual(result['state'], 'awaiting_scheduled_registration')
            self.assertEqual(result['registration']['state'], 'upcoming')
            self.assertFalse(result['researchAdmission'])
            self.assertFalse(output.exists())
        with self.assertRaisesRegex(ValueError, 'sealed December 11 scheduled registration'):
            candidate.admitted(None)
        self.assertEqual(API_VERSIONS, versions)
        self.assertEqual(api.options(DEC10)['last'], '2026-12-10')

    def test_candidate_only_extends_verified_series_and_preserves_prior_accounting(self):
        # The real close is replayed; this separate test value represents a qualifying register.
        checked, prior, new_bars, shares, checks = checked_inputs()
        qualified = dict(checked, replayOpeningBlocked=['513500'])
        with patch.object(candidate, 'checked_inputs', return_value=(qualified, prior, new_bars, shares, checks)):
            data, audit, (volume, _) = candidate.admitted(Path('test-only-register'))

        day = candidate.THROUGH
        earlier, _, (older_volumes, _) = prior
        old_base, old_days, old_bars, old_halts = earlier
        base, days, bars, halts = data
        self.assertEqual(days, (*old_days, day))
        self.assertEqual(base.sessions, (*old_base.sessions, day))
        self.assertEqual(base.dividends, old_base.dividends)
        self.assertEqual(halts - old_halts, {(day, '513500')})
        for code, rows in bars.items():
            self.assertEqual(rows[day], new_bars[code][day])
            self.assertEqual({value: row for value, row in rows.items() if value != day}, old_bars[code])
        self.assertEqual(volume.keys(), older_volumes.keys())
        for code, rows in volume.items():
            self.assertEqual(rows[day], shares[code][day])
            self.assertEqual({value: row for value, row in rows.items() if value != day}, older_volumes[code])
        self.assertEqual(audit['addedSessions'], [str(day)])
        self.assertFalse(audit['replayVersionPublished'])

        params = dict(work.DEFAULTS, start='2026-12-10', end=str(day), weights='0,1,0,1')
        with (patch.object(work, 'inputs', return_value=data),
              patch.object(work, 'data_end', return_value=day)):
            orders = {row['symbol']: row for row in work.backtest(params)['orders']}
        self.assertEqual(orders['513500']['filled'], 0)
        self.assertEqual(orders['513500']['reason'], 'opening_halt')
        self.assertGreater(orders['511010']['filled'], 0)
