from datetime import date
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from etf_research.evidence_archive import restore
from etf_research.exchange_calendar import BASE_PATH
from etf_research.observation_experiment import label_floor, nonoverlap
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_observation_repository import reproduce_policy_exclusions
import observation_out_of_sample as evaluation
import seal_observation_evaluation as publisher

ORIGIN=dict(date='2025-10-09',archiveVerifiedAt='2025-10-09T19:40:03+08:00')
FINAL=instant('2026-10-10T20:45:00+08:00')


def economic_case(stock):
    return dict(terminalReturn='0.01' if stock else '0',maxDrawdown='0',
        marks=['100000']+['101000' if stock else '100000']*5,commission='5.01',slippage='3.12',
        endingCash='70.47' if stock else '480.00',availableCash='70.47' if stock else '480.00',
        dividendReceivable='0',orders={'510300' if stock else '511010':dict(
            requested=200,filled=200 if stock else 100,reason='filled' if stock else 'cash_limited')})


def observations(as_of):
    result={}
    for fold,phase in evaluation.calendar_plan(ROOT,date.fromisoformat(ORIGIN['date'])).items():
        for w in phase['windows']:
            if w.cutoff>as_of:
                continue
            rows={kind:dict(status='predicted',baseline=[0,0.10],expanded=[0.01,0.001],
                            eventIds=[str(w.entry)] if kind in ('policy','combined') else [])
                  for kind in evaluation.VARIANT_NAMES}
            phase_label='evidence_complete' if label_floor(w)<=as_of else 'holding_period_incomplete'
            label=dict(status=phase_label,readyAt=label_floor(w).isoformat(),
                  latest=dict(archiveSha256='3'*64,results={
                      name:{scenario:economic_case(name=='stock_bond_50_50')
                            for scenario in evaluation.SCENARIOS} for name in evaluation.ALLOCATION}))
            result[w.entry]=dict(window=w,fold=fold,decision=dict(latest=dict(archivedAt=w.cutoff.isoformat())),
                economic=w.entry in phase['economic'],
                forecast=dict(status='sealed_predictions',readyAt=w.cutoff.isoformat(),
                              sealedVariants=list(rows),latest=dict(comparisons=rows,archiveSha256='2'*64,
                                                                 modelArchiveSha256='1'*64)),label=label)
    return result


class ObservationEvaluationTests(unittest.TestCase):
    def test_nonoverlap_is_chosen_before_missing_predictions(self):
        data=observations(FINAL)
        selected=sorted(key for key,val in data.items() if val['economic'])
        first=selected[0]
        data[first]['forecast']=dict(status='missing',latest=None,sealedVariants=[])
        pairs,_,_=evaluation.comparison_rows(data,'combined')
        report=evaluation.economic_report(set(selected),pairs,data,publish=True)
        self.assertEqual(report['gaps'][str(first)],'paired_forecast_missing')
        self.assertEqual(report['matchedWindows'],len(selected)-1)
        self.assertEqual([row['entryDay'] for row in report['windows']],[str(day) for day in selected[1:]])
        example=report['windows'][0]
        self.assertEqual(example['choices']['baseline'],'bond_100')
        self.assertEqual(example['choices']['expanded'],'stock_bond_50_50')
        self.assertEqual(example['outcomes']['bond_only']['high']['unfilledOrders'],1)
        self.assertEqual(report['averages']['fixed_50_50']['low']['endingCash'],'70.47')
        phase=evaluation.calendar_plan(ROOT,date.fromisoformat(ORIGIN['date']))
        for row in phase.values():
            self.assertEqual(row['economic'],{w.entry for w in nonoverlap(row['windows'])})

    def test_midterm_seals_exact_boundary_inputs_and_reuses_archived_review(self):
        origin = dict(date='2026-05-28',archiveVerifiedAt='2026-05-28T08:25:09+08:00')
        boundary = instant('2026-11-28T00:00:00+08:00')
        day = date(2026,11,27)
        current = dict(studyOrigin=origin,midtermOn='2026-11-28',asOf='2026-11-28T20:45:00+08:00')
        early = dict(current,asOf='2026-11-27T23:59:59.999999+08:00')
        self.assertIsNone(evaluation.midterm_review(ROOT,ROOT,early))
        frozen = dict(studyOrigin=origin,comparisons={'combined':dict(
            score=dict(completedPairs=37,quarters=1,independentEvents=2),
            coverage=[dict(reason='model_not_ready'),dict(reason='label_evidence_missing'),dict(reason=None)])})
        data = {str(day):[(dict(archiveVerifiedAt='2026-11-27T22:23:00+08:00',
                               phase='partial',forwardEligible=False),{})]}
        with (
            patch.object(evaluation,'evaluate',return_value=frozen) as evaluate,
            patch.object(evaluation,'expected_days',return_value=((day,),None)) as expected,
            patch.object(evaluation,'archive_index',return_value=(data,{})) as indexed,
            patch.object(evaluation,'review_progress',side_effect=[
                dict(independentEventIds=['prior']),dict(independentEventIds=['prior','during'])]) as reviews,
        ):
            midpoint=evaluation.midterm_review(ROOT,ROOT,current)
        evaluate.assert_called_once_with(ROOT,ROOT,boundary)
        expected.assert_called_once_with(ROOT,date(2026,5,28),day,observed=boundary)
        self.assertEqual(indexed.call_args.args[3],boundary)
        self.assertEqual(reviews.call_args.args[2],boundary)
        self.assertEqual(midpoint['cutoffAt'],boundary.isoformat())
        self.assertEqual(midpoint['acquisition'],dict(expected=1,qualified=0,statuses={'partial':1},missingCalendarYear=None))
        self.assertEqual(midpoint['policy']['independentEventIds'],['during'])
        self.assertEqual(midpoint['comparisons']['combined']['exclusions'],{'model_not_ready':1,'label_evidence_missing':1})
        self.assertNotIn('improvement',midpoint['comparisons']['combined'])

        with (
            patch('observation_evaluation_status.latest_evaluation',return_value=(({},dict(midtermReview=midpoint)),{})),
            patch.object(evaluation,'evaluate') as recalculate,
        ):
            later = dict(current,asOf='2026-11-29T20:45:00+08:00')
            self.assertEqual(evaluation.midterm_review(ROOT,ROOT,later,reuse_archive=True),midpoint)
            recalculate.assert_not_called()

    def test_midterm_has_coverage_only_and_final_respects_gates(self):
        review=instant('2026-04-09T20:45:00+08:00')
        with patch.object(evaluation,'first_archive',return_value=ORIGIN), patch.object(
                evaluation,'observed_days',return_value=observations(review)):
            midway=evaluation.evaluate(ROOT,ROOT,review)
        score=midway['comparisons']['combined']['score']
        self.assertEqual(score['status'],'observation_in_progress')
        self.assertGreater(score['completedPairs'],0)
        self.assertNotIn('baselineMae',score)
        self.assertNotIn('averages',midway['comparisons']['combined']['economics'])

        data=observations(FINAL)
        with patch.object(evaluation,'first_archive',return_value=ORIGIN), patch.object(
                evaluation,'observed_days',return_value=data):
            final=evaluation.evaluate(ROOT,ROOT,FINAL)
        outcome=final['comparisons']['combined']
        self.assertEqual(outcome['score']['status'],'improved')
        self.assertGreaterEqual(outcome['score']['completedPairs'],120)
        self.assertEqual(outcome['shortfall'],dict(pairs=0,folds=0,policyEvents=0))
        self.assertTrue(all(low>0 for low,_ in outcome['score']['pairedImprovementInterval']))
        self.assertEqual(final['comparisons']['etf']['score']['status'],'exploratory')

        limited={day:state for index,(day,state) in enumerate(data.items()) if index<25}
        with patch.object(evaluation,'first_archive',return_value=ORIGIN), patch.object(
                evaluation,'observed_days',return_value=limited):
            insufficient=evaluation.evaluate(ROOT,ROOT,FINAL)['comparisons']['combined']
        self.assertEqual(insufficient['score']['status'],'insufficient_samples')
        self.assertEqual(insufficient['shortfall']['pairs'],95)
        self.assertNotIn('baselineMae',insufficient['score'])

    def test_event_threshold_and_cash_verification_are_separate(self):
        data=observations(FINAL)
        for state in data.values():
            state['forecast']['latest']['comparisons']['combined']['eventIds']=[]
        for day,state in list(data.items())[:19]:
            state['forecast']['latest']['comparisons']['combined']['eventIds']=[str(day)]
        first=next(key for key,state in data.items() if state['economic'])
        cash=data[first]['label']['latest']['results']['bond_100']['high']
        cash['availableCash']='481'
        with (patch.object(evaluation,'first_archive',return_value=ORIGIN),
              patch.object(evaluation,'observed_days',return_value=data)):
            report=evaluation.evaluate(ROOT,ROOT,FINAL)
        group=report['comparisons']['combined']
        self.assertEqual(group['score']['status'],'insufficient_samples')
        self.assertEqual(group['shortfall'],dict(pairs=0,folds=0,policyEvents=1))
        self.assertEqual(group['economics']['gaps'][str(first)],'economic_outcome_unverified')
        self.assertEqual(group['economics']['status'],'economic_evidence_unverified')
        self.assertNotIn('averages',group['economics'])
        self.assertEqual(report['comparisons']['etf']['score']['status'],'exploratory')

    def test_pending_label_and_policy_repeat_do_not_disappear(self):
        data=observations(FINAL)
        first=min(data)
        other=next(key for key,val in data.items() if val['fold']!=data[first]['fold'])
        data[other]['forecast']['latest']['comparisons']['combined']['eventIds']=[str(first)]
        data[first]['label']=dict(status='mature_unsealed',latest=None,readyAt=None)
        with patch.object(evaluation,'first_archive',return_value=ORIGIN), patch.object(
                evaluation,'observed_days',return_value=data):
            report=evaluation.evaluate(ROOT,ROOT,FINAL)
        combined=report['comparisons']['combined']
        self.assertEqual(combined['score']['status'],'final_labels_pending')
        self.assertEqual(report['status'],'final_labels_pending')
        row = next(row for row in combined['coverage'] if row['entryDay']==str(other))
        self.assertEqual(row['reason'],'policy_event_previously_seen')
        proof = row['policyExclusion']
        self.assertEqual(proof['source'],'earlier_validation_fold')
        self.assertEqual(proof['eventIds'],[str(first)])
        self.assertEqual(proof['firstSeen'][str(first)],dict(
            entryDay=str(first),fold=str(data[first]['fold']),
            forecastArchiveSha256=data[first]['forecast']['latest']['archiveSha256']))

    def test_policy_exclusion_resolves_the_earlier_forecast_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            protocol=sha(ROOT/'PROTOCOL_OBSERVATION_V1.md')
            day,other='2026-02-02','2026-05-04'
            first_fold,second_fold='2026-01-09','2026-04-09'
            event='policy-event-id'
            related = {}
            for entry,fold,digest in ((day,first_fold,'a'*64),(other,second_fold,'b'*64)):
                folder=root/'reports/research-forecasts'/entry/digest[:32]
                receipt=dict(archiveSha256=digest,forecastSealedAt=entry+'T08:54:00+08:00')
                create(folder/'receipt.json',receipt)
                create(folder/'records/forecast.json',dict(studyOrigin=ORIGIN,fold=dict(start=fold),
                    codeSha256={'PROTOCOL_OBSERVATION_V1.md':protocol},
                    comparisons=dict(combined=dict(status='predicted',eventIds=[event]))))
                related[entry] = folder
            proof = dict(source='earlier_validation_fold',eventIds=[event],forecastArchiveSha256='b'*64,
                         forecastSealedAt=other+'T08:54:00+08:00',firstSeen={
                             event:dict(entryDay=day,fold=first_fold,forecastArchiveSha256='a'*64)})
            row=dict(entryDay=other,fold=second_fold,reason='policy_event_previously_seen',policyExclusion=proof)
            report=dict(asOf=FINAL.isoformat(),comparisons=dict(combined=dict(coverage=[row])))
            with patch('seal_observation_forecasts.reproduce_forecast',side_effect=lambda _root,_store,leaf:
                       read(leaf/'receipt.json')):
                self.assertEqual(reproduce_policy_exclusions(ROOT,root,root,report)['verified'],1)
                past = related[day]/'records/forecast.json'
                packet = read(past)
                packet['comparisons']['combined']['eventIds'] = ['different-event']
                past.unlink()
                create(past,packet)
                with self.assertRaisesRegex(ValueError,'Prior fold policy exclusion does not reproduce'):
                    reproduce_policy_exclusions(ROOT,root,root,report)

    def test_corrupted_evidence_holds_results_even_when_verified_pairs_exceed_threshold(self):
        data=observations(FINAL)
        days=sorted(data)[:6]
        damaged_forecast,damaged_label,damaged_decision,damaged_metric,waiting_label,broken_source=days
        data[damaged_forecast]['forecast']=dict(status='incomplete',latest=None,sealedVariants=[],
                                                attempts=[dict(status='unverified'),dict(status='incomplete')])
        data[damaged_label]['label']=dict(status='evidence_missing',latest=dict(archiveSha256='4'*64),
                                          readyAt=None,attempts=[dict(status='evidence_missing'),dict(status='unverified')])
        data[damaged_decision]['forecast']=dict(status='missing',latest=None,sealedVariants=[])
        data[damaged_decision]['decision']=dict(status='unverified',latest=None)
        data[damaged_metric]['label']['latest']['results']['stock_bond_50_50']['base']['terminalReturn']='0.02'
        data[waiting_label]['label']=dict(status='evidence_missing',latest=dict(archiveSha256='5'*64),
                                          readyAt=None,attempts=[dict(status='evidence_missing'),dict(status='pending_archive')])
        data[broken_source]['forecast']=dict(status='no_prediction',sealedVariants=[],
                                             latest=dict(reason='evidence_unavailable'))
        with (patch.object(evaluation,'first_archive',return_value=ORIGIN),
              patch.object(evaluation,'observed_days',return_value=data)):
            report=evaluation.evaluate(ROOT,ROOT,FINAL)
        group=report['comparisons']['combined']
        self.assertEqual(report['status'],'final_evidence_unverified')
        self.assertEqual(group['score']['status'],'final_evidence_unverified')
        self.assertGreaterEqual(group['score']['completedPairs'],120)
        self.assertNotIn('pairedImprovementInterval',group['score'])
        self.assertNotIn('averages',group['economics'])
        reasons={row['entryDay']:row['reason'] for row in group['coverage']}
        self.assertEqual([reasons[str(day)] for day in days],
                         ['forecast_unverified','label_unverified','decision_unverified',
                          'label_outcome_unverified','label_pending_archive','forecast_unverified'])

    def test_verified_missing_label_has_evidence_and_counts_toward_shortfall(self):
        data=dict(list(observations(FINAL).items())[:25])
        day=min(data)
        data[day]['label']=dict(status='evidence_missing',latest=dict(archiveSha256='6'*64),readyAt=None)
        with (patch.object(evaluation,'first_archive',return_value=ORIGIN),
              patch.object(evaluation,'observed_days',return_value=data)):
            group=evaluation.evaluate(ROOT,ROOT,FINAL)['comparisons']['combined']
        self.assertEqual(group['score']['status'],'insufficient_samples')
        self.assertEqual(group['score']['completedPairs'],24)
        self.assertEqual(group['shortfall']['pairs'],96)
        gap=next(row for row in group['coverage'] if row['entryDay']==str(day))
        self.assertEqual(gap['reason'],'label_evidence_missing')
        self.assertEqual(gap['labelArchiveSha256'],'6'*64)

    def test_live_no_origin_and_immutable_report_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            root,store=base/'observations',base/'archive'
            root.mkdir()
            calendar=root/BASE_PATH
            calendar.parent.mkdir(parents=True)
            calendar.write_bytes((ROOT/BASE_PATH).read_bytes())
            with patch.object(evaluation,'first_archive',return_value=None):
                report=evaluation.evaluate(root,store,FINAL)
            self.assertEqual(report['status'],'observation_origin_pending')
            self.assertEqual(report['comparisons'],{})
            with (patch.object(publisher,'now',return_value=FINAL),patch.object(publisher,'CODE',()),
                  patch('etf_research.evidence_archive.datetime') as clock):
                clock.now.return_value=FINAL
                receipt=publisher.archive_evaluation(root,store,report,'a'*32)
            restored=base/'restored'
            restore(store,receipt['archiveSha256'],restored)
            shutil.copyfile(root/receipt['path']/'receipt.json',restored/receipt['path']/'receipt.json')
            self.assertEqual(publisher.verify_evaluation(restored,store,restored/receipt['path'],observed=FINAL),
                             (receipt,report))
            target=restored/receipt['path']/'records/evaluation.json'
            self.assertEqual(read(target)['report'],report)
            target.write_bytes(b'{}')
            with self.assertRaisesRegex(ValueError,'Bundle hash mismatch'):
                publisher.verify_evaluation(restored,store,restored/receipt['path'],observed=FINAL)
