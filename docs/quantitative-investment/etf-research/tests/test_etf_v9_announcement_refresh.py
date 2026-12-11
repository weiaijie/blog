"""Exercise original notice responses and the prerequisite for release."""
from hashlib import sha256
from pathlib import Path
from subprocess import CalledProcessError
import tempfile
import unittest
from unittest.mock import patch

from etf_research.policy_events import instant
import verify_etf_v9_announcement_refresh as refresh


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / 'reports/2026-12-12-etf-v9-notice-refresh/snapshot'


class NoticeRefreshTests(unittest.TestCase):
    def test_pre_registration_originals_reproduce_and_cannot_admit(self):
        result = refresh.verify(ROOT, ARCHIVE)
        self.assertEqual(result['state'], 'unchanged')
        self.assertIsNone(result['registration'])
        self.assertFalse(result['postRegistrationNoticeGate'])
        self.assertEqual(len(result['officialCatalogs']), 6)
        self.assertEqual(len(result['documents']), 4)
        with self.assertRaisesRegex(ValueError, 'same completed scheduled register'):
            refresh.check_candidate_binding(result, dict(registration={}))

    def test_production_mode_waits_without_contacting_any_source(self):
        observed = instant('2026-12-11T19:25:16+00:00')
        with (tempfile.TemporaryDirectory() as temporary,
              patch.object(refresh, 'clock', return_value=observed),
              patch.object(refresh, 'capture') as capture):
            destination = Path(temporary) / 'snapshot'
            result = refresh.collect(ROOT, destination)
            self.assertEqual(result['state'], 'awaiting_scheduled_registration')
            self.assertFalse(destination.exists())
            capture.assert_not_called()

    def test_failed_registration_is_not_reported_as_upcoming(self):
        with (tempfile.TemporaryDirectory() as temporary,
              patch.object(refresh, 'source_registration', return_value=(dict(state='failed'), None)),
              patch.object(refresh, 'capture') as capture):
            destination = Path(temporary) / 'snapshot'
            self.assertEqual(refresh.collect(ROOT, destination)['state'], 'scheduled_registration_unavailable')
            self.assertFalse(destination.exists())
            capture.assert_not_called()

    def test_same_url_revision_and_transport_failure_are_distinct(self):
        url = 'https://www.sse.com.cn/example.pdf'
        time = '2026-12-11T19:25:16+00:00'
        first = b'%PDF-old'
        changed = b'%PDF-new'
        previous = {url: sha256(first).hexdigest()}
        request = dict(url=url, effective_url=url, status=200, exit_code=0, error='', bytes=len(changed),
                       sha256=sha256(changed).hexdigest(), requested_at_utc=time)
        result = refresh.review_documents({'document': (request, changed)}, previous)
        self.assertEqual(result[url]['state'], 'changed_body')
        self.assertEqual(result[url]['previousSha256'], previous[url])
        failure = refresh.review_documents({'document': (dict(request, status=503), changed)}, previous)
        self.assertEqual(failure[url]['state'], 'unavailable')

    def test_binding_requires_identical_actual_register(self):
        register = dict(receipt='fake-fixture', manifestSha256='a' * 64, readyAt='2026-12-12T00:15:03+00:00')
        report = dict(marketDay='2026-12-11', registration=register, postRegistrationNoticeGate=True)
        candidate = dict(state='isolated_provider_ready', through='2026-12-11', registration=register,
                         sourceRegisterManifestSha256='a' * 64, candidateManifestSha256='b' * 64)
        self.assertTrue(refresh.check_candidate_binding(report, candidate)['candidateNoticesBound'])
        with self.assertRaisesRegex(ValueError, 'same completed scheduled register'):
            refresh.check_candidate_binding(report, dict(candidate, sourceRegisterManifestSha256='c' * 64))

    def test_preregistration_control_seals_partial_subprocess_error_and_keeps_the_exception(self):
        observed = instant('2026-12-11T19:25:16+00:00')

        def interrupted(_jobs, folder):
            folder.mkdir()
            (folder / 'catalog_510300.body').write_bytes(b'partial official response')
            raise CalledProcessError(12, ['curl', '--output', str(folder / 'catalog_510300.body')])

        with (tempfile.TemporaryDirectory() as temporary,
              patch.object(refresh, 'clock', return_value=observed),
              patch.object(refresh, 'capture', side_effect=interrupted)):
            destination = Path(temporary) / 'snapshot'
            with self.assertRaises(CalledProcessError):
                refresh.collect(ROOT, destination, control=True)
            result = refresh.verify(ROOT, destination)
            self.assertEqual(result['state'], 'capture_failed')
            self.assertEqual(result['failedStage'], 'catalog_capture')
            self.assertEqual(result['errorType'], 'CalledProcessError')
            self.assertIn('./catalogs/catalog_510300.body', result['reason'])
            self.assertNotIn(temporary, result['reason'])
            self.assertEqual(result['retainedFiles'], ['catalogs/catalog_510300.body'])
            self.assertIsNone(result['registration'])
            self.assertFalse(result['postRegistrationNoticeGate'])
            self.assertFalse((destination / 'verification.json').exists())
            (destination / 'catalogs/catalog_510300.body').write_bytes(b'altered')
            with self.assertRaisesRegex(ValueError, 'Bundle hash mismatch'):
                refresh.verify(ROOT, destination)

    def test_synthetic_postregistration_capture_rows_failure_is_sealed_and_blocked(self):
        observed = instant('2026-12-12T00:15:05+00:00')
        register = dict(receipt='fixture-register', manifestSha256='a' * 64, readyAt='2026-12-12T00:15:04+00:00')

        def captured(_jobs, folder):
            folder.mkdir()
            (folder / 'requests.json').write_bytes(b'{truncated')

        with (tempfile.TemporaryDirectory() as temporary,
              patch.object(refresh, 'clock', return_value=observed),
              patch.object(refresh, 'source_registration', return_value=(dict(state='captured'), register)),
              patch.object(refresh, 'capture', side_effect=captured),
              patch.object(refresh, 'capture_rows', side_effect=ValueError('Close request identity or availability differs'))):
            destination = Path(temporary) / 'snapshot'
            with self.assertRaisesRegex(ValueError, 'Close request identity'):
                refresh.collect(ROOT, destination)
            result = refresh.verify(ROOT, destination)
            self.assertEqual(result['failedStage'], 'catalog_verification')
            self.assertEqual(result['registration'], register)
            self.assertEqual(result['retainedFiles'], ['catalogs/requests.json'])
            self.assertFalse(result['postRegistrationNoticeGate'])
            self.assertFalse(result['researchAdmission'])
            self.assertFalse(result['replayVersionPublished'])
            with self.assertRaisesRegex(ValueError, 'same completed scheduled register'):
                refresh.check_candidate_binding(result, dict(registration=register))
