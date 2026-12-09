from datetime import date, datetime, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from etf_research.observation_slots import CALENDAR, TIMER
from observation_continuity import audit, decision_timing, reconcile_study_coverage, session_row, source_timing
from observation_source_timing import BASELINE_PATH, baseline_view
from observation_status import view_attempt
from pack_observation_evidence import restore_ledger

FULL=('policy','510300','511010','market','margin')
DAY=date(2026,11,27)
NEXT=date(2026,11,30)
PACK=ROOT/'reports/2026-11-27-portable-observation/pack/archive'


def when(value):
    return datetime.fromisoformat(value+'+08:00')


def receipt(ready, fields, *, manual=False, slot=False):
    ready=when(ready)
    start=ready-timedelta(seconds=2)
    phase='complete' if fields==FULL else 'partial'
    trigger=None
    if not manual:
        trigger=dict(unit=TIMER,invocationId='a'*32)
    if slot:
        trigger.update(managerTimer=dict(calendar=sorted(CALENDAR),
                           lastTriggerUsec=int(start.timestamp()*1_000_000)),
                       managerTimerError=None,managerTimerCheckedAt=start.isoformat())
    entry=dict(attempt='test/attempt',phase=phase,trigger=trigger,archive='a'*64,
               archiveVerifiedAt=ready.isoformat(),resultSha256='b'*64,
               forwardEligible=not manual and phase=='complete')
    record=dict(startedAt=start.isoformat(),finishedAt=ready.isoformat(),trigger=trigger,errors={},
                coverage=dict(policy=dict(status='archived' if 'policy' in fields else 'coverage_incomplete',
                                          candidateCount=0,signalEligibleCount=0),
                              etf={code:dict(status='verified_estimate' if code in fields else 'unknown',
                                             featureReadyAt=ready.isoformat()) for code in ('510300','511010')},
                              market=dict(turnoverCny='100' if 'market' in fields else None,
                                          featureReadyAt=ready.isoformat(),
                                          margin=dict(balanceIdentity=dict(status='matched')) if 'margin' in fields else None)))
    return entry,record


class ObservationContinuityTests(unittest.TestCase):
    def test_full_archive_timing_distinguishes_actual_decision_from_deadline(self):
        actual = when('2026-11-30T08:52:01')
        observed = when('2026-11-30T09:00:00')
        latest = dict(startedAt=actual.isoformat(),archivedAt='2026-11-30T08:52:05+08:00',
                      archiveSha256='a'*64,receiptSha256='b'*64,availableVariants={'baseline':True},featureGaps={})
        legacy = receipt('2026-11-27T19:40:04',FULL)
        cases = ((actual,'available_at_decision'), (actual+timedelta(microseconds=1),'after_decision_by_deadline'),
                 (when('2026-11-30T08:55:00'),'after_decision_by_deadline'),
                 (when('2026-11-30T08:55:00.000001'),'after_deadline'), (None,'no_qualified_archive'))
        with patch('observation_decision_status.decision_row',return_value=dict(status='eligible_inputs',latest=latest)):
            for ready,status in cases:
                with self.subTest(status=status,ready=ready):
                    entries = [legacy]
                    if ready is not None:
                        proof,record = receipt('2026-11-30T08:25:06',FULL,slot=True)
                        proof['archiveVerifiedAt'] = ready.isoformat()
                        entries.append((proof,record))
                    result = decision_timing(ROOT,PACK,DAY,NEXT,entries,observed)['qualifiedArchiveAtDecision']
                    self.assertEqual(result['status'],status)
                    self.assertEqual(result['scheduledDeadlineAt'],'2026-11-30T08:55:00+08:00')
                    if ready is not None:
                        self.assertEqual(result['earliestArchive']['archivedAt'],ready.isoformat())
                    else:
                        self.assertIsNone(result['earliestArchive'])

    def test_sealed_decision_cutoff_controls_live_source_timing(self):
        records = [receipt('2026-11-30T08:25:05',FULL,slot=True)]
        latest = dict(startedAt='2026-11-30T00:24:00+00:00',archivedAt='2026-11-30T00:26:00+00:00',
                      archiveSha256='a'*64,receiptSha256='b'*64,availableVariants={'baseline':True},
                      featureGaps={})
        with patch('observation_decision_status.decision_row',return_value=dict(status='eligible_inputs',latest=latest)):
            view = decision_timing(ROOT,PACK,DAY,NEXT,records,when('2026-11-30T08:55:00'))
        self.assertEqual(view['decision']['cutoffAt'],'2026-11-30T08:24:00+08:00')
        self.assertEqual(view['sources']['margin']['timing'],'after_decision')

    def test_published_timing_baseline_is_pinned_and_cutoff_aware(self):
        before = when('2026-12-04T08:54:59.999999')
        boundary = when('2026-12-04T08:55:00')
        self.assertIsNone(baseline_view(ROOT,before))
        baseline = baseline_view(ROOT,boundary)
        self.assertEqual(baseline['pairedDecisions'],5)
        self.assertEqual(baseline['variants']['etf'],dict(evening=0,actual=5))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root/BASELINE_PATH
            path.parent.mkdir(parents=True)
            path.write_bytes((ROOT/BASELINE_PATH).read_bytes()+b' ')
            with self.assertRaisesRegex(ValueError,'differs from the published proof'):
                baseline_view(root,boundary)

    def test_source_timing_uses_verified_clock_and_actual_decision_cutoff(self):
        unconfirmed = receipt('2026-11-27T19:40:04',FULL)
        evening_poll = receipt('2026-11-27T19:40:11',('policy','market'),slot=True)
        saturday = receipt('2026-11-28T08:25:05',('510300',),slot=True)
        monday = receipt('2026-11-30T08:25:05',('511010',),slot=True)
        attempts = [view_attempt(*pair) for pair in (unconfirmed,evening_poll,saturday,monday)]
        evening = when('2026-11-27T22:20:00')
        comparison = source_timing(attempts,evening,when('2026-11-30T08:24:00'),when('2026-11-30T08:55:00'))
        self.assertEqual(comparison['policy']['timing'],'same_evening')
        self.assertEqual(comparison['510300']['timing'],'later_before_decision')
        self.assertEqual(comparison['511010']['timing'],'after_decision')
        self.assertEqual(comparison['margin']['timing'],'unverified')
        self.assertEqual(comparison['510300']['firstVerifiedAt'],'2026-11-28T08:25:05+08:00')

    def test_source_timing_preserves_missing_decision_and_future_archive(self):
        morning = view_attempt(*receipt('2026-11-28T08:25:05',FULL,slot=True))
        evening = when('2026-11-27T22:20:00')
        before_poll = source_timing([morning],evening,None,when('2026-11-28T08:24:00'))
        self.assertEqual(before_poll['margin']['timing'],'unverified')
        after_poll = source_timing([morning],evening,None,when('2026-11-28T08:26:00'))
        self.assertEqual(after_poll['margin']['timing'],'decision_not_verified')

    def test_real_launch_separates_archive_from_timer_clock(self):
        with tempfile.TemporaryDirectory() as temporary:
            ledger=Path(temporary)/'ledger'
            restore_ledger(PACK.parent,ledger)
            view=audit(ledger,PACK,when('2026-11-27T21:30:00'))
        self.assertEqual((view['trackedSessions'],view['completedWindows'],view['qualifiedOnTime']),(1,0,0))
        self.assertEqual((view['daysWithScheduledArchive'],view['daysWithVerifiedTimer']),(1,0))
        row=view['days'][0]
        self.assertEqual(row['scheduledAttempts'],9)
        self.assertEqual(row['cutoffAt'],'2026-11-30T08:55:00+08:00')
        self.assertEqual(row['qualification'],'awaiting_cutoff')
        self.assertEqual(row['slots'][0]['state'],'unconfirmed_clock')
        self.assertEqual(row['slots'][0]['unconfirmed'][0]['id'],'20261127T114000Z-18f4f01f')
        self.assertEqual(row['slots'][1]['state'],'upcoming')

    def test_study_scope_ignores_preorigin_archive_on_the_origin_session(self):
        origin = dict(date=str(DAY),archiveVerifiedAt='2026-11-27T19:40:10+08:00')
        before = receipt('2026-11-27T19:40:09',FULL)
        after = receipt('2026-11-27T19:40:11',('policy','market'))
        with patch('observation_continuity.archive_index',return_value=({str(DAY):[before,after]},{})):
            full = audit(ROOT,PACK,when('2026-11-27T22:20:00'),study_origin=origin)
            startup = audit(ROOT,PACK,when('2026-11-27T22:20:00'))
        self.assertEqual(full['acquisition'],dict(expected=1,qualified=0,statuses={'partial':1},
                                                  missingCalendarYear=None))
        self.assertIsNone(full['days'][0]['firstQualifiedArchive'])
        self.assertEqual(full['days'][0]['scheduledAttempts'],1)
        self.assertEqual(startup['days'][0]['scheduledAttempts'],2)

    def test_study_end_is_exclusive_even_if_assessment_is_later(self):
        origin = dict(date=str(DAY),archiveVerifiedAt='2026-11-27T19:40:10+08:00')
        after = receipt('2026-11-27T19:40:11',FULL)
        observed = when('2026-12-02T22:20:00')
        with patch('observation_continuity.archive_index',
                   return_value=({str(DAY):[after]},{})) as indexed:
            full = audit(ROOT,PACK,observed,study_origin=origin,study_end_before=NEXT)
        self.assertEqual(indexed.call_args.kwargs['days'],(DAY,))
        self.assertEqual(full['studyEndBefore'],str(NEXT))
        self.assertEqual(full['days'][0]['cutoffAt'],'2026-11-30T08:55:00+08:00')
        collection=dict(status='qualified',firstQualified=full['days'][0]['firstQualifiedArchive'])
        ledger=dict(studyOrigin=origin,asOf=observed.isoformat(),finalOn=str(NEXT),calendarUnknownYear=None,
                    rows=[dict(day=str(DAY),collection=collection)])
        reconcile_study_coverage(full,ledger)
        collection['firstQualified']=None
        with self.assertRaisesRegex(ValueError,'Annual collection audit differs on 2026-11-27'):
            reconcile_study_coverage(full,ledger)
        ledger['rows'].append(dict(day=str(NEXT)))
        with self.assertRaisesRegex(ValueError,'different study dates'):
            reconcile_study_coverage(full,ledger)

    def test_weekend_timer_confirmed_and_first_full_data_late(self):
        initial=receipt('2026-11-27T19:40:11',('policy','market'))
        weekend=receipt('2026-11-28T08:25:05',('policy','510300','market'),slot=True)
        manual=receipt('2026-11-29T08:25:05',FULL,manual=True)
        late=receipt('2026-11-30T09:00:05',FULL)
        row=session_row(DAY,NEXT,[initial,weekend,manual,late],[],when('2026-11-30T09:01:00'))
        self.assertEqual(row['qualification'],'qualified_late')
        self.assertEqual(row['sources']['margin']['status'],'late')
        self.assertEqual(row['sources']['510300']['status'],'on_time')
        self.assertEqual(row['verifiedSlots'],1)
        self.assertEqual(row['manualAttempts'],1)
        self.assertEqual(len(row['slots']),6)
        self.assertEqual(row['slots'][1]['state'],'verified')

    def test_optional_retry_is_only_listed_when_an_archive_proves_it(self):
        early=receipt('2026-11-28T08:25:05',('policy','510300','market'),slot=True)
        retry=receipt('2026-11-28T08:34:05',FULL,slot=True)
        observed=when('2026-11-28T08:50:00')
        without=session_row(DAY,NEXT,[early],[],observed)
        self.assertFalse(any('08:34' in row['at'] for row in without['slots']))
        accepted=session_row(DAY,NEXT,[early,retry],[],observed)
        proof=next(row for row in accepted['slots'] if '08:34' in row['at'])
        self.assertEqual(proof['state'],'verified')
        self.assertEqual(accepted['qualification'],'on_time')

    def test_waiting_and_no_scheduled_archive_are_separate(self):
        pending=session_row(DAY,NEXT,[],[dict(id='pending',status='pending_archive')],when('2026-11-27T19:45:00'))
        self.assertEqual(pending['qualification'],'awaiting_cutoff')
        self.assertEqual(pending['slots'][0]['state'],'awaiting_archive')
        missing=session_row(DAY,NEXT,[],[],when('2026-11-30T08:55:00'))
        self.assertEqual(missing['qualification'],'no_scheduled_archive')
        self.assertTrue(missing['cutoffPassed'])

    def test_audit_stops_at_first_twenty_real_exchange_sessions(self):
        with patch('observation_continuity.archive_index',return_value=({},{})):
            report=audit(ROOT,PACK,when('2026-12-31T20:00:00'))
        self.assertEqual((report['trackedSessions'],report['completedWindows']),(20,20))
        self.assertFalse(report['collecting'])
        self.assertEqual(report['missedCutoffRuns'][0]['sessions'],20)
        self.assertIsNone(report['calendarUnknownYear'])
