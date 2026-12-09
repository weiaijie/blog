from copy import deepcopy
from datetime import date
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

import observation_sample_ledger as ledger
import observation_out_of_sample as evaluation
from observation_sample_ledger import assessment_by_day, audit_assessment_gates
from observation_out_of_sample import VARIANT_NAMES
from test_observation_out_of_sample import FINAL, ORIGIN, observations
from etf_research.policy_events import instant


class SampleLedgerTests(unittest.TestCase):
    def assessment(self):
        covered = dict(entryDay='2027-03-02', reason=None, fold='2027-02-28', eventIds=['official-event'],
                       labelStatus='evidence_complete', labelArchiveSha256='a'*64,
                       forecastStatus='sealed_predictions', forecastArchiveSha256='b'*64,
                       forecastSealedAt='2027-03-02T08:52:00+08:00',
                       labelReadyAt='2027-03-09T20:15:08+08:00')
        replayed = dict(covered, entryDay='2027-03-03', forecastSealedAt='2027-03-03T08:52:00+08:00')
        waiting = dict(covered, entryDay='2027-03-04', reason='label_holding_period_incomplete',
                       labelStatus='holding_period_incomplete', labelArchiveSha256=None)
        result = dict(coverage=[covered, replayed, waiting],
                      score=dict(completedPairs=2, quarters=1, independentEvents=1))
        return dict(asOf='2027-03-09T20:45:00+08:00', comparisons={
            name: dict(deepcopy(result), shortfall=dict(pairs=118, folds=1,
                policyEvents=19 if name in ('policy', 'combined') else 0)) for name in VARIANT_NAMES})

    def test_counts_distinguish_paired_dates_from_deduplicated_events_and_waiting_labels(self):
        indexed, counts = assessment_by_day(self.assessment())
        self.assertEqual(counts['combined'], dict(completedPairs=2, quarters=1, independentEvents=1))
        self.assertEqual(indexed['2027-03-04']['combined']['reason'], 'label_holding_period_incomplete')
        self.assertEqual(set(indexed['2027-03-02']), set(VARIANT_NAMES))

    def test_reject_duplicate_date_mismatched_counts_or_missing_proof(self):
        for change, reason in (
                (lambda group: group['coverage'].append(group['coverage'][0]), 'Duplicate'),
                (lambda group: group['score'].update(completedPairs=3), 'do not reconcile'),
                (lambda group: group['coverage'][0].pop('forecastArchiveSha256'), 'Missing pair evidence'),
                (lambda group: group['shortfall'].update(policyEvents=18), 'combined shortfall'),
                (lambda group: group['coverage'][0].update(forecastSealedAt='2027-03-02T08:55:00.000001+08:00'),
                 'outside the assessment clock'),
                (lambda group: group['coverage'][0].update(labelReadyAt='2027-03-09T20:45:00.000001+08:00'),
                 'outside the assessment clock')):
            with self.subTest(reason=reason):
                report = self.assessment()
                change(report['comparisons']['combined'])
                with self.assertRaisesRegex(ValueError, reason):
                    assessment_by_day(report)

    def test_assessment_gates_withhold_outcomes_until_the_clock_and_evidence_allow_them(self):
        schedule = evaluation.calendar_plan(ROOT, date.fromisoformat(ORIGIN['date']), FINAL)
        cases = (
            (instant('2026-04-09T20:45:00+08:00'), 'observation_in_progress', None, 'observation_in_progress'),
            (FINAL, 'calendar_unverified', None, 'calendar_unverified'),
            (FINAL, 'final_evidence_unverified', 'unverified', 'final_evidence_unverified'),
            (FINAL, 'final_labels_pending', 'mature_unsealed', 'final_labels_pending'),
            (FINAL, 'evaluation_available', None, 'insufficient_samples'),
        )
        for cutoff, status, label_status, score_status in cases:
            with self.subTest(status=status):
                calendar = deepcopy(schedule)
                if status == 'calendar_unverified':
                    next(iter(calendar.values()))['unknownYear'] = 2026
                rows = dict(list(observations(cutoff).items())[:2])
                if label_status:
                    next(iter(rows.values()))['label']['status'] = label_status
                with (patch.object(evaluation, 'first_archive', return_value=ORIGIN),
                      patch.object(evaluation, 'calendar_plan', return_value=calendar),
                      patch.object(evaluation, 'observed_days', return_value=rows)):
                    report = evaluation.evaluate(ROOT, ROOT, cutoff)
                proof = audit_assessment_gates(report, calendar)
                self.assertEqual(proof['status'], status)
                self.assertEqual(proof['comparisons']['combined']['status'], score_status)
                self.assertFalse(proof['comparisons']['combined']['publishesMetrics'])
                score = report['comparisons']['combined']['score']
                score['pairedImprovementInterval'] = None
                with self.assertRaisesRegex(ValueError, 'metric presence'):
                    audit_assessment_gates(report, calendar)
                score.pop('pairedImprovementInterval')
                score['status'] = 'improved'
                with self.assertRaisesRegex(ValueError, 'outcome'):
                    audit_assessment_gates(report, calendar)

    def test_assessment_gates_require_scoring_fields_when_counts_pass(self):
        calendar = evaluation.calendar_plan(ROOT, date.fromisoformat(ORIGIN['date']), FINAL)
        rows = observations(FINAL)
        for index, (day, state) in enumerate(rows.items()):
            state['forecast']['latest']['comparisons']['policy']['eventIds'] = [str(day)] if index < 19 else []
        with (patch.object(evaluation, 'first_archive', return_value=ORIGIN),
              patch.object(evaluation, 'observed_days', return_value=rows)):
            report = evaluation.evaluate(ROOT, ROOT, FINAL)
        proof = audit_assessment_gates(report, calendar)['comparisons']
        self.assertTrue(proof['combined']['publishesMetrics'])
        self.assertEqual(proof['etf']['status'], 'exploratory')
        self.assertEqual(proof['policy']['status'], 'insufficient_samples')
        self.assertEqual(proof['policy']['shortfall'], dict(pairs=0, folds=0, policyEvents=1))
        del report['comparisons']['combined']['score']['baselineMae']
        with self.assertRaisesRegex(ValueError, 'metric presence'):
            audit_assessment_gates(report, calendar)

    def test_sources_use_sealed_archive_refs_and_keep_retry_distinct(self):
        day = '2026-11-27'
        early = '2026-11-28T08:25:05+08:00'
        morning = '2026-11-30T08:25:05+08:00'
        cutoff = instant('2026-11-30T08:52:00+08:00')
        used = dict(archive='a'*64, attempt='runs/nov27/early', attemptManifestSha256='b'*64,
                    archiveVerifiedAt=early)
        later = dict(archive='c'*64, attempt='runs/nov27/morning', attemptManifestSha256='d'*64,
                     archiveVerifiedAt=morning)

        def refs(receipt):
            return [dict(root='archive', path='snapshots/'+receipt['archive']+'.json', sha256=receipt['archive']),
                    dict(root='observations', path=receipt['attempt']+'/manifest.json',
                         sha256=receipt['attemptManifestSha256'])]

        def cell(receipt, *other):
            return dict(asOf=day, verified=True, evidence=[ref for row in (receipt,*other) for ref in refs(row)],
                        receivedAt=receipt['archiveVerifiedAt'],
                        dependencyReadyAt=[row['archiveVerifiedAt'] for row in (receipt,*other)])

        inputs = dict(anchorDay=day, cells=dict(stockShareFlow=cell(used,later), bondShareFlow=cell(later)),
                      transportRecoveries={day:{'510300':dict(usedAttempt=used['attempt'],
                                                              retryAttempt=later['attempt'])}})
        rows = [(used, {}), (later, {})]
        result = ledger.anchor_input_sources(inputs, rows, cutoff)
        self.assertEqual(result['stockShareFlow']['usedArchive'], dict(archiveSha256='a'*64, archivedAt=early))
        self.assertEqual(result['stockShareFlow']['retryArchive'], dict(archiveSha256='c'*64, archivedAt=morning))
        self.assertEqual(result['bondShareFlow']['usedArchive'], result['stockShareFlow']['retryArchive'])
        self.assertIsNone(result['bondShareFlow']['retryArchive'])
        self.assertEqual(result['stockFinancingBuyShare']['status'], 'missing_at_decision')

        # A valid archive for the same day cannot replace a missing or late sealed reference.
        for records, time in ((rows[:1], cutoff), (rows, instant(early))):
            with self.subTest(records=records, time=time):
                unresolved = ledger.anchor_input_sources(inputs, records, time)
                self.assertEqual(unresolved['stockShareFlow']['status'], 'unverified')
                self.assertEqual(unresolved['bondShareFlow']['status'], 'unverified')
                self.assertIsNone(unresolved['bondShareFlow']['usedArchive'])
        self.assertEqual(ledger.anchor_input_sources(None, rows, cutoff), {})


    def test_single_day_reuses_the_original_row_and_only_loads_its_anchor(self):
        anchor, first, second, day = map(date.fromisoformat, ('2026-11-27','2026-11-30','2026-12-01','2026-12-02'))
        observed = instant('2026-12-02T22:20:00+08:00')
        cutoff = instant('2026-12-02T08:52:00+08:00')
        good = dict(archivedAt='2026-12-02T08:25:00+08:00')
        collections = {session:dict(firstQualified=good) for session in (anchor, first, second, day)}
        with patch.multiple(
                ledger, first_archive=lambda *_:dict(date='2026-11-28'),
                expected_days=lambda _, start, end, observed: ((anchor,), None) if end==anchor else ((first,second,day), None),
                read=lambda _: {}, collection_day=lambda session, *_: collections[session],
                latest_evaluation=lambda *_: (None,dict(unverified=0,pending=0)),
                calendar_plan=lambda *_: {date(2027,2,28):dict(calendar=[],windows=[])},
                decision_row=lambda *args, **kwargs: dict(status='eligible_inputs'),
                decision_inputs=lambda _, session, decision, now: (
                    dict(anchorDay=str({first:anchor,second:first,day:second}[session]), evidenceCutoff=cutoff.isoformat()), cutoff, None),
                label_row=lambda *_: dict(status='holding_period_incomplete'),
                forecast_row=lambda *args, **kwargs: dict(status='training_accumulation')):
            with patch.object(ledger, 'archive_index', return_value=({},{})) as archive_index:
                full = ledger.sample_ledger(ROOT, ROOT, observed)
                selected = ledger.sample_ledger(ROOT, ROOT, observed, selected_day=day)
                self.assertEqual(selected['rows'], [full['rows'][-1]])
                self.assertTrue(selected['rows'][0]['anchorQualification']['qualifiedByReferenceTime'])
                self.assertEqual(archive_index.call_args.kwargs['days'], [second,day])
                prelaunch = ledger.sample_ledger(ROOT, ROOT, observed, selected_day=anchor)
                self.assertEqual(prelaunch['rows'][0]['phase'], 'prelaunch')
                self.assertEqual(archive_index.call_args.kwargs['days'], [anchor])

    def test_single_day_distinguishes_calendar_gaps_weekends_and_outside_study(self):
        anchor = date(2026,11,27)
        observed = instant('2027-01-04T22:20:00+08:00')
        with patch.multiple(ledger, first_archive=lambda *_:dict(date='2026-11-28'),
                            expected_days=lambda _, start, end, observed: (
                                ((anchor,), None) if end==anchor else ((date(2026,11,30),), 2027))):
            for day, wanted in ((date(2026,11,26),'outside_study'),
                                (date(2026,12,5),'not_scheduled'),(date(2027,1,4),'calendar_unverified')):
                with self.subTest(day=day):
                    result = ledger.sample_ledger(ROOT,ROOT,observed,selected_day=day)
                    self.assertEqual(result['status'],wanted)
                    self.assertEqual(result['rows'],[])
