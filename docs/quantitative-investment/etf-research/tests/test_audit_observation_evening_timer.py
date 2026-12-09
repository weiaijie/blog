from datetime import datetime, timedelta, timezone
import json
import unittest

from audit_observation_evening_timer import SERVICE, completed_run
from etf_research.observation_slots import TIMER
from etf_research.policy_events import TZ


class EveningTimerEvidenceTests(unittest.TestCase):
    def journal(self, *, manager='done', stdout=True, invocation_matches=True):
        slot = datetime(2026,12,9,19,40,tzinfo=TZ)
        epoch = datetime(1970,1,1,tzinfo=timezone.utc)

        def stamp(value):
            return int((value-epoch)//timedelta(microseconds=1))

        activation = slot+timedelta(microseconds=573600)
        logged = slot+timedelta(seconds=3)
        finished = logged+timedelta(microseconds=200)
        invocation = '1'*32
        message = dict(trigger=dict(unit=TIMER,invocationId=invocation,
                                    timerRealtimeUsec=stamp(slot-timedelta(hours=11)),
                                    managerTimer=dict(lastTriggerUsec=stamp(activation))),
                       attempts=[],progress={})
        records = [
            dict(__REALTIME_TIMESTAMP=str(stamp(logged)),_SYSTEMD_USER_UNIT=SERVICE,_TRANSPORT='stdout',
                 _SYSTEMD_INVOCATION_ID=invocation if invocation_matches else '2'*32,
                 MESSAGE=json.dumps(message) if stdout else None),
            dict(__REALTIME_TIMESTAMP=str(stamp(finished)), USER_UNIT=SERVICE, JOB_TYPE='start', JOB_RESULT=manager),
        ]
        return records,slot,activation,finished

    def test_use_manager_activation_with_the_same_completed_invocation(self):
        records,slot,activation,finished = self.journal()
        result = completed_run(records,slot,finished)
        self.assertEqual(result[0],'1'*32)
        self.assertEqual(result[1],activation)
        self.assertEqual(result[3],finished)
        with self.assertRaisesRegex(ValueError,'manager completion'):
            completed_run(records,slot,finished-timedelta(microseconds=1))

    def test_truncated_stdout_or_failed_manager_is_not_a_completed_run(self):
        for options in ({'stdout':False},{'manager':'failed'}):
            records,slot,_,finished = self.journal(**options)
            with self.subTest(options=options),self.assertRaisesRegex(ValueError,'manager completion'):
                completed_run(records,slot,finished)

    def test_journal_invocation_must_match_original_result(self):
        records,slot,_,finished = self.journal(invocation_matches=False)
        with self.assertRaisesRegex(ValueError,'recorded invocation'):
            completed_run(records,slot,finished)


if __name__ == '__main__':
    unittest.main()
