from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from observation_training_coverage import calendar_capacity, training_coverage
from etf_research.observation_experiment import VARIANTS
from etf_research.policy_events import instant


class TrainingCoverageTests(unittest.TestCase):
    def test_calendar_upper_bound_excludes_only_verified_missing_inputs(self):
        dates = tuple(map(date.fromisoformat, (
            '2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04',
            '2026-12-07', '2026-12-08', '2026-12-09',
        )))
        preview = {
            'studyOrigin': {'date': '2026-11-28'},
            'firstFoldStart': '2027-02-28',
            'trainingCutoff': '2027-02-28T00:00:00+08:00',
            'comparisons': {name: {'readyTrainingDays': 0} for name in VARIANTS},
        }
        sealed = {'status': 'eligible_inputs', 'latest': {
            'availableVariants': {name: name not in ('policy','combined') for name in VARIANTS},
        }}
        observed = instant('2026-12-02T20:15:04+08:00')
        with patch('observation_training_coverage.expected_days', return_value=(dates,2027)), patch(
            'observation_training_coverage.decision_row', side_effect=(sealed,{'status':'pending'}),
        ) as decision:
            result = calendar_capacity(Path('.'),Path('.'),observed,preview)
        self.assertEqual(decision.call_count, 2)
        self.assertEqual(result['knownWindows'], 3)
        self.assertEqual(result['comparisons']['baseline']['maximumFromKnownWindows'], 3)
        self.assertEqual(result['comparisons']['policy'], {
            'sealedInputExclusions':1, 'maximumFromKnownWindows':2, 'minimumBeyondKnownWindows':38,
        })

    def test_preview_counts_only_decisions_due_and_verified_variant_rows(self):
        observed = instant('2026-12-02T20:15:04+08:00')
        previous, today, tomorrow = map(date.fromisoformat, ('2026-12-01', '2026-12-02', '2026-12-03'))
        origin = {'date': '2026-11-28'}
        admitted = {'lastSession': '2026-12-01', 'labelReadyAt': observed.isoformat(),
                    'decisionArchiveSha256': 'decision', 'labelArchiveSha256': 'label',
                    'vectors': {'baseline': [0], 'policy': None, 'etf': [0], 'margin': [0], 'combined': None}}
        with patch('observation_training_coverage.first_archive', return_value=origin), patch(
            'observation_training_coverage.expected_days', return_value=((previous,today,tomorrow),None),
        ), patch('observation_training_coverage.label_window', return_value=SimpleNamespace(last=today)), patch(
            'observation_training_coverage.admitted_row',
            side_effect=((admitted,None),(None,{'reason':'label_holding_period_incomplete'})),
        ) as admit:
            result = training_coverage(Path('.'), Path('.'), observed, include_candidate_inputs=True)
        self.assertEqual(result['checkedDecisionDays'], 2)
        self.assertEqual(admit.call_args.args[5], observed+timedelta(microseconds=1))
        self.assertEqual(result['candidateInputs'], {
            'trainingCutoff': (observed+timedelta(microseconds=1)).isoformat(), 'rows': [admitted],
        })
        self.assertEqual(result['admittedBaselineDays'], 1)
        self.assertEqual(result['comparisons']['policy'], {'readyTrainingDays':0,'remainingDays':40})
        self.assertEqual(result['comparisons']['etf'], {'readyTrainingDays':1,'remainingDays':39})
        self.assertEqual(result['exclusions'], {'label_holding_period_incomplete':1})

    def test_first_fold_cutoff_stays_exclusive_in_later_queries(self):
        observed = instant('2027-03-01T20:00:00+08:00')
        cutoff = instant('2027-02-28T00:00:00+08:00')
        entry = date(2027,2,22)
        with patch('observation_training_coverage.first_archive', return_value={'date':'2026-11-28'}), patch(
            'observation_training_coverage.expected_days', return_value=((entry,),None),
        ), patch('observation_training_coverage.label_window', return_value=SimpleNamespace(last=date(2027,2,26))), patch(
            'observation_training_coverage.admitted_row', return_value=(None,{'reason':'label_ready_after_fold_cutoff'}),
        ) as admit:
            result = training_coverage(Path('.'),Path('.'),observed)
        self.assertEqual(admit.call_args.args[5], cutoff)
        self.assertEqual(result['status'], 'first_fold_cutoff_elapsed')
        self.assertEqual(result['comparisons']['baseline']['readyTrainingDays'], 0)
        self.assertNotIn('candidateInputs', result)
