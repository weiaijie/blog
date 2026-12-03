import unittest
from decimal import Decimal as D

from observation_baseline_audit import price_statistics, verify_input


class BaselineAuditTests(unittest.TestCase):
    def test_dividend_offsets_ex_date_gap_and_only_last_five_ratios_enter_short_return(self):
        # The early price gain is outside the five-day window. The later ex-date drop
        # is offset by cash, giving one nonzero return across the twenty sessions.
        closes = [D(100)] + [D(110)] * 15 + [D(108)] * 5
        cash = [D(0)] * 15 + [D(2)] + [D(0)] * 4
        short, long, volatility = price_statistics(closes, cash)
        self.assertEqual(short, D(0))
        self.assertEqual(long, D('.1'))
        self.assertAlmostEqual(float(volatility), .1 * 19**.5 / 20, places=15)

    def test_time_bound_source_rejects_matching_value_ready_after_cutoff(self):
        ready = '2026-11-30T08:52:00.000001+08:00'
        cutoff = '2026-11-30T08:52:00+08:00'
        inputs = dict(entryDay='2026-11-30', anchorDay='2026-11-27',
                      evidenceCutoff=cutoff, computedAt=ready,
                      cells={'turnover20': dict(asOf='2026-11-27', verified=True, value=2,
                                               receivedAt=cutoff, dependencyReadyAt=[ready],
                                               evidence=[], readyAt=ready)})
        with self.assertRaisesRegex(ValueError, 'clock|time'):
            verify_input(inputs, 'turnover20', D(2), cutoff, [ready], [])
