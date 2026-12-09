from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from audit_observation_evening_timer import SERVICE
from audit_observation_morning_timer import audit_morning
from etf_research.observation_slots import CALENDAR, POLL_TIMES, RETRY_TIME, TIMER
from etf_research.policy_events import TZ


ROOT = Path(__file__).resolve().parents[1]
DAY = date(2026,12,9)
TARGET = date(2026,12,8)


def invocation(clock, identity, attempts):
    slot = datetime.combine(DAY,clock,TZ)
    activated = slot+timedelta(microseconds=200)
    logged = slot+timedelta(seconds=3)
    epoch = datetime(1970,1,1,tzinfo=timezone.utc)

    def stamp(value):
        return str((value-epoch)//timedelta(microseconds=1))

    trigger = dict(unit=TIMER,invocationId=identity,managerTimerCheckedAt=logged.isoformat(),
                   managerTimer=dict(lastTriggerUsec=int(stamp(activated)),calendar=sorted(CALENDAR)))
    message = json.dumps(dict(trigger=trigger,attempts=attempts,progress={}))
    return [dict(__REALTIME_TIMESTAMP=stamp(logged),_SYSTEMD_USER_UNIT=SERVICE,_TRANSPORT='stdout',
                 _SYSTEMD_INVOCATION_ID=identity,MESSAGE=message),
            dict(__REALTIME_TIMESTAMP=stamp(logged+timedelta(microseconds=1)),USER_UNIT=SERVICE,
                 JOB_TYPE='start',JOB_RESULT='done')]


class MorningTimerEvidenceTests(unittest.TestCase):
    def test_retry_accepts_a_newly_qualified_target_after_an_incomplete_first_collection(self):
        initial = invocation(POLL_TIMES[0],'1'*32,[{}])
        retry = invocation(RETRY_TIME,'2'*32,[{}])
        observed = datetime.combine(DAY,POLL_TIMES[-1],TZ)
        interim = dict(forwardEligible=False,phase='partial')
        for qualified in (True,False):
            followup = dict(forwardEligible=qualified,phase='complete' if qualified else 'partial')
            receipts = [([interim],interim),([followup],followup)]
            with (patch('audit_observation_morning_timer.verify_attempts',side_effect=receipts) as verify,
                  patch('audit_observation_morning_timer.archive_index',return_value=({},{})),
                  patch('audit_observation_morning_timer.decision_timing',return_value={'status':'eligible_inputs'})):
                proof = audit_morning(ROOT,ROOT,DAY,observed,[*initial,*retry])
            self.assertEqual(proof['targetSession'],str(TARGET))
            self.assertEqual(proof['retry']['status'],'retry_qualified' if qualified else 'retry_incomplete')
            self.assertEqual([call.args[-1] for call in verify.call_args_list],[TARGET,TARGET])

    def test_missing_or_unjustified_skipped_retry_cannot_pass(self):
        initial = invocation(POLL_TIMES[0],'1'*32,[{}])
        retry = invocation(RETRY_TIME,'2'*32,[])
        observed = datetime.combine(DAY,POLL_TIMES[-1],TZ)
        partial = dict(forwardEligible=False)
        with (patch('audit_observation_morning_timer.verify_attempts',return_value=([partial],partial)),
              patch('audit_observation_morning_timer.archive_index',return_value=({},{}))):
            with self.assertRaisesRegex(ValueError,'manager completion'):
                audit_morning(ROOT,ROOT,DAY,observed,initial)
            with self.assertRaisesRegex(ValueError,'skipped without a verified'):
                audit_morning(ROOT,ROOT,DAY,observed,[*initial,*retry])
