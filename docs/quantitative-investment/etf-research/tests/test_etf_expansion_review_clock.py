"""Check point-in-time research references for newly sealed ETF reviews."""
from datetime import datetime, timedelta
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from etf_expansion_api import ARCHIVED_STUDIES, INDEX_BASE_VERIFIED_AT, INDEX_REPORT, INDEX_UPDATES, PAIR_RELEASES
from etf_expansion_holdings import EVIDENCE_READY
from etf_expansion_review import (
    HOLDINGS_FILE, INITIAL_COMPARISON_READY, LATEST_COMPARISON_READY,
    read_review, research_evidence, seal_ready_reviews, verify_review,
)
from etf_research.publication import read


class ExpansionReviewClockTests(unittest.TestCase):
    def test_withheld_reference_does_not_require_or_disclose_any_archive(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            before = INITIAL_COMPARISON_READY - timedelta(microseconds=1)
            result = research_evidence(root, before, strict_clock=True)
            for key in ('comparisonSha256', 'pairedCases', 'holdingsSha256', 'holdingsFunds',
                        'indexSha256', 'indexesVerified', 'indexWeightDate'):
                self.assertIsNone(result[key], key)
            self.assertEqual(result['historicalComparisons'], [])
            self.assertEqual(result['examplePortfolioConcentration'], [])
            self.assertNotIn('commonWindowEvidence', result)
            self.assertNotIn('navCoverageEvidence', result)
        deployment = read(ROOT / 'reports/2026-12-11-expansion-workbench/deployment.json')
        comparison_path = PAIR_RELEASES['initial'][0] + '/manifest.json'
        self.assertEqual(deployment['installedSha256'][comparison_path], PAIR_RELEASES['initial'][1])
        self.assertEqual(deployment['verifiedAt'], INITIAL_COMPARISON_READY.isoformat())
        self.assertEqual(INITIAL_COMPARISON_READY, INDEX_BASE_VERIFIED_AT)

    def test_initial_comparisons_ignore_later_readiness_until_the_verified_instant(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            initial = PAIR_RELEASES['initial'][0]
            latest = PAIR_RELEASES['latest'][0]
            paths = (INDEX_REPORT, f'{initial}/manifest.json', f'{initial}/comparisons.json',
                     f'{latest}/manifest.json', f'{latest}/comparisons.json')
            for name in paths:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(ROOT / name, target)
            readiness = root / latest / 'readiness.json'
            before = LATEST_COMPARISON_READY - timedelta(microseconds=1)
            early = research_evidence(root, before, strict_clock=True)
            self.assertEqual((early['pairedCases'], early['indexesVerified'], early['holdingsFunds']), (4, 1, None))
            readiness.write_bytes(b'invalid later archive')
            self.assertEqual(research_evidence(root, before, strict_clock=True), early)
            with self.assertRaisesRegex(ValueError, 'readiness checksum'):
                research_evidence(root, LATEST_COMPARISON_READY, strict_clock=True)
            copyfile(ROOT / latest / 'readiness.json', readiness)
            self.assertEqual(research_evidence(root, before, strict_clock=True), early)
            current = research_evidence(root, LATEST_COMPARISON_READY, strict_clock=True)
            self.assertEqual((current['pairedCases'], current['indexesVerified'], current['holdingsFunds']), (7, 1, None))
            self.assertNotEqual(current['comparisonSha256'], early['comparisonSha256'])

    def test_holdings_gate_and_independent_coverage_preserve_later_archive_output(self):
        earlier = EVIDENCE_READY - timedelta(microseconds=1)
        before = research_evidence(ROOT, earlier, strict_clock=True)
        self.assertIsNone(before['holdingsSha256'])
        self.assertIsNone(before['holdingsFunds'])
        self.assertEqual(before['examplePortfolioConcentration'], [])
        self.assertEqual(before['navCoverageEvidence']['funds'], 12)
        after = research_evidence(ROOT, EVIDENCE_READY, strict_clock=True)
        self.assertEqual(after['holdingsFunds'], 12)
        self.assertEqual(after['holdingsPeriod'], '2026-09-30')
        self.assertGreater(len(after['examplePortfolioConcentration']), 0)
        self.assertEqual(after['indexesVerified'], 3)
        self.assertEqual(after, research_evidence(ROOT, EVIDENCE_READY))

    def test_future_scheduled_review_seals_and_reads_back_schema_three(self):
        days = ['2026-12-11', '2026-12-14', '2026-12-15', '2026-12-16', '2026-12-17']
        cutoff = datetime.fromisoformat('2026-12-18T00:26:00+00:00')
        sealed_at = cutoff + timedelta(seconds=1)
        due = '2026-12-18T00:15:00+00:00'
        phase = dict(state='not_captured', coverage=None, dueAt=due, receipt=None)
        unknown = dict(allAdmission='unreviewed', benchmarkAdmission='unreviewed',
                       reconciledPrices=0, fundCount=12)
        overview = dict(
            observedAt=cutoff.isoformat(), calendarVerifiedThrough='2026-12-31', calendarSha256='fixture-calendar',
            weeklyPeriods=[dict(review=1, sessions=days, schedulePairs=0,
                                reviewStatus=dict(state='awaiting_seal'))],
            sessionLedger=[dict(day=day, phases=dict(close=phase, register=phase), evidence=unknown) for day in days],
            attemptsByDay={},
        )
        latest = PAIR_RELEASES['latest'][0]
        source_files = [
            'config/etf_expansion.json', HOLDINGS_FILE, INDEX_REPORT,
            f'{latest}/manifest.json', f'{latest}/comparisons.json', f'{latest}/readiness.json',
            *(item[2] for item in INDEX_UPDATES),
            *(ARCHIVED_STUDIES[key][0] for key in ('common-windows', 'holdings-coverage')),
        ]
        with TemporaryDirectory() as temp, patch('etf_expansion_status.status', return_value=overview):
            root = Path(temp)
            (root / 'data/snapshots').mkdir(parents=True)
            for name in source_files:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(ROOT / name, target)

            ready, = seal_ready_reviews(root, cutoff, clock=lambda: sealed_at)
            self.assertIsNone(read_review(root, 1, cutoff))
            report = read_review(root, 1, sealed_at)['report']
            self.assertEqual(report['schemaVersion'], 3)
            self.assertEqual((report['counts']['expectedSessions'], report['counts']['unknownAdmissionSessions']), (5, 5))
            self.assertEqual(report['research'], research_evidence(ROOT, cutoff))
            self.assertEqual(verify_review(root, 1, sealed_at)['manifestSha256'], ready['manifestSha256'])


if __name__ == '__main__':
    unittest.main()
