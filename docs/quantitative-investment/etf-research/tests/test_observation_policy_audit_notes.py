from datetime import timedelta
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from observation_policy_audit_notes import REGISTRY, policy_coverage_audit
from etf_research.policy_events import instant
from etf_research.publication import encoded, read


class PolicyCoverageAuditTests(unittest.TestCase):
    def test_note_appears_at_registration_and_preserves_the_frozen_zero(self):
        registration = read(ROOT/REGISTRY)['audits'][0]
        ready = instant(registration['recordedAt'])
        before = policy_coverage_audit(ROOT, ready-timedelta(microseconds=1))
        self.assertEqual(before, {'findings': [], 'invalidEvidence': 0})
        after = policy_coverage_audit(ROOT, ready)
        self.assertEqual(after['invalidEvidence'], 0)
        self.assertEqual(len(after['findings']), 1)
        note = after['findings'][0]
        self.assertEqual(note['decisionDay'], '2026-12-08')
        self.assertEqual(note['sealedPolicyEventCount'], 0)
        self.assertFalse(note['admittedToFrozenInput'])
        self.assertLess(instant(note['catalogArchivedAt']), instant(note['bodyReceivedAt']))
        self.assertLess(instant(note['bodyReceivedAt']), ready)

    def test_modified_body_is_reported_as_unverified(self):
        registry = read(ROOT/REGISTRY)
        item = registry['audits'][0]
        with TemporaryDirectory() as directory:
            project = Path(directory)
            (project/REGISTRY).parent.mkdir()
            (project/REGISTRY).write_bytes(encoded(registry))
            bundle = project/item['bundle']
            copytree(ROOT/item['bundle'], bundle)
            (bundle/'gov-cn.body').write_bytes(b'altered')
            result = policy_coverage_audit(project, instant(item['recordedAt']))
            self.assertEqual(result, {'findings': [], 'invalidEvidence': 1})
