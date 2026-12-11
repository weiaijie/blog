"""Guard the expansion sidecar's date, timer and evidence boundaries."""
from datetime import date, datetime, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_etf_expansion as expansion
from etf_expansion_status import completed_phases
from etf_research.publication import read, verify_bundle


class ExpansionCaptureTests(unittest.TestCase):
    def test_universe_has_twelve_instruments_and_both_market_catalogs(self):
        rows = expansion.fund_universe(ROOT)
        day = date(2026, 12, 10)
        jobs = expansion.close_jobs(rows, day, day)
        self.assertEqual(len(rows), 12)
        self.assertEqual(len(jobs), 48)
        self.assertEqual(len({job['name'] for job in jobs}), len(jobs))
        shenzhen = next(job for job in jobs if job['name'] == 'catalog_159920')
        self.assertIn('column=fund', shenzhen['post'])
        self.assertIn('2026-12-10~2026-12-10', shenzhen['post'])
        self.assertEqual(len(expansion.register_jobs(day, day)), 2)

    def test_register_that_has_not_crossed_utc_is_rejected(self):
        clock = datetime(2026, 12, 10, 16, 59, tzinfo=timezone.utc)
        with TemporaryDirectory() as temp, patch.object(expansion, 'clock', return_value=clock):
            out = Path(temp) / 'capture'
            with self.assertRaisesRegex(ValueError, 'UTC'):
                expansion.collect(ROOT, out, date(2026, 12, 10), 'register')
            self.assertFalse(out.exists())

    def test_holiday_is_skipped_and_malformed_run_is_sealed(self):
        clock = datetime(2026, 12, 11, 1, tzinfo=timezone.utc)
        with TemporaryDirectory() as temp, patch.object(expansion, 'clock', return_value=clock):
            out = Path(temp) / 'capture'
            self.assertEqual(expansion.collect(ROOT, out, date(2026, 12, 6), 'close')['state'], 'exchange_closed')
            self.assertFalse(out.exists())
            with patch.object(expansion, 'capture', side_effect=ValueError('Rejected source')):
                with self.assertRaisesRegex(ValueError, 'Rejected source'):
                    expansion.collect(ROOT, out, date(2026, 12, 10), 'register')
            verify_bundle(out)
            self.assertFalse(read(out / 'failure.json')['researchAdmission'])

    def test_scheduled_registration_maps_to_previous_calendar_day(self):
        activation = datetime(2026, 12, 12, 0, 15, 1, tzinfo=timezone.utc)
        invocation = '1' * 32
        evidence = dict(manager_clock=dict(timer=expansion.TIMER, service=expansion.SERVICE,
                                           invocation_id=invocation, start_limit_interval_usec=300_000_000,
                                           last_trigger_usec=int(activation.timestamp() * 1_000_000)),
                        manager_clock_checked_at=activation.isoformat(), manager_clock_error=None)
        with (patch.object(expansion, 'clock', return_value=activation),
              patch.object(expansion, 'capture_service_clock', return_value=evidence)):
            phase, day, _ = expansion.scheduled_phase(
                {'TRIGGER_UNIT': expansion.TIMER, 'INVOCATION_ID': invocation}, activation,
            )
            self.assertEqual((phase, day), ('register', date(2026, 12, 11)))
        with self.assertRaisesRegex(ValueError, 'expansion timer'):
            expansion.scheduled_phase({}, activation)

    def test_manual_and_failed_attempts_do_not_start_the_run_counter(self):
        observed = datetime(2026, 12, 12, 1, tzinfo=timezone.utc)
        attempts = [
            dict(phase='close', scheduled=True, state='evidence_collected', finishedAt='2026-12-11T09:30:10Z'),
            dict(phase='register', scheduled=False, state='evidence_collected', finishedAt='2026-12-12T00:12:30Z'),
            dict(phase='register', scheduled=True, state='failed', finishedAt='2026-12-12T00:15:10Z'),
        ]
        self.assertEqual(completed_phases(attempts, observed), {'close'})
        attempts.append(dict(phase='register', scheduled=True, state='evidence_collected',
                             finishedAt='2026-12-12T00:15:40Z'))
        self.assertEqual(completed_phases(attempts, observed), {'close', 'register'})
