from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from etf_research.policy_events import TZ, instant
from etf_research.publication import read

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from observation_archive import open_attempt
from observation_policy_inputs import assess, expected_slots, scheduled_slot
from observation_policy_input_audit import interval_events
from observation_policy_event_accounting import audit_policy_events
from review_policy_observations import build_review, event_ledger, policy_ids, seal_review, summarize_reviews, verify_review
from observation_inputs import assemble
from pack_observation_evidence import restore_ledger

REPORT = ROOT/'reports/2026-11-27-policy-review'
REVIEW = ROOT/'reports/research-policy-reviews/2026-11-27-capture-092054'
STORE = ROOT/'reports/2026-11-27-observation-inputs/archive-proofs'
EVENT = 'state-council-2026-11-27-stabilization'


class ObservationPolicyReviewTests(unittest.TestCase):
    def test_real_candidates_group_into_one_new_event_at_seal_time(self):
        review = verify_review(ROOT, STORE, REVIEW)
        self.assertEqual(Counter(row['decision']['disposition'] for row in review['entries']),
                         dict(event=2, historical_reference=7, outside_scope=1))
        ledger = event_ledger([review])
        self.assertEqual(len(ledger['events'][0]['sources']), 2)
        sealed = instant(review['sealedAt'])
        self.assertEqual(policy_ids(ledger, sealed-timedelta(microseconds=1)), set())
        self.assertEqual(policy_ids(ledger, sealed), {EVENT})

    def test_policy_event_counts_need_a_first_eligible_review_and_one_fold(self):
        review = verify_review(ROOT, STORE, REVIEW)
        sealed = instant(review['sealedAt'])
        cutoff = sealed+timedelta(days=365)
        first = dict(entryDay='2027-04-01',fold='2027-03-01',eventIds=[EVENT],reason=None,
                     forecastSealedAt='2027-04-01T08:53:00+08:00',forecastArchiveSha256='a'*64)
        second = dict(first,entryDay='2027-04-02')
        comparison = dict(coverage=[first,second],score={'independentEvents':1},shortfall={'policyEvents':19})
        report = dict(asOf=cutoff.isoformat(),studyOrigin={'archiveVerifiedAt':sealed.isoformat()},
                      comparisons={'policy':comparison})
        sources = [(REVIEW/'receipt.json',review)]
        with patch('observation_policy_event_accounting.reviews_as_of',return_value=sources):
            result = audit_policy_events(ROOT,STORE,report)
            self.assertEqual(result['reviewedDuringStudy'],[EVENT])
            event = result['events'][EVENT]
            self.assertEqual(instant(event['firstAvailableAt']),sealed)
            self.assertEqual(len(event['firstSources']),2)
            self.assertEqual(event['reviewReceipts'][0]['manifestSha256'],review['manifestSha256'])
            self.assertEqual(len(result['comparisons']['policy']['eventDays'][EVENT]),2)
            second['fold'] = '2027-06-01'
            with self.assertRaisesRegex(ValueError,'was reused across folds'):
                audit_policy_events(ROOT,STORE,report)
            second['fold'] = first['fold']
            second['forecastSealedAt'] = (sealed-timedelta(microseconds=1)).isoformat()
            with self.assertRaisesRegex(ValueError,'Unverified paired policy event'):
                audit_policy_events(ROOT,STORE,report)
            comparison.update(coverage=[],score={'independentEvents':0},shortfall={'policyEvents':20})
            report['studyOrigin']['archiveVerifiedAt'] = (sealed+timedelta(microseconds=1)).isoformat()
            self.assertEqual(audit_policy_events(ROOT,STORE,report)['reviewedBeforeOrigin'],[EVENT])

    def test_interval_event_attribution_keeps_missing_distinct_from_zero(self):
        review = verify_review(ROOT, STORE, REVIEW)
        ledger = event_ledger([review])
        sealed = instant(review['sealedAt'])
        first = dict(startAt=(sealed-timedelta(minutes=1)).isoformat(),endAt=sealed.isoformat(),complete=False)
        next_interval = dict(startAt=sealed.isoformat(),endAt=(sealed+timedelta(minutes=1)).isoformat(),complete=True)
        scope = dict(intervals=[first,next_interval],observedReviewedEventIds=[EVENT],count=None)
        result = interval_events(scope,ledger,instant(next_interval['endAt']))
        self.assertEqual(result['alreadyAvailableEventIds'],[])
        self.assertEqual(result['intervals'][0]['newlyAvailableEventIds'],[EVENT])
        self.assertIsNone(result['intervals'][0]['coveredEventCount'])
        self.assertEqual(result['intervals'][1]['coveredEventCount'],0)

        rolled = dict(intervals=[next_interval],observedReviewedEventIds=[],count=0)
        self.assertEqual(interval_events(rolled,ledger,instant(next_interval['endAt']))['alreadyAvailableEventIds'],[EVENT])

        before_sealing = sealed-timedelta(microseconds=1)
        waiting = dict(intervals=[first],observedReviewedEventIds=[],count=None)
        self.assertEqual(interval_events(waiting,ledger,before_sealing)['intervals'][0]['newlyAvailableEventIds'],[])
        with self.assertRaisesRegex(ValueError,'do not reconcile'):
            interval_events(dict(rolled,count=1),ledger,instant(next_interval['endAt']))

    def test_linked_later_disclosure_keeps_parent_event_count_and_first_ready_clock(self):
        review = verify_review(ROOT, STORE, REVIEW)
        follow_clock = instant(review['sealedAt'])+timedelta(minutes=10)
        key = 'a'*64
        child = dict(decision=dict(disposition='related_followup',revisionKey=key,parentEventId=EVENT),
                     source=dict(url='https://www.csrc.gov.cn/public-note',sha256='b'*64,
                                 published_at=follow_clock.isoformat()),evidencePath='archived-source.body')
        update = dict(archiveVerifiedAt=follow_clock.isoformat(),sealedAt=follow_clock.isoformat(),entries=[child])
        ledger = event_ledger([review,update])
        self.assertEqual(policy_ids(ledger,follow_clock),{EVENT})
        self.assertEqual(ledger['events'],event_ledger([review])['events'])
        self.assertEqual(ledger['followups'][0]['parentEventId'],EVENT)
        self.assertEqual(ledger['followups'][0]['reviewedAt'],follow_clock.isoformat())
        with self.assertRaisesRegex(ValueError,'parent is missing'):
            event_ledger([update])
        revised = dict(child,decision=dict(child['decision'],parentEventId='another-parent'))
        with self.assertRaisesRegex(ValueError,'conflicting classifications'):
            event_ledger([review,update,dict(update,entries=[revised])])

    def test_incomplete_or_unbound_decisions_fail(self):
        request = read(REPORT/'decisions.json')
        partial = dict(request, decisions=request['decisions'][1:])
        with self.assertRaisesRegex(ValueError, 'exactly once'):
            build_review(ROOT, STORE, partial)
        request['decisions'][0]['locator'] = 'a string that cannot appear in this archived article'
        with self.assertRaisesRegex(ValueError, 'candidate body'):
            build_review(ROOT, STORE, request)

    def test_incomplete_capture_review_seals_only_verified_official_articles(self):
        requested=read(REPORT/'decisions.json')
        pack=ROOT/'reports/2026-11-27-portable-observation/pack'
        store=pack/'archive'
        with TemporaryDirectory() as work:
            root=Path(work)/'ledger'
            restore_ledger(pack,root)
            config=read(root/'config/research_observation.json')
            captured=open_attempt(root,store,root/requested['attempt'],config)
            incomplete=deepcopy(captured)
            policy=incomplete['policyEtf']['policy']
            policy.update(status='coverage_incomplete',issues={'csrc_home':'simulated failure'})
            partial_path='reports/research-observation/runs/2026-11-27/isolated-partial-capture'
            incomplete['id']=partial_path
            request=dict(requested,attempt=partial_path)

            def open_source(project,archive,folder,settings):
                if folder==project/partial_path:
                    return incomplete
                return open_attempt(project,archive,folder,settings)

            folder=Path(work)/'review'
            with patch('review_policy_observations.open_attempt',side_effect=open_source):
                result=seal_review(root,store,request,folder)
                self.assertEqual(result['scope'],'verified_candidates_from_incomplete_capture')
                self.assertEqual(verify_review(root,store,folder),result)
                self.assertEqual(len(result['entries']),len(captured['policyEtf']['policy']['candidates']))
                policy['candidates']=[]
                with self.assertRaisesRegex(ValueError,'No verified policy candidates'):
                    build_review(root,store,dict(request,decisions=[]))

    def test_production_probe_preserves_unavailable_policy_feature(self):
        saved = read(REPORT/'coverage-probe.json')
        actual = assemble(ROOT, ROOT, STORE, instant(saved['deadline']).date(),
                          instant(saved['observedAt']), computed=instant(saved['computedAt']))
        self.assertEqual(saved, actual)
        self.assertIsNone(actual['cells']['policyActiveCount'])
        scope = actual['gaps']['policyActiveCount']['reviewedScope']
        self.assertEqual(scope['observedReviewedEventIds'], [EVENT])
        self.assertEqual(scope['coveredIntervals'], 0)
        self.assertEqual(sum(len(row['missingPolls']) for row in scope['intervals']), 8)
        self.assertEqual(sum(len(row['upcomingPolls']) for row in scope['intervals']), 6)

    def test_complete_and_timely_empty_scope_yields_zero_only_with_reviews(self):
        cutoffs = [datetime(2026, 11, day, 8, 55, tzinfo=TZ) for day in (23,24,25,26,27,30)]
        slots = expected_slots(cutoffs[0], cutoffs[-1])
        polls, reviews = [], []
        for index, slot in enumerate(slots):
            attempt = str(index)
            started = (slot+timedelta(seconds=1)).isoformat()
            ready = (slot+timedelta(seconds=3)).isoformat()
            trigger = dict(unit='etf-research-observation.timer',
                           timerRealtimeUsec=int(slot.timestamp()*1_000_000))
            polls.append(dict(trigger=trigger, startedAt=started, readyAt=ready, id=attempt,
                              policyEtf=dict(policy=dict(status='archived', candidates=[])), refs=[]))
            reviews.append(dict(attempt=attempt, sealedAt=(slot+timedelta(seconds=5)).isoformat(),
                                entries=[], archiveVerifiedAt=ready))
            self.assertEqual(scheduled_slot(polls[-1]), slot)

        end = cutoffs[-1]
        self.assertEqual(assess(cutoffs, polls, reviews, end)['coveredIntervals'], 5)
        self.assertEqual(assess(cutoffs, polls, reviews, end)['count'], 0)
        self.assertIsNone(assess(cutoffs, polls[1:], reviews, end)['count'])
        incomplete=deepcopy(polls[0])
        incomplete['policyEtf']['policy']['status']='coverage_incomplete'
        scope=assess(cutoffs,[incomplete,*polls[1:]],reviews,end)
        self.assertIsNone(scope['count'])
        self.assertIn(slots[0].isoformat(),scope['intervals'][0]['missingPolls'])
        self.assertIsNone(assess(cutoffs, polls, reviews[1:], end)['count'])
        late_review = dict(reviews[0], sealedAt=(cutoffs[1]+timedelta(seconds=1)).isoformat())
        self.assertIsNone(assess(cutoffs, polls, [late_review, *reviews[1:]], end)['count'])
        nonscheduled = dict(polls[0], startedAt=(slots[0]+timedelta(minutes=1)).isoformat())
        self.assertIsNone(assess(cutoffs, [nonscheduled, *polls[1:]], reviews, end)['count'])


    def test_same_source_cannot_create_a_second_event_or_change_its_classification(self):
        original=verify_review(ROOT,STORE,REVIEW)
        later=instant(original['sealedAt'])+timedelta(minutes=12)
        first=next(item for item in original['entries'] if item['decision']['disposition']=='event')
        c,d=first['source'],first['decision']

        def update(source,decision):
            return dict(archiveVerifiedAt=later.isoformat(),sealedAt=later.isoformat(),
                        entries=[dict(first,source=source,decision=decision)])

        revised=dict(c,sha256='1'*64,receivedAt=later.isoformat())
        same_identity=update(revised,dict(d,revisionKey='2'*64))
        observed=summarize_reviews([original,same_identity],later)
        earlier=summarize_reviews([original,same_identity],later-timedelta(microseconds=1))
        self.assertEqual(observed['independentEventIds'],[EVENT])
        self.assertEqual(len(observed['independentEvents'][0]['sources']),2)
        self.assertEqual(observed['independentEvents'][0]['revision'],2)
        self.assertEqual(earlier['independentEvents'][0]['revision'],1)
        self.assertNotIn(revised['sha256'],{row['sha256'] for row in earlier['independentEvents'][0]['sources']})

        sources = [(REVIEW/'receipt.json',original),
                   (REVIEW.parent/'later/receipt.json',dict(same_identity,manifestSha256='4'*64))]
        report = dict(asOf=later.isoformat(),studyOrigin={'archiveVerifiedAt':later.isoformat()},comparisons={})
        with patch('observation_policy_event_accounting.reviews_as_of',return_value=sources):
            accounting = audit_policy_events(ROOT,STORE,report)
        self.assertEqual(accounting['reviewedBeforeOrigin'],[EVENT])
        event = accounting['events'][EVENT]
        self.assertEqual(event['latestRevision'],2)
        self.assertEqual(event['firstRevision'],1)
        self.assertEqual(instant(event['firstAvailableAt']),instant(original['sealedAt']))

        new_id=dict(d,revisionKey='3'*64,eventId='duplicate-event')
        with self.assertRaisesRegex(ValueError,'multiple policy events'):
            event_ledger([original,update(revised,new_id)])
        duplicate=dict(c,url='https://www.csrc.gov.cn/csrc/c100028/another-print/content.shtml')
        with self.assertRaisesRegex(ValueError,'multiple policy events'):
            event_ledger([original,update(duplicate,new_id)])
        with self.assertRaisesRegex(ValueError,'conflicting classifications'):
            event_ledger([original,update(c,dict(d,role='original'))])
        with self.assertRaisesRegex(ValueError,'theme or stage changed'):
            event_ledger([original,update(revised,dict(d,revisionKey='2'*64,stage='details'))])
