"""Verify the November 27 evidence gate and the preserved November 26 boundary."""
from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import interactive_backtest as work
import nov27_market_data as release
import recent_backtest as api
from research_profile import NOV26, NOV27


class November27Tests(unittest.TestCase):
    def test_same_utc_day_register_is_rejected(self):
        records = release.extension.extension_records(
            release.THROUGH, release.THROUGH, release.MARKET, release.CONTROL, release.SEALS,
        )
        with self.assertRaisesRegex(ValueError, 'Uncompleted or invalid query interval'):
            release.extension.review_notices(records, release.THROUGH, release.THROUGH)

    def test_version_adds_one_session_without_changing_prior_orders(self):
        options = api.options(NOV27)
        self.assertEqual(options['replayEndpoint'], '/api/v6/backtest/replay')
        self.assertEqual(options['evidence']['addedSessions'], ['2026-11-27'])
        self.assertEqual(options['evidence']['openingHalts'], [])
        self.assertEqual(
            {symbol: row['shares'] for symbol, row in options['evidence']['offshoreVolumeChecks'].items()},
            {'513500': 131203942, '159920': 290791000},
        )
        self.assertEqual(api.options(NOV26)['last'], '2026-11-26')
        params = dict(work.DEFAULTS, start='2026-11-25', end='2026-11-26', weights='0,1,0,1')
        self.assertEqual(
            api.calculate('account', params, NOV26)['orders'],
            api.calculate('account', params, NOV27)['orders'],
        )
        params.update(start='2026-11-26', end='2026-11-27')
        with self.assertRaises(work.InputError):
            api.calculate('account', params, NOV26)
        result = api.calculate('account', params, NOV27)
        self.assertEqual(result['summary']['end'], date(2026, 11, 27))
        order = next(row for row in result['orders'] if row['symbol'] == '513500')
        self.assertGreater(order['filled'], 0)
