from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from observation_sample_ledger import assessment_by_day
from observation_out_of_sample import VARIANT_NAMES


class SampleLedgerTests(unittest.TestCase):
    def assessment(self):
        covered = dict(entryDay='2027-03-02', reason=None, fold='2027-02-28', eventIds=['official-event'],
                       labelStatus='evidence_complete', labelArchiveSha256='a'*64,
                       forecastStatus='sealed_predictions', forecastArchiveSha256='b'*64)
        replayed = dict(covered, entryDay='2027-03-03')
        waiting = dict(covered, entryDay='2027-03-04', reason='label_holding_period_incomplete',
                       labelStatus='holding_period_incomplete', labelArchiveSha256=None)
        result = dict(coverage=[covered, replayed, waiting],
                      score=dict(completedPairs=2, quarters=1, independentEvents=1))
        return dict(comparisons={name: deepcopy(result) for name in VARIANT_NAMES})

    def test_counts_distinguish_paired_dates_from_deduplicated_events_and_waiting_labels(self):
        indexed, counts = assessment_by_day(self.assessment())
        self.assertEqual(counts['combined'], dict(completedPairs=2, quarters=1, independentEvents=1))
        self.assertEqual(indexed['2027-03-04']['combined']['reason'], 'label_holding_period_incomplete')
        self.assertEqual(set(indexed['2027-03-02']), set(VARIANT_NAMES))

    def test_reject_duplicate_date_mismatched_counts_or_missing_proof(self):
        for change, reason in (
                (lambda group: group['coverage'].append(group['coverage'][0]), 'Duplicate'),
                (lambda group: group['score'].update(completedPairs=3), 'do not reconcile'),
                (lambda group: group['coverage'][0].pop('forecastArchiveSha256'), 'Missing pair evidence')):
            with self.subTest(reason=reason):
                report = self.assessment()
                change(report['comparisons']['combined'])
                with self.assertRaisesRegex(ValueError, reason):
                    assessment_by_day(report)
