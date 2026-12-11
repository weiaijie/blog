"""Keep process observations independent from sealed expansion evidence."""

from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import unittest
from unittest.mock import patch

import etf_expansion_api as api
import etf_expansion_runtime as runtime
from etf_expansion_status import completed_phases, phase_summary, read_attempts
from etf_research.policy_events import instant
from etf_research.publication import create, seal
from interactive_backtest import InputError
from verify_etf_expansion_close import verify_registration


DAY = date(2026, 12, 11)
TRIGGER = instant('2026-12-12T00:15:02Z')
OBSERVED = instant('2026-12-12T00:16:00Z')
INVOCATION = '1' * 32
EPOCH = int(TRIGGER.timestamp())


class ExpansionRuntimeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / 'data/snapshots/etf-expansion-2026-12-11-register-fixture'
        self.timer = dict(LoadState='loaded', Unit=runtime.SERVICE, ActiveState='active', UnitFileState='enabled',
                          LastTriggerUSec='@'+str(EPOCH), NextElapseUSecRealtime='@'+str(EPOCH+86400))
        self.service = dict(LoadState='loaded', ActiveState='activating', SubState='start',
                            InvocationID=INVOCATION, ExecMainPID='42', ExecMainStartTimestamp='@'+str(EPOCH),
                            Result='success')

    def observe(self):
        units = {runtime.TIMER:self.timer, runtime.SERVICE:self.service}
        with patch.object(runtime, 'read_units', return_value=units):
            return runtime.runtime_status(self.root, clock=lambda: OBSERVED)

    def started(self, trigger=TRIGGER, *, proof=True):
        evidence = dict(manager_clock=dict(timer=runtime.TIMER, service=runtime.SERVICE, invocation_id=INVOCATION,
                                           last_trigger_usec=int(trigger.timestamp()*1_000_000),
                                           start_limit_interval_usec=300_000_000),
                        manager_clock_error=None, manager_clock_checked_at=TRIGGER.isoformat())
        create(self.folder / 'started.json',
               dict(day=str(DAY), phase='register', startedAt=TRIGGER.isoformat(), timerEvidence=evidence if proof else None))

    def result(self):
        create(self.folder / 'result.json',
               dict(day=str(DAY), phase='register', state='evidence_collected', readyAt='2026-12-12T00:15:45Z',
                    researchAdmission=False, tryCount=0, failedAttempts=[], checks={}))

    def failure(self):
        create(self.folder / 'failure.json',
               dict(failedAt='2026-12-12T00:15:46Z', researchAdmission=False, reason='test fixture'))

    def test_live_manager_matches_process_and_never_counts_an_unsealed_attempt(self):
        self.assertEqual(self.observe()['latestTrigger']['state'], 'awaiting_started_record')
        self.started()
        self.result()
        outcome = self.observe()['latestTrigger']
        self.assertEqual((outcome['state'], outcome['pendingTerminal']), ('running','result'))
        rows = read_attempts(self.root, OBSERVED)[DAY]
        self.assertEqual(completed_phases(rows, OBSERVED), set())
        earlier = instant('2026-12-12T00:15:30Z')
        self.assertNotIn('pendingTerminal', read_attempts(self.root, earlier)[DAY][0])

        self.service.update(ActiveState='inactive', SubState='dead', ExecMainExitTimestamp='@'+str(EPOCH+50))
        self.assertEqual(self.observe()['latestTrigger']['state'], 'exited_unsealed')
        self.service['InvocationID'] = '2' * 32
        self.assertEqual(self.observe()['latestTrigger']['state'], 'uncorrelated')
        seal(self.folder)
        self.assertEqual(self.observe()['latestTrigger']['state'], 'captured')
        self.assertEqual(completed_phases(read_attempts(self.root, OBSERVED)[DAY], OBSERVED), {'register'})

    def test_unsealed_failure_is_diagnostic_and_current_systemd_exit_is_reported(self):
        self.started()
        self.failure()
        self.service.update(ActiveState='failed', SubState='failed', ExecMainExitTimestamp='@'+str(EPOCH+51),
                            Result='exit-code')
        outcome = self.observe()['latestTrigger']
        self.assertEqual((outcome['state'], outcome['pendingTerminal']), ('exited_failed', 'failure'))
        self.assertEqual(phase_summary(DAY,'register',read_attempts(self.root,OBSERVED)[DAY],OBSERVED)['state'],
                         'awaiting_receipt')

    def test_contradictory_or_unreadable_manifest_cannot_count(self):
        self.started()
        self.result()
        self.failure()
        seal(self.folder)
        with self.assertRaisesRegex(ValueError, 'exactly one terminal record'):
            verify_registration(self.root,self.folder,require_scheduled=True)
        observed = read_attempts(self.root,OBSERVED)[DAY]
        self.assertEqual(observed[0]['state'], 'invalid_receipt')
        self.assertNotIn('manifestSha256', observed[0])
        self.assertEqual(completed_phases(observed, OBSERVED), set())
        (self.folder/'manifest.json').write_text('{', encoding='utf-8')
        self.assertEqual(self.observe()['latestTrigger']['attemptState'], 'invalid_receipt')

    def test_wrong_minute_and_unavailable_manager_are_not_treated_as_live_receipts(self):
        self.timer['LastTriggerUSec'] = '@'+str(EPOCH-3)
        self.started(instant('2026-12-12T00:14:59Z'))
        self.assertEqual(self.observe()['latestTrigger']['state'], 'outside_slot')
        item = read_attempts(self.root,OBSERVED)[DAY][0]
        self.assertEqual(item['triggerVerification'],'timer_unverified')
        self.assertFalse(item['scheduled'])
        with patch.object(runtime, 'read_units', side_effect=subprocess.TimeoutExpired('systemctl',8)):
            self.assertEqual(runtime.runtime_status(self.root,clock=lambda:OBSERVED)['state'],'unavailable')

    def test_endpoint_is_live_only(self):
        with self.assertRaises(InputError):
            api.answer('runtime','asOf=2026-12-11',self.root,OBSERVED)
        with patch.object(runtime,'runtime_status',return_value={'state':'observed'}) as current:
            self.assertEqual(api.answer('runtime','',self.root,OBSERVED),{'state':'observed'})
            current.assert_called_once_with(self.root)
