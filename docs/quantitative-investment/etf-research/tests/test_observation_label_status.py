from datetime import date
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from etf_research.observation_decision_receipt import DECISIONS
from etf_research.policy_events import instant

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from observation_label_status import label_counts, label_queue, label_row
from observation_labels import CALENDAR, label_window
import seal_observation_labels as sealer

DAY=date(2026,11,30)
DUE='2026-12-04T16:00:00+08:00'


class LabelCoverageTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root=Path(directory.name)/'observations'
        self.store=Path(directory.name)/'archive'
        path=self.root/CALENDAR
        path.parent.mkdir(parents=True)
        shutil.copyfile(ROOT/CALENDAR,path)
        self.decision=dict(status='eligible_inputs',latest=dict(id='a'*32,archiveSha256='b'*64,receiptSha256='c'*64))

    def build(self, stamp, attempt, *, complete, binding=None, trigger=None, ready_at=None):
        source=self.decision['latest']
        window=label_window(self.root,DAY)
        payload=dict(
            mode='scheduled_candidate',entryDay=str(DAY),status='evidence_complete' if complete else 'evidence_missing',
            notBefore=DUE,observedAt=stamp,anchorDay=str(window.anchor),lastSession=str(window.last),
            sessions=[str(day) for day in window.sessions],
            decision=binding or dict(path=f'{DECISIONS}/{DAY}/{source["id"]}',archiveSha256=source['archiveSha256'],
                                     receiptSha256=source['receiptSha256']),
            opening={'510300':'tradable'} if complete else {},
            labels={'stock_bond_50_50':{'base':{'terminalReturn':'0.01','maxDrawdown':'0.02'}}} if complete else None,
            gaps={} if complete else {'510300':'opening_evidence_missing'})
        clock=instant(stamp)
        ready = instant(ready_at) if ready_at else clock
        with (patch.object(sealer,'now',side_effect=[clock,ready,ready]),patch.object(sealer,'BINDINGS',()),
              patch('etf_research.evidence_archive.datetime') as archived):
            archived.now.return_value=clock
            return sealer.archive_label(self.root,self.store,attempt,payload,trigger=trigger)

    def row(self, observed, details=True):
        return label_row(self.root,self.store,DAY,instant(observed),self.decision,details=details)

    def test_holding_due_and_missing_evidence_are_separate(self):
        before='2026-12-04T15:59:59+08:00'
        holding=self.row(before)
        self.assertEqual(holding['status'],'holding_period_incomplete')
        self.assertEqual(label_counts([holding],instant(before)),dict(due=0,ready=0,gaps=0,holding=1,unknownCalendar=0))
        queued=label_queue({str(DAY):holding},instant(before))
        self.assertEqual(queued['nextMaturity']['entryDay'],str(DAY))
        self.assertEqual(queued['nextMaturity']['notBefore'],DUE)
        self.assertEqual(queued['nextMaturity']['sessions'][-1],'2026-12-04')
        self.assertIsNone(queued['oldestPending'])
        due=self.row(DUE)
        self.assertEqual(due['status'],'mature_unsealed')
        at_close=label_queue({str(DAY):due},instant(DUE))
        self.assertIsNone(at_close['nextMaturity'])
        self.assertEqual(at_close['oldestPending']['status'],'mature_unsealed')
        self.build('2026-12-04T20:15:00+08:00','2'*32,complete=False)
        missing=self.row('2026-12-04T20:16:00+08:00')
        self.assertEqual(missing['latest']['gaps'],{'510300':'opening_evidence_missing'})
        self.assertIsNone(missing['readyAt'])

    def test_incomplete_archive_is_only_visible_after_its_computation(self):
        computed = '2026-12-04T20:15:00+08:00'
        ready = '2026-12-04T20:15:01+08:00'
        early = '2026-12-04T20:14:59.999999+08:00'
        before_ready = '2026-12-04T20:15:00.999999+08:00'
        empty = self.root/sealer.LOG/str(DAY)/('1'*32)
        empty.mkdir(parents=True)
        attempt = '2'*32
        saved = self.build(computed,attempt,complete=True,ready_at=ready)
        receipt_file = self.root/saved['path']/'receipt.json'
        temporary_receipt = self.root/'staged-receipt.json'
        receipt_file.rename(temporary_receipt)

        self.assertEqual(self.row(early)['status'],'mature_unsealed')
        self.assertEqual(self.row(early)['attempts'],[])
        pending_before_publication = self.row(before_ready)
        self.assertEqual(pending_before_publication['status'],'pending_archive')
        self.assertEqual([item['id'] for item in pending_before_publication['attempts']],[attempt])
        self.assertIsNone(pending_before_publication['readyAt'])
        temporary_receipt.rename(receipt_file)

        self.assertEqual(self.row(before_ready),pending_before_publication)
        self.assertEqual(self.row(ready)['status'],'evidence_complete')
        self.assertEqual(self.row(ready)['latest']['archiveSha256'],saved['archiveSha256'])
        self.assertEqual(self.row(ready)['readyAt'],ready)

    def test_earliest_sealed_result_is_preserved_and_future_archive_is_excluded(self):
        later='2026-12-07T20:15:00+08:00'
        early='2026-12-04T20:15:00+08:00'
        self.build(later,'1'*32,complete=True)
        valid=self.build(early,'2'*32,complete=True)
        before='2026-12-04T20:14:59+08:00'
        self.assertEqual(self.row(before)['status'],'mature_unsealed')
        now='2026-12-08T09:00:00+08:00'
        full=self.row(now)
        brief=self.row(now,details=False)
        self.assertEqual(full['readyAt'],early)
        self.assertEqual(full['latest']['archiveSha256'],valid['archiveSha256'])
        self.assertEqual(full['latest']['results']['stock_bond_50_50']['base']['terminalReturn'],'0.01')
        self.assertNotIn('results',brief['latest'])
        self.assertNotIn('evidence',brief['latest'])
        binding = full['latest']['evidence']['decision']
        self.assertEqual(binding['receiptSha256'],self.decision['latest']['receiptSha256'])
        self.assertEqual(binding['path'],f"{DECISIONS}/{DAY}/{self.decision['latest']['id']}")
        self.assertEqual(label_counts([brief],instant(now))['ready'],1)
        queue = label_queue({str(DAY):brief}, instant(now))
        self.assertIsNone(queue['nextMaturity'])
        self.assertIsNone(queue['oldestPending'])
        self.assertEqual(queue['latestReady']['entryDay'], str(DAY))
        self.assertEqual(queue['latestReady']['readyAt'], early)
        self.assertIsNone(label_queue({str(DAY):brief},instant(before))['latestReady'])
        self.decision['latest']['receiptSha256']='d'*64
        rejected=self.row(now)
        self.assertEqual(rejected['status'],'unverified')
        self.assertIsNone(rejected['readyAt'])


    def test_manager_activation_is_archived_with_the_label_and_shared_in_the_daily_view(self):
        invocation='6'*32
        activated=instant('2026-12-04T20:15:00.010000+08:00')
        started=instant('2026-12-04T20:15:00.500000+08:00')
        stale=instant('2026-12-03T20:15:00+08:00')
        trigger=dict(unit=sealer.TIMER,invocationId=invocation,timerRealtimeUsec=int(stale.timestamp()*1_000_000))
        manager=dict(timer=sealer.TIMER,service=sealer.SERVICE,invocation_id=invocation,
                     last_trigger_usec=int(activated.timestamp()*1_000_000),start_limit_interval_usec=10_000_000)
        fields=dict(manager_clock=manager,manager_clock_error=None,
                    manager_clock_checked_at='2026-12-04T20:15:00.600000+08:00')
        with patch.object(sealer,'capture_service_clock',return_value=fields):
            captured=sealer.capture_label_clock(trigger,started)
        sealed=self.build('2026-12-04T20:15:01+08:00',invocation,complete=True,trigger=captured)
        proof=sealed['timerEvidence']
        self.assertEqual(proof['status'],'manager_clock_verified')
        self.assertEqual(instant(proof['activatedAt']),activated)
        self.assertEqual(proof['timerRealtimeUsec'],trigger['timerRealtimeUsec'])
        self.assertEqual(self.row('2026-12-04T20:15:03+08:00')['latest']['timerEvidence'],proof)
        with self.assertRaisesRegex(ValueError,'does not match the sealed invocation'):
            sealer.verified_label_clock(captured,'7'*32,instant('2026-12-04T20:16:00+08:00'))

        stale_fields=dict(fields,manager_clock=dict(manager,last_trigger_usec=trigger['timerRealtimeUsec']))
        with patch.object(sealer,'capture_service_clock',return_value=stale_fields):
            unconfirmed=sealer.capture_label_clock(trigger,started)
        result=sealer.verified_label_clock(unconfirmed,invocation,instant('2026-12-04T20:15:01+08:00'))
        self.assertEqual(result['status'],'manager_clock_unavailable')
        self.assertEqual(result['manager_clock_error'],'UnconfirmedActivation')
        self.assertEqual(result['unconfirmed_manager_clock'],stale_fields['manager_clock'])
        self.assertIsNone(result['activatedAt'])

    def test_pending_retries_bind_to_the_selected_decision_and_visible_labels(self):
        original = self.root/DECISIONS/str(DAY)/self.decision['latest']['id']
        original.mkdir(parents=True)
        attempted = self.build('2026-12-04T20:15:00+08:00','3'*32,complete=True,
                               binding=dict(path=f'{DECISIONS}/{DAY}/'+'0'*32,
                                            archiveSha256='0'*64,receiptSha256='1'*64))
        self.build('2026-12-07T20:15:00+08:00','2'*32,complete=True)
        before = instant('2026-12-05T09:00:00+08:00')
        after = instant('2026-12-08T09:00:00+08:00')
        with patch.object(sealer,'decision_row',return_value={**self.decision,'attempts':[]}):
            waiting,issues = sealer.pending_windows(self.root,self.root,self.store,before)
            self.assertEqual(waiting,[(1,DAY,original)])
            self.assertEqual(issues,[dict(entryDay=str(DAY),labelAttempt='3'*32,
                                         reason='Label belongs to a different decision or trading window')])
            self.assertIsNone(self.row(before.isoformat())['readyAt'])
            due,issues = sealer.pending_windows(self.root,self.root,self.store,after)
            self.assertEqual(due,[])
            self.assertEqual(self.row(after.isoformat())['readyAt'],'2026-12-07T20:15:00+08:00')
            self.assertEqual(issues[0]['labelAttempt'],attempted['path'].split('/')[-1])
