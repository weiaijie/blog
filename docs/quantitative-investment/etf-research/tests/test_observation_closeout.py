from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

import build_observation_closeout as closeout
from audit_observation_repository import (
    EXPERIMENT, PROTOCOL, audit_archived_training_models, audit_training_denominator, reproduce_evaluation,
    reproduce_training_labels, training_feature_evidence,
)
from observation_economic_audit import audit_economic_coverage, audit_economic_windows, selected_windows
from observation_fold_errors import audit_block_intervals, audit_fold_errors, replay_interval
from observation_out_of_sample import calendar_plan, evaluate
from observation_sample_ledger import audit_assessment_gates
from test_observation_out_of_sample import FINAL, observations
from etf_research.policy_events import instant
from etf_research.publication import create, encoded, read, sha

ORIGIN = dict(date='2025-10-09',archiveVerifiedAt='2025-10-09T19:40:03+08:00')
STAMP = '2026-10-10T20:45:00+08:00'
PUBLIC = dict(publishedThrough='2026-10-10T22:20:00+08:00',publishedManifestSha256='1'*64)
RECEIPT = dict(path='reports/research-evaluation/2026-10-10/'+'a'*32,archiveSha256='2'*64)


class StudyCloseoutTests(unittest.TestCase):
    def test_audits_a_sealed_fold_even_without_a_forecast_citation(self):
        from train_observation_models import CALENDAR, archive_model, build_cohort

        origin = dict(date='2026-08-01',archiveVerifiedAt='2026-08-01T19:40:40+08:00')
        start,end = date(2026,11,1),date(2027,2,1)
        sealed = instant('2026-11-01T07:45:03+08:00')
        report = dict(studyOrigin=origin,asOf='2026-11-01T20:45:00+08:00')
        with TemporaryDirectory() as directory:
            root,store = Path(directory)/'root',Path(directory)/'archive'
            sources = PROTOCOL,EXPERIMENT,CALENDAR
            for name in sources:
                target = root/name
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes((ROOT/name).read_bytes())
            cohort = build_cohort(root,store,origin,start,end,sealed)
            self.assertEqual(cohort['rows'],[])
            with (patch('train_observation_models.CODE',sources),patch('train_observation_models.now',return_value=sealed),
                  patch('etf_research.evidence_archive.datetime') as clock):
                clock.now.return_value=sealed
                receipt,_ = archive_model(root,store,'b'*32,cohort)
            pending = dict(report,asOf=(sealed-timedelta(microseconds=1)).isoformat())
            result = audit_archived_training_models(ROOT,root,store,pending,models=[],
                                                    training_labels={},decision_features={})
            self.assertEqual(result['folds'][0]['status'],'no_verified_model')
            result = audit_archived_training_models(ROOT,root,store,report,models=[],
                                                    training_labels={},decision_features={})
            self.assertEqual(result['verifiedModels'],1)
            self.assertEqual(result['folds'][1]['status'],'awaiting_cutoff')
            proof, = result['folds'][0]['models']
            self.assertEqual(proof['archiveSha256'],receipt['archiveSha256'])
            self.assertEqual(set(proof['fitStatus'].values()),{'insufficient_training'})

    def test_training_calendar_rejects_missing_days_and_wrong_last_session(self):
        from train_observation_models import build_cohort

        origin = dict(date='2026-08-01',archiveVerifiedAt='2026-08-01T19:40:40+08:00')
        start,end = date(2026,11,1),date(2027,2,1)
        with patch('train_observation_models.admitted_row',return_value=(None,{'reason':'decision_missing'})):
            cohort = build_cohort(ROOT,ROOT,origin,start,end,instant('2026-11-01T07:45:00+08:00'))
        counts = audit_training_denominator(ROOT,cohort)
        self.assertEqual(len(counts['crossingDays']),4)
        self.assertEqual(sum(counts['exclusionsByReason'].values()),counts['expectedTradingDays'])
        missing = deepcopy(cohort)
        del missing['exclusions']['2026-10-26']
        with self.assertRaisesRegex(ValueError,'registered training calendar'):
            audit_training_denominator(ROOT,missing)
        missing['rows'] = [dict(entryDay='2026-10-26',lastSession='2026-10-29')]
        with self.assertRaisesRegex(ValueError,'registered training calendar'):
            audit_training_denominator(ROOT,missing)
        missing['rows'][0]['lastSession'] = '2026-10-30'
        self.assertEqual(audit_training_denominator(ROOT,missing)['includedDays'],['2026-10-26'])

    def sample(self):
        group = dict(score=dict(status='insufficient_samples',completedPairs=24,quarters=1,independentEvents=0),
                     shortfall=dict(pairs=96,folds=1,policyEvents=20),
                     economics=dict(selectedWindows=38,matchedWindows=9,gaps={}),coverage=[])
        return dict(status='evaluation_available',studyOrigin=ORIGIN,finalOn='2026-10-09',asOf=STAMP,
                    comparisons={key:deepcopy(group) for key in closeout.VARIANT_NAMES})

    def test_readback_waiting_does_not_fall_back_to_current_catalog(self):
        now = instant(STAMP)
        with TemporaryDirectory() as directory:
            output = Path(directory)/'closeout'
            with (patch('observation_public_readback.public_evidence',return_value=dict(status='awaiting_readback')),
                  patch.object(closeout,'audit') as audit):
                status = closeout.run(ROOT,output,public_readback_as_of=now)
            self.assertEqual(status['status'],'public_evidence_awaiting_readback')
            self.assertEqual(status['publicReadbackAsOf'],STAMP)
            self.assertFalse(output.exists())
            audit.assert_not_called()
            with self.assertRaisesRegex(ValueError,'Choose a public read-back time'):
                closeout.run(ROOT,output,publication_manifest='1'*64,public_readback_as_of=now)

    def test_public_closeout_does_not_restore_a_host_only_account(self):
        sample = self.sample()
        now = instant('2026-10-10T23:00:00+08:00')
        with (
            patch.object(closeout,'first_archive',return_value=ORIGIN),
            patch.object(closeout,'latest_evaluation',return_value=((RECEIPT,sample),dict(unverified=0,pending=0))),
            patch.object(closeout,'reproduce_evaluation',return_value={}),
            patch.object(closeout,'forward_readback_status',return_value=dict(status='awaiting_readback',invalidReceipts=[])) as status,
            patch.object(closeout,'publication_report') as local_report,
        ):
            result = closeout.from_evidence(ROOT,ROOT,ROOT,PUBLIC,public_readback_as_of=now)
            self.assertEqual(result['status'],'ready')
            self.assertIsNone(result['forward'])
            self.assertEqual(result['forwardPublicReadback']['status'],'awaiting_readback')
            self.assertEqual(status.call_args.args,(ROOT,now))
            self.assertEqual(status.call_args.kwargs['host_ready_through'],instant(STAMP))
            local_report.assert_not_called()

    def test_public_closeout_binds_the_account_and_each_completed_anniversary(self):
        evaluation_at = instant(STAMP)
        readback_at = instant('2026-10-10T23:00:00+08:00')
        at = '2026-10-09T17:10:00+08:00'
        proof = dict(status='verified',hostReadyAt=at,checkpointSha256='a'*64,operation='current')
        original = dict(operation='anniversary',checkpointSha256='b'*64)
        local = dict(checkpointSha256='a'*64,publication=dict(operation='current'),
                     milestones=[dict(state='complete',publication=original,accounts={'account':{}})])
        with (patch.object(closeout,'publication_report',return_value=deepcopy(local)) as report,
              patch.object(closeout,'forward_publication_at',return_value=dict(status='awaiting_readback')) as anniversary):
            pending = closeout.read_forward_publication(ROOT,proof,evaluation_at,readback_at)
            report.assert_called_once_with(ROOT,evaluation_at,publication_at=instant(at))
            anniversary.assert_called_once_with(ROOT,evaluation_at,readback_at,operation='anniversary')
            self.assertEqual(pending['milestones'][0]['state'],'awaiting_public_readback')
            self.assertIsNone(pending['milestones'][0]['accounts'])
            report.return_value = dict(local,publication=dict(operation='another'))
            with self.assertRaisesRegex(ValueError,'differs from its GitHub'):
                closeout.read_forward_publication(ROOT,proof,evaluation_at,readback_at)


    def test_no_origin_or_unverified_evaluation_cannot_be_exported_as_result(self):
        with patch.object(closeout,'first_archive',return_value=None):
            self.assertEqual(closeout.from_evidence(ROOT,ROOT,ROOT,PUBLIC)['status'],'observation_origin_pending')
        with (
            patch.object(closeout,'first_archive',return_value=ORIGIN),
            patch.object(closeout,'latest_evaluation',return_value=((RECEIPT,self.sample()),dict(unverified=1,pending=0))),
        ):
            self.assertEqual(closeout.from_evidence(ROOT,ROOT,ROOT,PUBLIC)['status'],'evaluation_evidence_unverified')

    def test_held_labels_and_economic_evidence_have_separate_states(self):
        sample = self.sample()
        receipt_view = ((RECEIPT,sample),dict(unverified=0,pending=0))
        with patch.object(closeout,'first_archive',return_value=ORIGIN),patch.object(closeout,'latest_evaluation',return_value=receipt_view):
            sample['status']='final_labels_pending'
            self.assertEqual(closeout.from_evidence(ROOT,ROOT,ROOT,PUBLIC)['status'],'final_labels_pending')
            sample['status']='evaluation_available'
            sample['comparisons']['combined']['economics']['status']='economic_evidence_unverified'
            self.assertEqual(closeout.from_evidence(ROOT,ROOT,ROOT,PUBLIC)['status'],'economic_evidence_unverified')

    def test_cutoff_replay_and_protocol_pin_are_required_before_reporting_sample_shortfall(self):
        sample=self.sample()
        sample['thresholds'] = dict(pairs=120,folds=2,policyEvents=20)
        for variant, group in sample['comparisons'].items():
            group['score'].update(completedPairs=0,quarters=0)
            group['shortfall'].update(pairs=120,folds=2,policyEvents=20 if variant in ('policy','combined') else 0)
            group['economics'] = dict(selectedWindows=0,matchedWindows=0,gaps={})
        with TemporaryDirectory() as directory:
            root=Path(directory)
            packet=root/RECEIPT['path']/'records/evaluation.json'
            create(packet,dict(codeSha256={name:sha(ROOT/name) for name in (PROTOCOL,EXPERIMENT)}))
            with (
                patch.object(closeout,'first_archive',return_value=ORIGIN),
                patch.object(closeout,'latest_evaluation',return_value=((RECEIPT,sample),dict(unverified=0,pending=0))) as locate,
                patch('observation_out_of_sample.evaluate',return_value=sample) as replay,
                patch('observation_out_of_sample.calendar_plan',return_value={}),
                patch.object(closeout,'publication_report',return_value=None),
            ):
                result=closeout.from_evidence(ROOT,root,root,PUBLIC,archive=RECEIPT['archiveSha256'])
                report=closeout.render(result)
                self.assertIn('样本不足',report)
                self.assertIn('| 量价＋全部 | 0 | 120 | 0 | 2 | 0 | 20 | 样本不足 |',report)
                self.assertIn('| 量价＋两融 | 0 | 120 | 0 | 2 | — | — | 样本不足 |',report)
                gate = result['assessmentGateAudit']['comparisons']['combined']
                self.assertEqual(gate['status'],'insufficient_samples')
                self.assertFalse(gate['publishesMetrics'])
                self.assertIn('账户发布证据待核验',report)
                self.assertEqual(locate.call_args.kwargs['archive'],RECEIPT['archiveSha256'])
                self.assertEqual(replay.call_args.args[2].isoformat(),STAMP)
                replay.return_value=dict(sample,finalOn='2026-10-10')
                with self.assertRaisesRegex(ValueError,'does not reproduce'):
                    closeout.from_evidence(ROOT,root,root,PUBLIC)
                replay.return_value=sample
                sample['comparisons']['combined']['score']['status'] = 'improved'
                with self.assertRaisesRegex(ValueError,'outcome does not follow'):
                    closeout.from_evidence(ROOT,root,root,PUBLIC)
                sample['comparisons']['combined']['score']['status'] = 'insufficient_samples'
                packet.write_bytes(encoded(dict(codeSha256={PROTOCOL:sha(ROOT/PROTOCOL),EXPERIMENT:'0'*64})))
                with self.assertRaisesRegex(ValueError,'Frozen experiment implementation differs'):
                    closeout.from_evidence(ROOT,root,root,PUBLIC)
                packet.write_text('{"codeSha256":{"PROTOCOL_OBSERVATION_V1.md":"different"}}',encoding='utf-8')
                with self.assertRaisesRegex(ValueError,'protocol differs'):
                    closeout.from_evidence(ROOT,root,root,PUBLIC)

    def test_economic_report_keeps_three_fee_scenarios_and_marks_unknown_cash(self):
        evaluation = self.sample()
        def scenario(commission, cash, known):
            return dict(terminalReturn='0.01', maxDrawdown='0.02', commission=commission, slippage='2.00',
                        availableCash=cash, availableCashKnownWindows=known, windowsWithUnfilledOrders=1)
        evaluation['comparisons']['combined']['economics']['averages'] = {
            'fixed_50_50': dict(low=scenario('5', '300', 3), base=scenario('10', '100', 2),
                              high=scenario('20', None, 0))}
        result = dict(evaluation=evaluation, evaluationReceipt=RECEIPT, publishedManifestSha256='1'*64,
                      forward=None, labelAudit=dict(reproduced=0, complete=0, missing=0),
                      forecastAudit=dict(reproducedForecasts=0, reproducedModels=0))
        report = closeout.render(result)
        self.assertIn('| 固定 50/50 | 低费 | 1.00% | 2.00% | 5.00 元 | 2.00 元 | 300.00 元（3 期） | 1 |',report)
        self.assertIn('| 固定 50/50 | 基准费 | 1.00% | 2.00% | 10.00 元 | 2.00 元 | 100.00 元（2 期） | 1 |',report)
        self.assertIn('| 固定 50/50 | 高费 | 1.00% | 2.00% | 20.00 元 | 2.00 元 | 待核验 | 1 |',report)

    def test_economic_windows_reconcile_even_without_a_supported_statistical_comparison(self):
        fixture = observations(FINAL)
        labels,forecasts = [],[]
        for index,(day,state) in enumerate(fixture.items()):
            pair = state['forecast']['latest']['comparisons']['combined']
            pair['expanded'][0] = -0.01 if index%3==0 else 0.01
            if index%4:
                state['label'] = dict(status='evidence_missing',latest=None,readyAt=None)
            else:
                latest = state['label']['latest']
                latest['results']['bond_100']['high'].pop('availableCash')
                latest['results']['stock_bond_50_50']['high'].update(
                    terminalReturn='-0.01',maxDrawdown='0.01',marks=['100000']+['99000']*5,
                    commission='11.01',slippage='6.12')
                labels.append(dict(entryDay=str(day),archiveSha256=latest['archiveSha256'],
                                   economicOutcomes=latest['results']))
            latest = state['forecast']['latest']
            forecasts.append(dict(entryDay=str(day),archiveSha256=latest['archiveSha256'],
                                  predictions=latest['comparisons']))
        with (patch('observation_out_of_sample.first_archive',return_value=ORIGIN),
              patch('observation_out_of_sample.observed_days',return_value=fixture)):
            report = evaluate(ROOT,ROOT,FINAL)
        calendar=calendar_plan(ROOT,date.fromisoformat(ORIGIN['date']),FINAL)
        label_audit,forecast_audit = dict(windows=labels),dict(forecasts=forecasts)
        selected = selected_windows(calendar, FINAL)
        gates = audit_assessment_gates(report, calendar)
        coverage = audit_economic_coverage(report,label_audit,selected,gates)['comparisons']['combined']
        self.assertTrue(coverage['publishesEconomics'])
        proof=audit_economic_windows(report,label_audit,forecast_audit,calendar)
        totals=proof['reconciledComparisons']['combined']
        group=report['comparisons']['combined']
        self.assertEqual(group['score']['status'],'insufficient_samples')
        self.assertNotIn('baselineMae',group['score'])
        self.assertGreater(totals['missingWindows'],0)
        self.assertGreater(totals['matchedWindows'],0)
        self.assertEqual(coverage['matchedWindows'],totals['matchedWindows'])
        self.assertEqual(totals['checkedOutcomes'],totals['matchedWindows']*12)
        effect=totals['pairedEffects']
        changed=effect['allocationChangedWindows']
        self.assertGreater(changed,0)
        base, high = (effect['scenarios'][fee] for fee in ('base','high'))
        self.assertEqual(base['higherReturnWindows'],changed)
        self.assertEqual(high['lowerReturnWindows'],changed)
        self.assertEqual(high['equalReturnWindows'],totals['matchedWindows']-changed)
        for window in high['windows']:
            self.assertEqual(float(window['changes']['terminalReturn']),-0.01 if window['allocationChanged'] else 0)
            self.assertEqual(float(window['changes']['commission']),6 if window['allocationChanged'] else 0)
            self.assertEqual(float(window['changes']['slippage']),3 if window['allocationChanged'] else 0)
        text = closeout.render(dict(evaluation=report, evaluationReceipt=RECEIPT, publishedManifestSha256='1'*64,
            economicAudit=proof, forward=None, labelAudit=dict(reproduced=0,complete=0,missing=0),
            forecastAudit=dict(reproducedForecasts=0,reproducedModels=0)))
        self.assertIn(f"| 量价＋全部 | 高费 | {totals['matchedWindows']} / {totals['selectedWindows']} | "
                      f"{changed} | 0 / {totals['matchedWindows']-changed} / {changed} |",text)
        for variant in ('policy','etf','margin'):
            self.assertIn(f"| {closeout.VARIANTS[variant]} | 基准费 |",text)
        first=group['economics']['windows'][0]
        self.assertEqual(first['choices']['baseline'],'bond_100')
        self.assertIsNone(group['economics']['averages']['bond_only']['high']['availableCash'])
        first['outcomes']['bond_only']['high']['commission'] = '991'
        with self.assertRaisesRegex(ValueError,'Economic costs, marks or cash differ'):
            audit_economic_windows(report,label_audit,forecast_audit,calendar)
        first['outcomes']['bond_only']['high']['commission'] = '5.01'
        group['economics']['averages']['bond_only']['high']['availableCashKnownWindows'] = 1
        with self.assertRaisesRegex(ValueError,'Economic summary does not reconcile'):
            audit_economic_windows(report,label_audit,forecast_audit,calendar)
        group['economics'].pop('averages')
        with self.assertRaisesRegex(ValueError,'Economic publication'):
            audit_economic_coverage(report,label_audit,selected,gates)

    def test_economic_coverage_counts_known_matches_before_publishing_results(self):
        cutoff = instant('2026-01-16T20:45:00+08:00')
        calendar = calendar_plan(ROOT,date.fromisoformat(ORIGIN['date']),cutoff)
        selected = selected_windows(calendar,cutoff)
        fixture = observations(cutoff)
        labels = dict(windows=[
            dict(entryDay=day, archiveSha256=fixture[date.fromisoformat(day)]['label']['latest']['archiveSha256'],
                 economicOutcomes=fixture[date.fromisoformat(day)]['label']['latest']['results'])
            for day in selected
        ])
        with (patch('observation_out_of_sample.first_archive',return_value=ORIGIN),
              patch('observation_out_of_sample.observed_days',return_value=fixture)):
            report = evaluate(ROOT,ROOT,cutoff)
        gates = audit_assessment_gates(report,calendar)
        checked = audit_economic_coverage(report,labels,selected,gates)['comparisons']['combined']
        self.assertGreater(checked['matchedWindows'],0)
        self.assertFalse(checked['publishesEconomics'])
        report['comparisons']['combined']['economics']['averages'] = {}
        with self.assertRaisesRegex(ValueError,'Economic publication'):
            audit_economic_coverage(report,labels,selected,gates)

    def test_economic_coverage_reconstructs_gaps_even_without_published_averages(self):
        calendar = calendar_plan(ROOT,date.fromisoformat(ORIGIN['date']),FINAL)
        selected = selected_windows(calendar,FINAL)
        fixture = observations(FINAL)
        first, second, third = map(date.fromisoformat,list(selected)[:3])
        fixture[first]['forecast'] = dict(status='missing',latest=None,sealedVariants=[])
        fixture[second]['label'] = dict(status='evidence_missing',latest=None,readyAt=None)
        fixture[third]['label']['latest']['results']['bond_100']['high']['availableCash'] = '481'
        labels = dict(windows=[
            dict(entryDay=str(day), archiveSha256=state['label']['latest']['archiveSha256'],
                 economicOutcomes=state['label']['latest']['results'])
            for day, state in fixture.items() if state['label']['latest'] is not None
        ])
        with (patch('observation_out_of_sample.first_archive',return_value=ORIGIN),
              patch('observation_out_of_sample.observed_days',return_value=fixture)):
            report = evaluate(ROOT,ROOT,FINAL)
        gates = audit_assessment_gates(report,calendar)
        checked = audit_economic_coverage(report,labels,selected,gates)['comparisons']['combined']
        self.assertFalse(checked['publishesEconomics'])
        self.assertEqual(checked['gaps'][str(first)],'paired_forecast_missing')
        self.assertEqual(checked['gaps'][str(second)],'label_evidence_missing')
        self.assertEqual(checked['gaps'][str(third)],'economic_outcome_unverified')
        economics = report['comparisons']['combined']['economics']
        del economics['status']
        with self.assertRaisesRegex(ValueError,'Economic publication'):
            audit_economic_coverage(report,labels,selected,gates)
        economics['status'] = 'economic_evidence_unverified'
        economics['gaps'][str(second)] = 'paired_forecast_missing'
        with self.assertRaisesRegex(ValueError,'Economic coverage'):
            audit_economic_coverage(report,labels,selected,gates)

    def test_fold_accounting_deduplicates_the_holding_days_of_overlapping_pairs(self):
        from observation_sample_accounting import fold_sample_accounting

        fixture = observations(FINAL)
        with (patch('observation_out_of_sample.first_archive',return_value=ORIGIN),
              patch('observation_out_of_sample.observed_days',return_value=fixture)):
            report = evaluate(ROOT,ROOT,FINAL)
        accounting = fold_sample_accounting(ROOT,report)
        first = accounting['folds'][0]
        group = first['comparisons']['combined']
        paired = [fixture[date.fromisoformat(day)]['window'] for day in group['pairedDays']]
        self.assertGreater(len(paired),1)
        self.assertEqual(group['distinctPairedHoldingDays'],len({day for row in paired for day in row.sessions}))
        self.assertLess(group['distinctPairedHoldingDays'],sum(len(row.sessions) for row in paired))
        self.assertEqual(first['verifiedDueDays'],len(first['eligibleDueEntries'])+len(first['crossBoundaryDueEntries']))

    def test_fold_capacity_excludes_past_windows_without_usable_forecasts(self):
        from observation_sample_accounting import fold_sample_accounting

        cutoff = instant('2026-01-16T20:45:00+08:00')
        fixture = observations(cutoff)
        fixture[date(2026,1,16)]['forecast'] = dict(status='missing',latest=None,sealedVariants=[])
        with (patch('observation_out_of_sample.first_archive',return_value=ORIGIN),
              patch('observation_out_of_sample.observed_days',return_value=fixture)):
            report = evaluate(ROOT,ROOT,cutoff)
        audit = fold_sample_accounting(ROOT,report)
        first = audit['folds'][0]['comparisons']['combined']
        self.assertEqual(first['pastWithoutUsableForecast'],['2026-01-16'])
        self.assertIn('2026-01-13',first['sealedForecastsAwaitingVerifiedLabel'])
        self.assertIn('2026-01-09',first['pairedDays'])
        result = audit['pairCapacity']['combined']
        scheduled = sum(fold['eligibleCalendarDays'] for fold in report['folds'])
        self.assertEqual(result['pairUpperBoundWithoutForecastRecovery'],scheduled-1)
        self.assertEqual(result['foldUpperBoundWithoutForecastRecovery'],3)
        self.assertEqual(result['remainingPairedDays'],120-len(first['pairedDays']))

    def test_label_replay_is_required_once_per_cited_date_before_closeout(self):
        sample = self.sample()
        good = dict(entryDay='2026-04-02',labelStatus='evidence_complete',labelArchiveSha256='a'*64)
        missing = dict(entryDay='2026-04-03',labelStatus='evidence_missing',labelArchiveSha256='b'*64)
        for group in sample['comparisons'].values():
            group['coverage'] = [good,missing]
            group['economics']['windows'] = [dict(entryDay=good['entryDay'],
                                                 labelArchiveSha256=good['labelArchiveSha256'])]
        answers = {row['entryDay']:dict(reproducedPayload=dict(observedAt=STAMP),
                   receipt=dict(archiveSha256=row['labelArchiveSha256']),status=row['labelStatus'])
                   for row in (good,missing)}

        def replay_label(project, root, store, day, cutoff, decision):
            self.assertEqual(cutoff.isoformat(),STAMP)
            return answers[str(day)]

        with TemporaryDirectory() as directory:
            root = Path(directory)
            packet = root/RECEIPT['path']/'records/evaluation.json'
            create(packet,dict(codeSha256={name:sha(ROOT/name) for name in (PROTOCOL,EXPERIMENT)}))
            with (
                patch.object(closeout,'first_archive',return_value=ORIGIN),
                patch.object(closeout,'latest_evaluation',return_value=((RECEIPT,sample),dict(unverified=0,pending=0))),
                patch('observation_out_of_sample.evaluate',return_value=sample),
                patch('observation_out_of_sample.calendar_plan',return_value={}),
                patch('observation_sample_ledger.audit_assessment_gates',return_value=dict(comparisons={})),
                patch('observation_economic_audit.audit_economic_coverage',return_value=dict(comparisons={})),
                patch('observation_decision_status.decision_row'),
                patch('audit_observation_repository.verify_session_label',side_effect=replay_label) as verify,
                patch.object(closeout,'publication_report',return_value=None),
            ):
                ready = closeout.from_evidence(ROOT,root,root,PUBLIC)
                self.assertEqual(ready['status'],'ready')
                self.assertEqual(ready['labelAudit']['reproduced'],2)
                self.assertEqual(ready['labelAudit']['complete'],1)
                self.assertEqual(ready['labelAudit']['missing'],1)
                self.assertEqual(verify.call_count,2)
                answers[missing['entryDay']]['receipt']['archiveSha256'] = 'c'*64
                with self.assertRaisesRegex(ValueError, 'did not match.*2026-04-03'):
                    closeout.from_evidence(ROOT,root,root,PUBLIC)
                sample['comparisons']['combined']['economics']['windows'][0]['labelArchiveSha256'] = 'd'*64
                with self.assertRaisesRegex(ValueError, 'Conflicting.*2026-04-02'):
                    closeout.from_evidence(ROOT,root,root,PUBLIC)

    def test_training_labels_reuse_original_audit_and_reject_wrong_targets_or_ready_time(self):
        date_str = '2026-04-02'
        ready = '2026-04-09T20:15:00+08:00'
        row = dict(entryDay=date_str, anchorDay='2026-04-01', lastSession='2026-04-09',
                   labelReadyAt=ready, labelArchiveSha256='a'*64, targets=[0.01,0.02],
                   decisionArchiveSha256='b'*64, decisionReceiptSha256='c'*64)
        cohort = dict(trainingCutoff='2026-04-10T00:00:00+08:00', rows=[row])
        decision = dict(archiveSha256='b'*64, receiptSha256='c'*64)
        outcome = dict(terminalReturn='0.01',maxDrawdown='0.02')
        receipt = dict(entryDay=date_str,archiveSha256='a'*64,labelReadyAt=ready,
                       path=f"reports/research-labels/{date_str}/{'d'*32}")
        payload = dict(entryDay=date_str,anchorDay=row['anchorDay'],lastSession=row['lastSession'],
                       observedAt='2026-04-09T20:14:59+08:00',decision=decision,
                       labels=dict(stock_bond_50_50=dict(base=outcome)))
        proof = dict(status='evidence_complete', receipt=receipt, reproducedPayload=payload,
                     accountingAudit=dict(matchedCases=6))
        with (patch('observation_decision_status.decision_row'),
              patch('audit_observation_repository.verify_session_label',return_value=proof) as verify):
            checked = {}
            result = reproduce_training_labels(ROOT,ROOT,ROOT,cohort,checked)
            self.assertEqual(result['verified'],1)
            self.assertEqual(result['windows'][0]['evidenceCutoff'],payload['observedAt'])
            self.assertEqual(result['windows'][0]['receiptPath'], receipt['path']+'/receipt.json')
            self.assertEqual(result['windows'][0]['accountingAudit']['matchedCases'],6)
            self.assertEqual(reproduce_training_labels(ROOT,ROOT,ROOT,cohort,checked),result)
            self.assertEqual(verify.call_count,1)
            row['targets'][1] = 0.3
            with self.assertRaisesRegex(ValueError,'2026-04-02.*Training targets differ'):
                reproduce_training_labels(ROOT,ROOT,ROOT,cohort,checked)
            row['targets'][1] = 0.02
            row['labelReadyAt'] = cohort['trainingCutoff']
            with self.assertRaisesRegex(ValueError,'not ready before the fold cutoff'):
                reproduce_training_labels(ROOT,ROOT,ROOT,cohort,checked)
            row['labelReadyAt'] = ready
            proof['accountingAudit'] = None
            with self.assertRaisesRegex(ValueError,'Training label differs from its sealed evidence'):
                reproduce_training_labels(ROOT,ROOT,ROOT,cohort,{})

    def test_training_features_match_raw_replayed_cells_and_policy_ids(self):
        from observation_labels import label_window
        from etf_research.observation_experiment import BASE, VARIANTS
        from etf_research.policy_events import instant

        day = date(2026,11,30)
        cutoff = instant('2026-12-07T00:00:00+08:00')
        window = label_window(ROOT,day,cutoff)
        sealed = '2026-11-30T08:52:06+08:00'
        cell = dict(value=0.2,verified=True,asOf=str(window.anchor),receivedAt=sealed,readyAt=sealed,
                    dependencyReadyAt=[sealed])
        cells = {feature: dict(cell) for feature in BASE}
        cells['policyActiveCount'] = dict(cell,value=1,eventIds=['event-1'])
        vectors = dict.fromkeys(VARIANTS)
        vectors['baseline'] = [0.2]*len(BASE)
        vectors['policy'] = [*vectors['baseline'], 1.0]
        row = dict(entryDay=str(day),inputSealedAt=sealed,vectors=vectors,eventIds=['event-1'])
        reference = dict(path='reports/research-decisions/2026-11-30/test',archiveSha256='a'*64,receiptSha256='b'*64)
        proof = dict(reference,cells=cells,sealedAt=sealed,evidenceCutoff=sealed,
                     reproducedFeatures=len(cells),availableVariants={'baseline':True,'policy':True})
        with patch('audit_observation_repository.reproduce_feature_decision', return_value=proof) as rebuild:
            audit = training_feature_evidence(ROOT,ROOT,ROOT,row,cutoff,dict(decision=reference),{})
            self.assertEqual(audit['reproducedFeatures'],len(BASE)+1)
            rebuild.assert_called_once()
            vectors['baseline'][0] = 0.23
            with self.assertRaisesRegex(ValueError,'Training feature values or policy IDs differ'):
                training_feature_evidence(ROOT,ROOT,ROOT,row,cutoff,dict(decision=reference),{})
            vectors['baseline'][0] = 0.2
            row['eventIds'] = ['later-edit']
            with self.assertRaisesRegex(ValueError,'Training feature values or policy IDs differ'):
                training_feature_evidence(ROOT,ROOT,ROOT,row,cutoff,dict(decision=reference),{})

    def test_fold_mae_reconciles_weighted_totals_and_keeps_an_empty_fold(self):
        report = self.sample()
        starts = ['2026-01-09','2026-04-09','2026-07-09']
        days = ['2026-01-12','2026-01-13','2026-04-13']
        report['folds'] = [
            dict(start=start,end=end,eligibleCalendarDays=50)
            for start,end in zip(starts,[*starts[1:],'2026-10-09'],strict=True)
        ]
        group = report['comparisons']['combined']
        group['score'] = dict(status='not_established',completedPairs=3,quarters=2,independentEvents=0,
                              baselineMae=[0.0625,0.0625],expandedMae=[0.03125,0.046875],
                              pairedImprovementInterval=[[-0.01,0.08],[-0.01,0.06]])
        group['foldCoverage'] = {
            start:dict(completedPairs=count) for start,count in zip(starts,[2,1,0],strict=True)
        }
        group['coverage'] = [
            dict(entryDay=day,fold=fold,reason=None)
            for day,fold in zip(days,[starts[0],starts[0],starts[1]],strict=True)
        ]+[dict(entryDay='2026-04-14',fold=starts[1],reason='label_evidence_missing')]
        labels = dict(windows=[dict(entryDay=day,outcome=['0','0.125']) for day in days],
                      reproduced=3,complete=3,missing=0)
        values = [
            ([0.03125,0.09375],[0.015625,0.109375]),
            ([0.03125,0.09375],[0.015625,0.109375]),
            ([0.125,0],[0.0625,0.015625]),
        ]
        forecasts = dict(forecasts=[
            dict(entryDay=day,predictions={'combined':dict(baseline=base,expanded=added)})
            for day,(base,added) in zip(days,values,strict=True)
        ],reproducedForecasts=3,reproducedModels=2)
        audit = audit_fold_errors(report,labels,forecasts)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            create(root/RECEIPT['path']/'records/evaluation.json',
                   dict(codeSha256={name:sha(ROOT/name) for name in (PROTOCOL,EXPERIMENT)}))
            with (patch('observation_out_of_sample.evaluate',return_value=report),
                  patch('audit_observation_repository.reproduce_evaluation_labels',return_value=labels) as label_replay,
                  patch('audit_observation_repository.reproduce_evaluation_forecasts',
                        return_value=forecasts) as forecast_replay,
                  patch('observation_out_of_sample.calendar_plan', return_value={}),
                  patch('observation_sample_ledger.audit_assessment_gates',
                        return_value=dict(comparisons={'combined':dict(publishesMetrics=True)})),
                  patch('observation_economic_audit.audit_economic_coverage',return_value=dict(comparisons={})),
                  patch('observation_fold_errors.audit_block_intervals', return_value={'mocked':True}) as intervals):
                checked = reproduce_evaluation(ROOT,root,root,RECEIPT,report)
            self.assertEqual(checked['foldErrorAudit'],audit)
            self.assertEqual(checked['blockIntervalAudit'],{'mocked':True})
            intervals.assert_called_once_with(report,labels,forecasts,{})
            label_replay.assert_called_once_with(ROOT,root,root,report,include_outcomes=True,economic_days={})
            forecast_replay.assert_called_once_with(ROOT,root,root,report,include_predictions=True,training_labels={},decision_features={})
        rows = audit['reconciledComparisons']['combined']
        self.assertEqual([row['pairedDays'] for row in rows],[2,1,0])
        self.assertEqual(rows[0]['meanPairedImprovement'],[0.015625,0.015625])
        self.assertEqual(rows[1]['meanPairedImprovement'],[0.0625,0.015625])
        self.assertIsNone(rows[2]['baselineMae'])
        self.assertIsNone(rows[2]['meanPairedImprovement'])
        result = dict(evaluation=report,evaluationReceipt=RECEIPT,publishedManifestSha256='1'*64,
                      forward=None,labelAudit=labels,forecastAudit=forecasts,foldErrorAudit=audit)
        rendered = closeout.render(result)
        self.assertIn('| 量价＋全部 | 2026-07-09 至 2026-10-09 | 0 / 50 | — | — | — | — |',rendered)
        self.assertIn('| 量价＋全部 | 2026-01-09 至 2026-04-09 | 2 / 50 | 3.12% / 1.56% | +1.562',rendered)
        group['score']['baselineMae'][0] = 0.5
        with self.assertRaisesRegex(ValueError,'Fold-weighted baselineMae'):
            audit_fold_errors(report,labels,forecasts)
        labels['windows'].pop()
        with self.assertRaisesRegex(ValueError,'Missing reproduced forecast, outcome or fold'):
            audit_fold_errors(report,labels,forecasts)

    def test_paired_intervals_recompute_full_calendar_masks(self):
        fixture = observations(FINAL)
        labels,forecasts = [],[]
        for index,(day,state) in enumerate(fixture.items()):
            pair = state['forecast']['latest']['comparisons']['combined']
            pair['baseline'] = [0.004+(index%7)*0.003,0.002+(index%9)*0.004]
            pair['expanded'] = [0.008+(index%5)*0.004,0.004+(index%5)*0.003]
            if index%11==0:
                state['label'] = dict(status='evidence_missing',latest=None,readyAt=None)
            else:
                label = state['label']['latest']['results']['stock_bond_50_50']['base']
                labels.append(dict(entryDay=str(day),outcome=[label['terminalReturn'],label['maxDrawdown']]))
            forecasts.append(dict(entryDay=str(day),predictions=state['forecast']['latest']['comparisons']))
        with (patch('observation_out_of_sample.first_archive',return_value=ORIGIN),
              patch('observation_out_of_sample.observed_days',return_value=fixture)):
            report = evaluate(ROOT,ROOT,FINAL)
        plan=calendar_plan(ROOT,date.fromisoformat(ORIGIN['date']),FINAL)
        calendars={str(fold):tuple(map(str,phase['calendar'])) for fold,phase in plan.items()}
        proof = audit_block_intervals(report,dict(windows=labels),dict(forecasts=forecasts),calendars)
        compared = proof['reconciledComparisons']['combined']
        self.assertEqual(compared['validResamples'],2000)
        self.assertEqual(compared['blockSessions'],10)
        self.assertEqual(compared['seed'],20261127)
        self.assertEqual(len(compared['foldCalendars']),3)
        self.assertGreater(sum(fold['maskedDays'] for fold in compared['foldCalendars'].values()),0)
        score = report['comparisons']['combined']['score']
        for sealed,audited in zip(score['pairedImprovementInterval'],compared['interval'],strict=True):
            for expected,actual in zip(sealed,audited,strict=True):
                self.assertAlmostEqual(actual,expected,12)
        score['pairedImprovementInterval'][0][0] += 0.01
        with self.assertRaisesRegex(ValueError,'Resampled improvement interval differs for combined'):
            audit_block_intervals(report,dict(windows=labels),dict(forecasts=forecasts),calendars)

    def test_sparse_calendar_keeps_draws_with_no_valid_pairs(self):
        start = date(2026,1,5)
        days = tuple(str(start+timedelta(days=index)) for index in range(70))
        checked = replay_interval({'first':{days[0]:(0.01,0.02)}},{'first':days})
        self.assertEqual(checked['foldCalendars']['first']['maskedDays'],69)
        self.assertLess(checked['validResamples'],1900)
        self.assertGreater(checked['validResamples'],0)
        self.assertIsNone(checked['interval'])

    def test_forward_target_is_shown_only_at_a_verified_anniversary(self):
        account = 'monthly_50_50_base'
        progress = dict(netReturn=.0047528, maxCloseDrawdown=.0225135, totalCostCny='84.420',
                        netReturnVsBond=.0060928, netReturnVsCash=.0047528)
        partial = dict(months=6, anniversary='2027-05-05', state='complete', endSession='2027-05-06',
                       accounts={account: dict(netAnnualized=None, atLeast4Pct=None, atLeast5Pct=None,
                                               maxCloseDrawdown=.037, recovery=None)})
        unverified = dict(months=24, anniversary='2028-11-05', state='awaiting_publication',
                          endSession='2028-11-06', accounts={account: dict(netAnnualized=.085)})
        for rate, reached4, reached5, target in (
            (.039, False, False, '低于 4% 门槛'),
            (.04, True, False, '达到 4% 门槛'),
            (.05, True, True, '达到 5% 门槛'),
        ):
            with self.subTest(rate=rate):
                window = dict(months=12, anniversary='2027-11-05', state='complete', endSession='2027-11-05',
                              accounts={account: dict(netAnnualized=rate, atLeast4Pct=reached4, atLeast5Pct=reached5,
                                                      maxCloseDrawdown=.08, recovery={'recoveredOn': None})},
                              publication=dict(checkpointAsOf='2027-11-08',availableAt='2027-11-08T17:10:00+08:00'))
                forward = dict(asOf='2027-11-05', returnIntervals=240, progress={account: progress},
                               milestones=[partial, window, unverified])
                evidence = '\n'.join(closeout.forward_evidence_lines(forward))
                self.assertIn('84.42 元', evidence)
                self.assertIn('+0.61 个百分点', evidence)
                self.assertIn('观察未满一年', evidence)
                self.assertIn(target + ' | 8.00% | 期末仍在回撤中', evidence)
                self.assertIn('12 个月的 2027-11-05 估值随 2027-11-08 检查点于 2027-11-08T17:10:00+08:00 发布。',evidence)
                self.assertIn('| 24 个月 | 2028-11-05 | 等待正式发布 | — | — | 待核验 |', evidence)
                self.assertNotIn('8.50%', evidence)

    def test_closeout_uses_only_the_verified_publication_prefix(self):
        catalog = read(ROOT/closeout.CATALOG)
        first, later = catalog['batches'][:2]
        first_receipt = read(ROOT/first['receipt'])
        later_receipt = read(ROOT/later['receipt'])
        manifest = first_receipt['packManifestSha256']
        unpublished = '0'*64
        with TemporaryDirectory() as directory:
            output = Path(directory)/'report'
            seed = closeout.run(ROOT,output,publication_manifest=catalog['seed']['manifestSha256'])
            self.assertEqual(seed['status'],'observation_origin_pending')
            self.assertEqual(seed['publishedManifestSha256'],catalog['seed']['manifestSha256'])
            # The later batch already has a verified origin. It must be invisible to the pinned run.
            current = closeout.run(ROOT,output,publication_manifest=later_receipt['packManifestSha256'])
            self.assertEqual(current['status'],'observation_in_progress')
            self.assertEqual(current['publishedThrough'],later_receipt['asOf'])
            pinned = closeout.run(ROOT,output,publication_manifest=manifest)
            self.assertEqual(pinned['status'],'observation_origin_pending')
            self.assertEqual(pinned['publishedThrough'],first_receipt['asOf'])
            self.assertEqual(pinned['publishedManifestSha256'],manifest)
            with self.assertRaisesRegex(ValueError,'not in the public catalog'):
                closeout.run(ROOT,output,publication_manifest=unpublished)
            self.assertFalse(output.exists())

    def test_output_is_only_created_when_evidence_is_ready(self):
        with TemporaryDirectory() as directory:
            output=Path(directory)/'report'
            ready=dict(status='ready',publishedThrough=STAMP,evaluation=self.sample(),evaluationReceipt=RECEIPT,
                       publishedManifestSha256=PUBLIC['publishedManifestSha256'],forward=None,
                       labelAudit=dict(reproduced=0,complete=0,missing=0,windows=[]),
                       forecastAudit=dict(reproducedForecasts=0,reproducedModels=0,forecasts=[],models=[]))
            with patch.object(closeout,'audit'),patch.object(closeout,'from_evidence',return_value=dict(status='final_labels_pending')):
                self.assertEqual(closeout.run(ROOT,output)['status'],'final_labels_pending')
            self.assertFalse(output.exists())
            ledger = dict(rows=[], status='verified', studyOrigin=ORIGIN, asOf=STAMP,
                          finalOn='2026-10-09',calendarUnknownYear=None)
            coverage = dict(days=[],studyOrigin=ORIGIN,asOf=STAMP,studyEndBefore='2026-10-09',
                            calendarUnknownYear=None,qualifiedAtActualDecision={},
                            acquisition=dict(expected=0,qualified=0,missingCalendarYear=None))
            midterm = dict(status='reproduced',cutoffAt='2026-04-09T00:00:00+08:00',verifiedCopies=3,
                           firstReceipt=dict(archiveSha256='f'*64,archiveVerifiedAt='2026-04-09T20:45:04+08:00'),
                           review=dict(acquisition=dict(expected=121,qualified=119),
                                       policy=dict(status='verified',independentEventIds=['event-1'])),
                           missingReviewArchives=['e'*64])
            with (patch.object(closeout,'audit'),patch.object(closeout,'from_evidence',return_value=ready),
                  patch.object(closeout,'sample_ledger',return_value=ledger) as samples,
                  patch.object(closeout,'audit_study_coverage',return_value=coverage) as annual,
                  patch.object(closeout,'verify_midterm_review',return_value=midterm) as verify_midterm):
                self.assertEqual(closeout.run(ROOT,output)['status'],'ready')
            self.assertEqual(annual.call_args.kwargs['study_end_before'],date(2026,10,9))
            self.assertEqual(verify_midterm.call_args.args[3].isoformat(),STAMP)
            self.assertEqual(read(output/'result.json')['midtermEvidence'],midterm)
            document = (output/'README.md').read_text(encoding='utf-8')
            self.assertIn(midterm['firstReceipt']['archiveSha256'],document)
            self.assertIn('119/121，独立政策事件数为 1',document)
            self.assertIn('观察区间截至 2026-10-09 前，共 0 个已核应采日',document)
            self.assertIn('另有 1 份到期后的评估归档缺中期复盘',document)
            pending = dict(midterm,status='awaiting_midterm_publication',review=None,firstReceipt=None,verifiedCopies=0)
            pending_text = closeout.render(dict(ready,midtermEvidence=pending))
            self.assertIn('暂无可核验的中期复盘',pending_text)
            self.assertNotIn(midterm['firstReceipt']['archiveSha256'],pending_text)
            self.assertEqual(samples.call_args.args[2].isoformat(), STAMP)
            self.assertEqual(samples.call_args.kwargs['assessment'][0], RECEIPT)
            self.assertEqual(read(output/'result.json')['sampleLedger'], ledger)
            self.assertEqual(read(output/'result.json')['annualCollectionCoverage'],coverage)
            self.assertEqual(read(output/'result.json'),ready)
            self.assertIn(RECEIPT['archiveSha256'],(output/'README.md').read_text(encoding='utf-8'))
            origin = dict(checkpoints=[{'session':'2026-11-05'},{'session':'2026-11-06'}],
                          firstBoundPublication=dict(availableAt='2026-11-09T17:10:08+08:00',
                                                     predecessorSession='2026-11-06'))
            origin_text = closeout.render(dict(ready,forwardAccounting=dict(
                verifiedValuations=378,fillsOutsideDailyRange=0,openingEvidence=origin)))
            self.assertIn('原始检查点 2026-11-05、2026-11-06 与后续账本逐户对账',origin_text)
            self.assertIn('2026-11-09T17:10:08+08:00，接续 2026-11-06 日检查点',origin_text)
            with_accounts = dict(ready, forward=dict(checkpointSha256='a'*64,progress={},milestones=[]))
            accounting = dict(checkpointSha256='a'*64, verifiedValuations=378)
            full_output = Path(directory)/'report-with-forward-accounts'
            with (patch.object(closeout,'audit'), patch.object(closeout,'from_evidence',return_value=with_accounts),
                  patch.object(closeout,'sample_ledger',return_value=ledger), patch.object(closeout,'render',return_value='report'),
                  patch.object(closeout,'verify_midterm_review',return_value=pending),
                  patch.object(closeout,'audit_study_coverage',return_value=coverage),
                  patch.object(closeout,'audit_forward_accounts',return_value=accounting) as audit_accounts):
                self.assertEqual(closeout.run(ROOT,full_output)['status'],'ready')
                self.assertEqual(read(full_output/'result.json')['forwardAccounting'], accounting)
                self.assertEqual(audit_accounts.call_args.args[1].isoformat(), STAMP)
                audit_accounts.return_value = dict(accounting, checkpointSha256='b'*64)
                with self.assertRaisesRegex(ValueError, 'different published checkpoint'):
                    closeout.run(ROOT,Path(directory)/'mismatched-report')
                account_time = '2026-10-09T17:10:00+08:00'
                now = instant('2026-10-10T23:00:00+08:00')
                with_accounts['forward']['milestones'] = []
                with_accounts['forwardPublicReadback'] = dict(
                    status='verified',hostReadyAt=account_time,operation='older')
                audit_accounts.return_value = dict(accounting,operation='older')
                with patch.object(closeout,'public_readback_selection',return_value=({'status':'verified'},{})):
                    published_output = Path(directory)/'public-historical-account-report'
                    result = closeout.run(ROOT,published_output,public_readback_as_of=now)
                    self.assertEqual(result['forwardPublicReadback']['operation'],'older')
                    audit_accounts.assert_called_with(ROOT,instant(account_time),milestones=[],progress={})
                    audit_accounts.return_value = dict(accounting,operation='newer')
                    with self.assertRaisesRegex(ValueError,'different GitHub publication'):
                        closeout.run(ROOT,Path(directory)/'mismatched-account-operation',public_readback_as_of=now)
