from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from verify_dec11_replay_inputs import CODES, DAY, audit, verify_opening_limits


class Dec11ReplayInputTests(unittest.TestCase):
    def test_real_close_and_controls_wait_for_register(self):
        report = audit()
        self.assertEqual(report['status'], 'awaiting_cross_utc_register')
        self.assertEqual(report['previousThrough'], '2026-12-10')
        self.assertEqual(set(report['quotes']), set(CODES))
        for quote in report['quotes'].values():
            self.assertTrue(all(quote['unchangedOverlap'].values()))
        self.assertEqual(report['quotes']['159920']['volume'], 205848100)
        self.assertEqual(report['documentControls']['cninfo']['count'], 2)
        self.assertIsNone(report['registration'])
        self.assertFalse(report['researchAdmission'])

    def test_registration_requires_both_announced_halts_and_same_day(self):
        announced = {'513500', '513100'}
        stamp = '20261211'
        synthetic = {
            'day': str(DAY),
            'registrationChecks': {
                'registrationVersion': 2,
                'targetedFundChecks': {code: {'state': 'rows_agree'} for code in announced},
            },
            'coveredFundIntervals': {
                '510300': [], '511010': [], '159920': None,
                **{
                    code: [dict(secCode=code, startStopDate=stamp, endStopDate=stamp,
                                startStopType='LSTP', stopTime='915')]
                    for code in announced
                },
            },
        }
        self.assertEqual(verify_opening_limits(synthetic, DAY, announced), ['513500'])
        wrong_day = dict(synthetic, day='2026-12-10')
        with self.assertRaisesRegex(ValueError, 'same exchange day'):
            verify_opening_limits(wrong_day, DAY, announced)
        conflict = deepcopy(synthetic)
        conflict['registrationChecks']['targetedFundChecks']['513100']['state'] = 'conflict'
        with self.assertRaisesRegex(ValueError, 'matching notice'):
            verify_opening_limits(conflict, DAY, announced)
