"""Regression checks for comparing tonight's formal label with a prior diagnostic."""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from etf_research.policy_events import instant
from etf_research.publication import read
from observation_label_accounting_audit import compare_preseal

PRESEAL = ROOT/'reports/2026-12-04-first-label-preseal/verification.json'


class PresealComparisonTests(unittest.TestCase):
    def setUp(self):
        self.expectation = read(PRESEAL)
        self.checked = instant('2026-12-04T20:15:04+08:00')
        self.ready = instant(self.expectation['marketEvidenceAvailableAt'])
        expected = self.expectation
        # The formal payload is a test fixture. Its price and mark inputs come from
        # the published pre-seal diagnostic, without writing any archive receipt.
        days = expected['holdingDays']
        payload = dict(entryDay=expected['entryDay'], anchorDay=expected['anchorDay'], sessions=days,
                       observedAt=self.checked.isoformat(),
                       decision=dict(path=expected['decision']['decisionPath'],
                                     archiveSha256=expected['decision']['archiveSha256']),
                       openingEvidence=deepcopy(expected['openingReceipts']),
                       prices=deepcopy(expected['marketEvidence']), labels={})
        for allocation, cases in expected['cases'].items():
            payload['labels'][allocation] = {}
            for fee, case in cases.items():
                mark_dates = ('initial_cash', *days)
                payload['labels'][allocation][fee] = dict(
                    marks=[case['marks'][day] for day in mark_dates],
                    terminalReturn=case['terminalReturn'], maxDrawdown=case['maxDrawdown'],
                    commission=case['commissionCny'], slippage=case['slippageCny'],
                    orders={symbol: {key: order[key] for key in ('requested', 'filled', 'reason')}
                            for symbol, order in case['orders'].items()})
        self.formal = dict(receipt={'archiveSha256': 'b'*64}, reproducedPayload=payload)
        self.hashes = {'PROTOCOL_OBSERVATION_V1.md': expected['protocolSha256'],
                       'src/etf_research/observation_experiment.py': expected['ledgerEngineSha256']}

    def test_waits_for_actual_receipt_and_honors_the_historical_cutoff(self):
        missing = dict(receipt=None, reproducedPayload=None)
        early = compare_preseal(self.expectation, missing, self.ready-timedelta(microseconds=1), {})
        self.assertEqual(early['status'], 'preseal_evidence_after_cutoff')
        self.assertEqual(early['matchedCases'], 0)
        waiting = compare_preseal(self.expectation, missing, self.ready, {})
        self.assertEqual(waiting['status'], 'awaiting_formal_label')
        self.assertIsNone(waiting['labelArchiveSha256'])

    def test_reports_a_sealed_attempt_with_missing_inputs(self):
        payload = self.formal['reproducedPayload']
        payload['labels'] = None
        payload['gaps'] = {'2026-12-04': {'reason': 'price_evidence_not_ready'}}
        result = compare_preseal(self.expectation, self.formal, self.checked, self.hashes)
        self.assertEqual(result['status'], 'formal_label_missing_inputs')
        self.assertEqual(result['gaps'], payload['gaps'])
        self.assertEqual(result['matchedMarks'], 0)

    def test_reconciles_all_six_cases_and_thirty_six_value_marks(self):
        result = compare_preseal(self.expectation, self.formal, self.checked, self.hashes)
        self.assertEqual(result['status'], 'matched')
        self.assertEqual(result['matchedCases'], 6)
        self.assertEqual(result['matchedMarks'], 36)
        self.assertEqual(result['resultDifferences'], [])

    def test_preserves_a_new_price_version_as_an_input_difference(self):
        evidence = self.formal['reproducedPayload']['prices']['2026-12-04']
        evidence['evidence'][0]['sha256'] = 'a'*64
        result = compare_preseal(self.expectation, self.formal, self.checked, self.hashes)
        self.assertEqual(result['status'], 'different_input_versions')
        self.assertEqual(result['inputDifferences'], ['price_evidence:2026-12-04'])
        self.assertEqual(result['matchedMarks'], 0)

    def test_flags_a_mark_or_a_fee_difference_against_identical_inputs(self):
        case = self.formal['reproducedPayload']['labels']['stock_bond_50_50']['base']
        case['marks'][-1] = str(Decimal(case['marks'][-1]) + Decimal('0.01'))
        case['slippage'] = str(Decimal(case['slippage']) + Decimal('0.01'))
        result = compare_preseal(self.expectation, self.formal, self.checked, self.hashes)
        self.assertEqual(result['status'], 'different_results')
        self.assertEqual(result['matchedCases'], 5)
        self.assertEqual(result['matchedMarks'], 35)
        self.assertEqual(result['resultDifferences'], [{
            'allocation': 'stock_bond_50_50', 'scenario': 'base', 'fields': ['marks:2026-12-04', 'slippage'],
        }])

    def with_cash_fields(self):
        expected = self.expectation
        expected.update(schemaVersion=2, marketAsOf=expected['marketEvidenceAvailableAt'])
        for allocation, cases in expected['cases'].items():
            for fee, case in cases.items():
                case.update(endingCashCny='17.11', availableCashCny='12.11', dividendReceivableCny='0.07')
                self.formal['reproducedPayload']['labels'][allocation][fee].update(
                    endingCash='17.11', availableCash='12.11', dividendReceivable='0.07')

    def test_reconciles_the_expanded_cash_breakdown(self):
        self.with_cash_fields()
        result = compare_preseal(self.expectation, self.formal, self.checked, self.hashes)
        self.assertEqual((result['status'], result['matchedCases'], result['matchedMarks']), ('matched', 6, 36))

    def test_flags_each_cash_difference_even_when_all_equity_marks_match(self):
        self.with_cash_fields()
        case = self.formal['reproducedPayload']['labels']['stock_bond_50_50']['base']
        for field in ('endingCash', 'availableCash', 'dividendReceivable'):
            with self.subTest(field=field):
                previous = case[field]
                case[field] = str(Decimal(previous) + Decimal('0.01'))
                result = compare_preseal(self.expectation, self.formal, self.checked, self.hashes)
                self.assertEqual((result['status'], result['matchedCases'], result['matchedMarks']),
                                 ('different_results', 5, 36))
                self.assertEqual(result['resultDifferences'], [
                    {'allocation': 'stock_bond_50_50', 'scenario': 'base', 'fields': [field]},
                ])
                case[field] = previous

    def test_rejects_a_backdated_readiness_timestamp(self):
        self.with_cash_fields()
        self.expectation['marketEvidenceAvailableAt'] = (self.ready-timedelta(microseconds=1)).isoformat()
        with self.assertRaisesRegex(ValueError, 'readiness does not match'):
            compare_preseal(self.expectation, self.formal, self.checked, self.hashes)

    def test_same_inputs_do_not_make_a_late_diagnostic_preseal(self):
        self.with_cash_fields()
        publication = self.checked + timedelta(seconds=5)
        for delay, status in ((-1,'matched'), (0,'preseal_cutoff_not_before_formal'),
                              (1,'preseal_cutoff_not_before_formal'), (6,'preseal_evidence_after_cutoff')):
            with self.subTest(delay=delay):
                market_cutoff = self.checked + timedelta(seconds=delay)
                self.expectation['marketAsOf'] = market_cutoff.isoformat()
                result = compare_preseal(self.expectation, self.formal, publication, self.hashes)
                self.assertEqual(result['status'], status)
                self.assertEqual(result['matchedCases'], 6 if delay<0 else 0)
                if delay<=5:
                    self.assertEqual(result['expectationMarketCutoff'],market_cutoff.isoformat())
                    self.assertEqual(result['formalEvidenceCutoff'],self.checked.isoformat())


if __name__ == '__main__':
    unittest.main()
