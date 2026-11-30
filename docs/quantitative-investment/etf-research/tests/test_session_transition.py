"""Exercise promotion evidence independently of a future live trading day."""
import tempfile
import unittest
import sys
from pathlib import Path
from unittest.mock import patch
from hashlib import sha256
from datetime import datetime, timedelta
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import check_session_transition as audit
from run_scheduled import timer_context
from etf_research.forward_timer import DAILY_SERVICE, DAILY_TIMER, read_manager_clock
from etf_research.publication import create, encoded, sha, seal


@unittest.skipUnless(sys.platform=='linux','Sealing uses the Ubuntu filesystem contract')
class TransitionEvidenceTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.bundle=self.root/'reports/daily/example'
        self.op=self.root/'reports/operations/example'
        self.time='2026-11-06T08:10:00+00:00'
        self.before={'checkpoint':'prior.json','checkpoint_sha256':'old'}
        pointer={'checkpoint_sha256':'new','bundle':'reports/daily/example'}
        create(self.bundle/'ready.json',dict(pointer=pointer,previous_pointer_sha256=sha256(encoded(self.before)).hexdigest()))
        create(self.bundle/'started.json',dict(created_at_shanghai=self.time,previous_checkpoint='prior.json'))
        seal(self.bundle)
        self.after=dict(pointer,bundle_manifest_sha256=sha(self.bundle/'manifest.json'))
        for n in ('example-prices','example-official'):
            create(self.root/'data/snapshots'/n/'requests.json',[dict(requested_at_utc=self.time)])
        self.report=dict(target='2026-11-06',sessions_appended=['2026-11-06'],offline=False,
                         checkpoint='new',prices='example-prices',official='example-official',status='replayed_extension')
        self.result=dict(started_at_utc=self.time,finished_at_utc=self.time,mode='scheduled',phase='success',exit_code=0,
                         operation='reports/operations/example',account_through='2026-11-06',account_changed=True,
                         account_before=self.before,account_after=self.after,checkpoint_sha256='new',
                         result=dict(status='published',as_of='2026-11-06',bundle='reports/daily/example'),
                         systemd_trigger=timer_context({'TRIGGER_UNIT':'etf-research-daily.timer','INVOCATION_ID':'1'*32}))

    def inspect(self):
        create(self.op/'started.json',dict(started_at_utc=self.time,operation=self.result['operation'],mode=self.result['mode']))
        create(self.op/'result.json',self.result)
        seal(self.op)
        with patch.object(audit,'ROOT',self.root),patch.object(audit,'check_bundle',return_value=self.report):
            return audit.check_operation(self.op)

    def test_observed_timer_and_bound_publication(self):
        self.assertEqual(self.inspect()['status'],'timer_published_new_sessions')

    def attach_clock(self, minutes_before):
        started = datetime.fromisoformat(self.time)
        triggered = started - timedelta(minutes=minutes_before)
        offset = int(triggered.timestamp()) * 1_000_000
        trigger = self.result['systemd_trigger']
        trigger.update(trigger_unix_usec=offset - 172_800_000_000,
                       manager_clock=dict(timer=DAILY_TIMER, service=DAILY_SERVICE,
                                          invocation_id=trigger['invocation_id'],
                                          last_trigger_usec=offset,
                                          start_limit_interval_usec=1_200_000_000),
                       manager_clock_checked_at=self.time, manager_clock_error=None)

    def test_new_receipt_uses_manager_clock_with_stale_environment(self):
        self.attach_clock(minutes_before=4)
        self.assertEqual(self.inspect()['status'],'timer_published_new_sessions')

    def test_old_manager_activation_cannot_prove_new_receipt(self):
        self.attach_clock(minutes_before=21)
        self.assertEqual(self.inspect()['status'],'replayed_extension')

    def test_different_manager_invocation_cannot_prove_new_receipt(self):
        self.attach_clock(minutes_before=1)
        self.result['systemd_trigger']['manager_clock']['invocation_id'] = '2' * 32
        self.assertEqual(self.inspect()['status'],'replayed_extension')

    def test_manager_error_cannot_fall_back_to_environment(self):
        started = datetime.fromisoformat(self.time)
        self.result['systemd_trigger'].update(
            trigger_unix_usec=int(started.timestamp())*1_000_000,
            manager_clock=None, manager_clock_error='TimeoutExpired',
            manager_clock_checked_at=self.time)
        self.assertEqual(self.inspect()['status'],'replayed_extension')

    def test_manual_supervisor_lacks_timer_evidence(self):
        self.result['systemd_trigger']=timer_context({})
        self.assertNotEqual(self.inspect()['status'],'timer_published_new_sessions')

    def test_different_published_pointer_rejected(self):
        self.result['account_after']={**self.after,'checkpoint_sha256':'another'}
        with self.assertRaisesRegex(ValueError,'pointers differ'):
            self.inspect()

    def test_replay_cannot_prove_unattended_collection(self):
        self.report['offline']=True
        self.assertNotEqual(self.inspect()['status'],'timer_published_new_sessions')

    def test_wrong_capture_time_rejected(self):
        path=self.root/'data/snapshots/example-prices/requests.json'
        path.write_bytes(encoded([dict(requested_at_utc='2026-11-06T08:09:59+00:00')]))
        with self.assertRaisesRegex(ValueError,'Capture timestamps outside'):
            self.inspect()

    def test_noop_requires_matching_snapshots_of_pointer(self):
        self.result.update(account_changed=False, result=dict(status='up_to_date',as_of='2026-11-06',
                           network_requests=0,account_changes=0))
        with self.assertRaisesRegex(ValueError,'No-op changed'):
            self.inspect()

class ManagerClockTests(unittest.TestCase):
    def test_reads_manager_identity_and_bound_clock(self):
        invocation = 'a1' * 16

        def query(args):
            command = args[-1]
            if args[0] == 'call':
                return ['o', '/org/freedesktop/systemd1/unit/' + command]
            return {
                'Unit':['s', DAILY_SERVICE],
                'LastTriggerUSec':['t','1796029800019433'],
                'StartLimitIntervalUSec':['t','1200000000'],
                'InvocationID':['ay','16']+['161']*16,
            }[command]

        result = read_manager_clock(DAILY_TIMER, DAILY_SERVICE, invocation, run_query=query)
        self.assertEqual(result['last_trigger_usec'],1796029800019433)
        self.assertEqual(result['start_limit_interval_usec'],1_200_000_000)
        self.assertEqual(result['invocation_id'],invocation)
        with self.assertRaisesRegex(ValueError,'Invocation differs'):
            read_manager_clock(DAILY_TIMER, DAILY_SERVICE, 'b2' * 16, run_query=query)
