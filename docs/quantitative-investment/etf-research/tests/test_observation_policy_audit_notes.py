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
        self.assertEqual(before, {'findings': [], 'invalidEvidence': 0, 'sourceFindings': []})
        after = policy_coverage_audit(ROOT, ready)
        self.assertEqual(after['invalidEvidence'], 0)
        self.assertEqual(len(after['findings']), 1)
        note = after['findings'][0]
        self.assertEqual(note['decisionDay'], '2026-12-08')
        self.assertEqual(note['sealedPolicyEventCount'], 0)
        self.assertFalse(note['admittedToFrozenInput'])
        self.assertLess(instant(note['catalogArchivedAt']), instant(note['bodyReceivedAt']))
        self.assertLess(instant(note['bodyReceivedAt']), ready)
        self.assertEqual(after['sourceFindings'], [])

    def test_modified_body_is_reported_as_unverified(self):
        registry = read(ROOT/REGISTRY)
        registry.pop('sourceAudits')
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

    def test_source_gap_appears_at_registration_without_changing_the_old_finding(self):
        item, = read(ROOT/REGISTRY)['sourceAudits']
        registered = instant(item['recordedAt'])
        before = policy_coverage_audit(ROOT, registered-timedelta(microseconds=1))
        self.assertEqual(before['sourceFindings'], [])
        after = policy_coverage_audit(ROOT, registered)
        self.assertEqual(after['findings'], before['findings'])
        self.assertEqual(after['invalidEvidence'], 0)
        note, = after['sourceFindings']
        self.assertEqual(note['title'], item['title'])
        self.assertEqual(note['status'], 'verified_source_coverage_gap')
        self.assertFalse(note['admittedToFrozenInput'])
        self.assertEqual(note['publishedAt'], '2026-12-07T16:59:00+08:00')
        self.assertEqual(note['bodyReceivedAt'], '2026-12-09T10:40:04.321936+00:00')
        self.assertEqual(note['recordedAt'], item['recordedAt'])
        self.assertEqual(note['effectiveOn'], '2027-01-01')
        self.assertEqual(note['sourceDirectoryUrls'], [
            'https://tfs.mof.gov.cn/caizhengbuling/',
            'https://www.mof.gov.cn/gkml/bulinggonggao/czbl/index.htm',
        ])
        self.assertIn(item['publishedCommit'], note['evidenceUrl'])

    def test_source_gap_rejects_changed_report_and_either_snapshot(self):
        registry = read(ROOT/REGISTRY)
        registry['audits'] = []
        item, = registry['sourceAudits']
        registered = instant(item['recordedAt'])
        primary = Path('data/snapshots')/item['sourceSnapshot']
        directories = Path('data/snapshots')/item['directorySnapshot']
        report = Path(item['bundle'])
        with TemporaryDirectory() as directory:
            project = Path(directory)
            (project/REGISTRY).parent.mkdir()
            (project/REGISTRY).write_bytes(encoded(registry))
            for folder in (primary, directories, report):
                copytree(ROOT/folder, project/folder)
            self.assertEqual(len(policy_coverage_audit(project, registered)['sourceFindings']), 1)
            for path in (report/'verification.json', primary/'mof_order_117.body', directories/'requests.json'):
                with self.subTest(path=path):
                    captured = (project/path).read_bytes()
                    (project/path).write_bytes(captured + b' ')
                    result = policy_coverage_audit(project, registered)
                    self.assertEqual(result, {'findings': [], 'invalidEvidence': 1, 'sourceFindings': []})
                    (project/path).write_bytes(captured)

    def test_csrc_supplements_keep_the_notice_clock_and_draft_status(self):
        item, = read(ROOT/REGISTRY)['csrcSourceAudits']
        registered = instant(item['recordedAt'])
        before = policy_coverage_audit(ROOT, registered-timedelta(microseconds=1))
        after = policy_coverage_audit(ROOT, registered)
        self.assertEqual(before['findings'], after['findings'])
        self.assertEqual(len(before['sourceFindings']), 1)
        self.assertEqual(before['sourceFindings'], after['sourceFindings'][:1])
        self.assertEqual(after['invalidEvidence'], 0)
        progress, insider, nonpublic = after['sourceFindings'][1:]
        self.assertEqual(progress['classification'], 'related_progress')
        self.assertEqual(progress['publishedAt'], '2026-12-06T18:27:39+08:00')
        self.assertNotIn('feedbackDeadline', progress)
        for note, suffix, published in (
                (insider, 'c7675133/content.shtml', '2026-12-04T17:25:24+08:00'),
                (nonpublic, 'c7675016/content.shtml', '2026-12-04T17:26:14+08:00')):
            with self.subTest(suffix=suffix):
                self.assertTrue(note['sourceUrl'].endswith(suffix))
                self.assertEqual(note['publishedAt'], published)
                self.assertEqual(note['classification'], 'public_consultation')
                self.assertEqual(note['feedbackDeadline'], '2027-01-04')
        self.assertTrue(all(not note['admittedToFrozenInput'] and note['effectiveOn'] is None
                            for note in (progress, insider, nonpublic)))

    def test_csrc_supplement_fails_closed_when_a_draft_changes(self):
        registry = read(ROOT/REGISTRY)
        registry['audits'] = []
        registry['sourceAudits'] = []
        item, = registry['csrcSourceAudits']
        registered = instant(item['recordedAt'])
        snapshot = Path('data/snapshots')/item['sourceSnapshot']
        report = Path(item['bundle'])
        with TemporaryDirectory() as directory:
            project = Path(directory)
            (project/REGISTRY).parent.mkdir()
            (project/REGISTRY).write_bytes(encoded(registry))
            for folder in (snapshot, report):
                copytree(ROOT/folder, project/folder)
            self.assertEqual(len(policy_coverage_audit(project, registered)['sourceFindings']), 3)
            draft = project/snapshot/'insider_draft.body'
            draft.write_bytes(draft.read_bytes()+b' ')
            self.assertEqual(policy_coverage_audit(project, registered),
                             {'findings': [], 'invalidEvidence': 1, 'sourceFindings': []})
