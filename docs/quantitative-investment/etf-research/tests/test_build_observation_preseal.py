"""Pre-seal reconciliation honors the public cutoff and sealed label state."""
from datetime import date
from pathlib import Path
from unittest.mock import patch
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from build_observation_preseal import verify_window
from etf_research.policy_events import instant


class PresealWindowTests(unittest.TestCase):
    def setUp(self):
        self.entry = date(2026, 12, 3)
        self.published = dict(publishedThrough='2026-12-08T22:20:00+08:00',
                              publishedManifestSha256='0'*64)
        self.observed = instant('2026-12-09T16:10:00+08:00')

    def run_window(self, observed=None):
        return verify_window(ROOT, ROOT, ROOT, self.entry, observed or self.observed, self.published)

    @patch('build_observation_preseal.verify_session')
    def test_public_snapshot_must_precede_market_check(self, session):
        with self.assertRaisesRegex(ValueError, 'available by the market cutoff'):
            self.run_window(instant('2026-12-08T22:19:59+08:00'))
        session.assert_not_called()

    @patch('build_observation_preseal.assemble_label')
    @patch('build_observation_preseal.verify_session')
    def test_an_already_visible_formal_label_is_not_a_preseal_result(self, session, assemble):
        session.return_value = dict(status='eligible_inputs', label={'receipt': {'archiveSha256': 'a'*64}})
        result = self.run_window()
        self.assertEqual(result['status'], 'formal_label_already_visible')
        self.assertEqual(result['scheduledLabelArchiveSha256'], 'a'*64)
        self.assertEqual(result['cases'], {})
        assemble.assert_not_called()

    @patch('build_observation_preseal.assemble_label')
    @patch('build_observation_preseal.verify_session')
    def test_a_verified_decision_waits_for_the_full_exchange_calendar(self, session, assemble):
        decision = {'decisionPath': 'reports/decisions/example'}
        session.return_value = dict(status='eligible_inputs', decision=decision,
                                    label={'status': 'calendar_unverified', 'receipt': None})
        result = self.run_window()
        self.assertEqual(result['status'], 'calendar_unverified')
        self.assertEqual(result['decision'], decision)
        self.assertEqual(result['cases'], {})
        assemble.assert_not_called()

    @patch('build_observation_preseal.audit_label_accounting')
    @patch('build_observation_preseal.input_readiness')
    @patch('build_observation_preseal.label_row')
    @patch('build_observation_preseal.decision_row')
    @patch('build_observation_preseal.assemble_label')
    @patch('build_observation_preseal.verify_session')
    def test_missing_final_close_produces_no_preseal_marks(self, session, assemble, decision,
                                                          label, readiness, accounting):
        session.return_value = dict(status='eligible_inputs', label={'receipt': None},
                                    decision={'decisionPath': 'reports/decisions/example'})
        gaps = {'2026-12-09': {'reason': 'price_evidence_not_ready'}}
        assemble.return_value = dict(status='evidence_missing', anchorDay='2026-12-02',
                                     sessions=['2026-12-03','2026-12-04','2026-12-07',
                                               '2026-12-08','2026-12-09'],
                                     notBefore='2026-12-09T16:00:00+08:00', gaps=gaps)
        readiness.return_value = dict(holdingClosesVerified=4, holdingClosesExpected=5)
        result = self.run_window()
        self.assertEqual(result['status'], 'evidence_missing')
        self.assertEqual(result['gaps'], gaps)
        self.assertEqual(result['readiness']['holdingClosesVerified'], 4)
        self.assertEqual(result['cases'], {})
        accounting.assert_not_called()
