"""Exercise publication time, session scope and production proof for replay releases."""
from datetime import timedelta
from pathlib import Path
import json
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import etf_expansion_release as release
from etf_expansion_release import (
    API_VERSIONS, DEC11, PRODUCTION_BASE, REGISTRY, RUNTIME_RELEASE_DIGEST, digest, evidence_hash,
    published_admission,
)
from etf_research.exchange_calendar import BASE_PATH
from etf_research.policy_events import instant

V7 = ROOT / 'reports/2026-12-11-expansion-release-registry/live-v7/receipt.json'


class ExpansionReleaseTests(unittest.TestCase):
    def test_live_v7_record_only_marks_its_eight_new_dates_after_actual_readback(self):
        recorded = json.loads(V7.read_bytes())
        at = instant(recorded['observedAt'])
        before = at - timedelta(microseconds=1)
        for day in recorded['addedSessions']:
            self.assertIsNone(published_admission(ROOT, day, before))
            actual = published_admission(ROOT, day, at)
            self.assertEqual(actual['profile'], 'verified-2026-12-09')
            self.assertEqual(actual['fundCodes'], ['159920', '510300', '511010', '513500'])
        for day in ('2026-11-27', '2026-12-06', '2026-12-11'):
            self.assertIsNone(published_admission(ROOT, day, at))
        old = published_admission(ROOT, '2026-12-10', before)
        self.assertEqual(old['profile'], 'verified-2026-12-10')
        self.assertEqual(old, published_admission(ROOT, '2026-12-10', at))
        self.assertNotIn(RUNTIME_RELEASE_DIGEST, old)

    def test_v9_capture_rejects_replacement_manifest_and_keeps_the_matching_digest(self):
        expected = 'a' * 64
        funds = ['159920', '510300', '511010', '513500']
        report = dict(through='2026-12-11', priorThrough='2026-12-10', addedSessions=['2026-12-11'],
                      unchangedOverlap={code: {} for code in funds}, researchAdmission=True,
                      replayVersionPublished=True, runtimeReleaseManifestSha256=expected)
        endpoint = '/api/v9/backtest/options'
        options = dict(dataVersion=DEC11, last=report['through'], symbols=funds, evidence=report)
        with (TemporaryDirectory() as directory, patch.dict(API_VERSIONS, {DEC11:'v9'}),
              patch.object(release, 'build_opener') as opener,
              patch.object(release, 'datetime') as clock):
            clock.now.return_value = instant('2026-12-12T01:00:00+00:00')
            folder = Path(directory)
            admission, output = folder / 'admission.json', folder / 'readback'
            admission.write_text(json.dumps(report), encoding='utf-8')
            response = opener.return_value.open.return_value.__enter__.return_value
            response.geturl.return_value = PRODUCTION_BASE + endpoint
            response.status = 200
            for value in (None, 'A' * 64, 'b' * 64):
                with self.subTest(options_manifest=value):
                    response.read.return_value = json.dumps(dict(
                        options, evidence=dict(report, runtimeReleaseManifestSha256=value))).encode()
                    with self.assertRaisesRegex(ValueError, 'Live v9 options identify a different runtime'):
                        release.capture(DEC11, admission, output)
                    self.assertFalse(output.exists())
            response.read.return_value = json.dumps(options).encode()
            without_digest = {key: value for key, value in report.items() if key != RUNTIME_RELEASE_DIGEST}
            admission.write_text(json.dumps(without_digest), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'admission requires the verified runtime'):
                release.capture(DEC11, admission, output)
            self.assertFalse(output.exists())
            admission.write_text(json.dumps(report), encoding='utf-8')
            receipt = release.capture(DEC11, admission, output)
            self.assertEqual(receipt[RUNTIME_RELEASE_DIGEST], expected)
            self.assertEqual(json.loads((output / 'receipt.json').read_bytes())[RUNTIME_RELEASE_DIGEST], expected)
            self.assertEqual((output / 'response.body').read_bytes(), response.read.return_value)

    def fixture(self, root, *, days=None, candidate=False, source=PRODUCTION_BASE, symbols=None):
        folder = root / 'reports/test-release'
        folder.mkdir(parents=True, exist_ok=True)
        dates = days or ['2026-12-14', '2026-12-15']
        profile, through = 'verified-2026-12-15', '2026-12-15'
        observed = '2026-12-15T12:00:01+00:00'
        funds = ['159920', '510300', '511010', '513500']
        report = dict(through=through, priorThrough='2026-12-11', addedSessions=dates,
                      unchangedOverlap={fund: {} for fund in funds},
                      researchAdmission=not candidate, replayVersionPublished=not candidate)
        options = dict(dataVersion=profile, last=through, symbols=symbols or funds, evidence=report)
        body = json.dumps(options).encode()
        metadata = dict(source='/api/v9/backtest/options', productionBase=source, observedAt=observed,
                        httpStatus=200, profile=profile, through=through, addedSessions=dates,
                        fundCodes=funds, bodySha256=digest(body), evidenceSha256=evidence_hash(report))
        report_blob, receipt_blob = json.dumps(report).encode(), json.dumps(metadata).encode()
        (folder / 'admission.json').write_bytes(report_blob)
        (folder / 'receipt.json').write_bytes(receipt_blob)
        (folder / 'response.body').write_bytes(body)
        entry = dict(profile=profile, observedAt=observed, addedSessions=dates,
                     admissionFile='reports/test-release/admission.json', admissionSha256=digest(report_blob),
                     readbackFile='reports/test-release/receipt.json', readbackSha256=digest(receipt_blob),
                     responseFile='reports/test-release/response.body')
        calendar = root / BASE_PATH
        calendar.parent.mkdir(parents=True, exist_ok=True)
        copyfile(ROOT / BASE_PATH, calendar)
        registry = root / REGISTRY
        registry.parent.mkdir(parents=True, exist_ok=True)
        registry.write_text(json.dumps(dict(schemaVersion=1, releases=[entry])), encoding='utf-8')
        return folder, entry, instant(observed)

    def test_version_fixture_checks_the_retained_response_and_rejects_overlap(self):
        with TemporaryDirectory() as directory, patch.dict(API_VERSIONS, {'verified-2026-12-15':'v9'}):
            root = Path(directory)
            folder, entry, when = self.fixture(root)
            self.assertIsNone(published_admission(root, '2026-12-14', when-timedelta(microseconds=1)))
            self.assertEqual(published_admission(root, '2026-12-14', when)['profile'], entry['profile'])
            (folder / 'response.body').write_bytes(b'different bytes')
            with self.assertRaisesRegex(ValueError, 'evidence digest differs'):
                published_admission(root, '2026-12-14', when)
            repeated = dict(entry, observedAt='2026-12-15T12:01:01+00:00')
            (root / REGISTRY).write_text(json.dumps(dict(schemaVersion=1,releases=[entry,repeated])),encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'sessions overlap'):
                published_admission(root, '2026-12-14', when)

    def test_version_fixture_rejects_candidate_wrong_origin_calendar_and_symbols(self):
        cases = (
            ({'candidate':True}, 'candidate report'),
            ({'source':'http://localhost:18766'}, 'production workbench'),
            ({'days':['2026-12-13','2026-12-14','2026-12-15']}, 'exchange calendar'),
            ({'symbols':['510300']}, 'Live ETF options'),
        )
        with TemporaryDirectory() as directory, patch.dict(API_VERSIONS, {'verified-2026-12-15':'v9'}):
            root = Path(directory)
            for options, message in cases:
                with self.subTest(case=message):
                    _, _, when = self.fixture(root, **options)
                    with self.assertRaisesRegex(ValueError, message):
                        published_admission(root, '2026-12-14', when)
