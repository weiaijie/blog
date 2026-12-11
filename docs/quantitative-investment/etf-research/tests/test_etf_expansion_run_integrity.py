"""A damaged scheduled receipt remains in the run denominator without counting as a capture."""

from datetime import datetime, time, timedelta
import unittest
from unittest.mock import patch

import test_etf_expansion_review as review_fixture
from etf_research.policy_events import TZ
from verify_etf_expansion_run import audit_run


class ExpansionRunIntegrityTests(unittest.TestCase):
    def test_four_day_run_keeps_broken_close_and_register_in_separate_denominators(self):
        # Reuse the established synthetic timer and receipt fixtures. The status reader
        # still validates the actual trial manifests and raw request ledgers on disk.
        fixture = review_fixture.ExpansionReviewTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        days = fixture.days[:4]
        close_bundles, register_bundles = [], []
        for day in days:
            close_bundles.append(fixture.receipt(day, 'close')[0])
            register_bundles.append(fixture.receipt(day, 'register')[0])
        observed = datetime.combine(days[-1] + timedelta(days=1), time(10), TZ)

        with (patch('verify_etf_expansion_run.verify_close', side_effect=fixture.replay_test_receipt) as close,
              patch('verify_etf_expansion_run.verify_registration', side_effect=fixture.replay_test_receipt) as register):
            normal = audit_run(fixture.root, observed)
            for broken in (close_bundles[1], register_bundles[2]):
                body = broken/'result.json'
                body.write_bytes(body.read_bytes() + b' ')
            close.reset_mock()
            register.reset_mock()
            damaged = audit_run(fixture.root, observed)

        self.assertEqual((normal['elapsedSessions'], normal['targetSessions'], normal['scheduledPairs']), (4, 30, 4))
        legacy_phase = dict(on_time=4, late=0, failed=0, not_captured=0, unsealed=0, awaiting_receipt=0, upcoming=0)
        self.assertEqual(normal['runCoverage']['phases'], dict(close=legacy_phase, register=legacy_phase))

        self.assertEqual((damaged['elapsedSessions'], damaged['targetSessions'], damaged['scheduledPairs']), (4, 30, 2))
        coverage = damaged['runCoverage']
        self.assertEqual(coverage['sessionsNotYetObserved'], 26)
        self.assertEqual(coverage['onTimePairDays'], [str(days[0]), str(days[3])])
        self.assertEqual(coverage['fullScheduledCloseDays'], [str(days[0]), str(days[2]), str(days[3])])
        for phase in ('close', 'register'):
            self.assertEqual(coverage['phases'][phase], dict(legacy_phase, on_time=3, invalid_receipt=1))
            self.assertEqual(sum(coverage['phases'][phase].values()), 4)
        for number, phase in ((1, 'close'), (2, 'register')):
            receipt = damaged['days'][number]['phases'][phase]
            self.assertEqual((receipt['state'], receipt['timing']), ('invalid_receipt', 'invalid_receipt'))
            self.assertIsNone(receipt['verification'])
        self.assertEqual(close.call_count, 3)
        self.assertEqual(register.call_count, 3)
        self.assertNotIn(close_bundles[1], [item.args[1] for item in close.call_args_list])
        self.assertNotIn(register_bundles[2], [item.args[1] for item in register.call_args_list])


if __name__ == '__main__':
    unittest.main()
