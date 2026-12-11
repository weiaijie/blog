"""Guard the expansion sidecar's date, timer and evidence boundaries."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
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
from verify_etf_expansion_close import verify_registration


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

    def test_stale_http_200_retries_same_provider_and_pins_volume_and_catalog(self):
        target = date(2026, 12, 11)
        previous = target - timedelta(days=1)
        rows = [dict(code='511010', exchange='sh')]
        sent = []

        def reply(jobs, folder):
            sent.append(jobs)
            folder.mkdir()
            records = []
            for job in jobs:
                name = job['name']
                if name.startswith('official'):
                    body = json.dumps(dict(code='511010', begin=0, end=1, total=1,
                                           kline=[[20261211, '1.1', '1.2', '1.0', '1.1', 1000, '1100']]))
                elif name.startswith('sina'):
                    body = 'v=(' + json.dumps([dict(day=str(target), open='1.1', high='1.2',
                                                   low='1.0', close='1.1', volume='1000')]) + ');'
                elif name.startswith('sohu'):
                    day = previous if name == 'sohu_511010' else target
                    values = [str(day), '1.1', '1.1', '0', '0', '1.0', '1.2', '10', '0.11']
                    body = json.dumps([dict(code='cn_511010', status=0, hq=[values])])
                else:
                    body = json.dumps(dict(sqlId='COMMON_PL_JJXX_JJGG_NEW_L', isPagination='true',
                                           actionErrors=[], fieldErrors={}, result=[],
                                           pageHelp=dict(pageNo=1, pageCount=0, pageSize=1000, total=0, data=[])))
                content = body.encode('utf-8')
                (folder / (name+'.body')).write_bytes(content)
                records.append(dict(job, status=200, exit_code=0, error='', effective_url=job['url'],
                                    requested_at_utc='2026-12-11T09:30:01Z', bytes=len(content),
                                    sha256=sha256(content).hexdigest()))
            (folder/'requests.json').write_text(json.dumps(records),encoding='utf-8')

        with TemporaryDirectory() as temp, patch.object(expansion, 'capture', side_effect=reply):
            result = expansion.collect_responses(Path(temp), rows, target, 'close', previous, target, True)
        assert len(sent) == 2
        self.assertTrue(any(job['name']=='sohu_511010_20261101' for job in sent[1]))
        self.assertTrue(all('q.stock.sohu.com' in job['url'] for job in sent[1]))
        check = result['checks']['511010']
        self.assertTrue(check['marketEvidenceReady'])
        self.assertEqual(check['volume'], dict(status='confirmed', shares=1000, tradedAmountCny='1100'))
        self.assertEqual(check['catalog']['count'], 0)
        self.assertEqual(check['quoteChecks']['sohu'][0]['state'], 'missing_target_day')
        self.assertEqual(check['quoteChecks']['sohu'][0]['latestDay'], str(previous))
        self.assertFalse(result['researchAdmission'])

    def test_volume_mismatch_blocks_using_exact_registered_gate(self):
        target = date(2025, 4, 7)
        bar = expansion.RawBar(target, *[expansion.Decimal('1.272')]*4)
        quotes = dict(official=bar, sina=bar)
        official = dict(code='513100',total=1,kline=[[20250407, '1.272','1.272','1.272','1.272',
                                                    372858700,474276266]])
        sina = 'v=([{"day":"2025-04-07","volume":"372858700"}]);'
        result = expansion.volume_result('513100',target,quotes,
                                         dict(official=json.dumps(official).encode(),sina=sina.encode()))
        self.assertEqual(result['status'], 'blocked')
        self.assertIn('range conflict', result['reason'])

    def test_registration_archive_reproduces_and_manual_probe_stays_outside_clock(self):
        snapshot = ROOT/'data/snapshots/etf-expansion-2026-12-10-register-20261211T071354Z-a6f72a52'
        result = verify_registration(ROOT, snapshot)
        self.assertEqual(result['day'], '2026-12-10')
        self.assertEqual(result['sourceRequests'], 2)
        self.assertEqual(len(result['coveredFundIntervals']), 12)
        self.assertFalse(result['researchAdmission'])
        self.assertFalse(result['scheduled'])
        with self.assertRaisesRegex(ValueError, 'scope or clock'):
            verify_registration(ROOT, snapshot, require_scheduled=True)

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
