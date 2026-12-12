"""Exercise all six ETF review slots with isolated, explicitly synthetic receipts."""
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from shutil import copyfile, copytree
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_etf_expansion as collector
import etf_expansion_api as api
from etf_expansion_capture_fragments import write_fragment
from etf_expansion_day import NOTICE_REVIEW, PRICE_CLOSE, PRICE_REPORTS
from etf_expansion_review import HOLDINGS_FILE, build_review, research_evidence, review_folder, seal_ready_reviews, verify_review
from etf_expansion_status import status
from etf_research.admission import sessions_between
from etf_research.exchange_calendar import BASE_PATH, calendar_at
from etf_research.policy_events import TZ
from etf_research.publication import create, read, seal, verify_bundle
from interactive_backtest import InputError
from prepare_etf_expansion_receipts import prepare, prepare_review, verify_package
from verify_etf_expansion_run import audit_run, compare_archives

CALENDAR = calendar_at(ROOT, datetime(2026, 12, 11, 8, tzinfo=timezone.utc))
REFERENCE = dict(comparisonSha256='reference-fixture', pairedCases=4, holdingsFunds=12, indexesVerified=1)


class ExpansionReviewTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in (BASE_PATH, 'config/etf_expansion.json'):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            copyfile(ROOT / name, path)
        # These synthetic sessions have no published historical admissions.
        create(self.root / 'config/etf_expansion_releases.json', dict(schemaVersion=1, releases=[]))
        self.mock_reference = patch('etf_expansion_review.research_evidence', return_value=REFERENCE)
        self.mock_reference.start()
        self.addCleanup(self.mock_reference.stop)
        self.days = sessions_between(CALENDAR.ranges, date(2026, 10, 19), date(2026, 12, 10))[:30]
        self.codes = [entry['code'] for entry in collector.fund_universe(self.root)]

    def timer_evidence(self, trigger):
        clock = dict(timer=collector.TIMER, service=collector.SERVICE, invocation_id='a' * 32,
                     start_limit_interval_usec=300_000_000,
                     last_trigger_usec=int(trigger.timestamp() * 1_000_000))
        return dict(manager_clock=clock, manager_clock_checked_at=trigger.isoformat(), manager_clock_error=None)

    def receipt(self, day, phase, *, manual=False, failed=False, partial=False, wait=5, suffix='fixture'):
        nominal = datetime.combine(day + timedelta(days=phase == 'register'), collector.SLOTS[phase], TZ)
        trigger = nominal + timedelta(seconds=1)
        started = trigger + timedelta(seconds=1)
        evidence = self.timer_evidence(trigger)
        finished = started + timedelta(seconds=wait)
        folder = self.root / 'data/snapshots' / f'etf-expansion-{day}-{phase}-{suffix}'
        create(folder / 'started.json', dict(day=day.isoformat(), phase=phase, startedAt=started.isoformat(),
                                             timerEvidence=None if manual else evidence))
        def request(name, good=True):
            return dict(name=name, status=200 if good else 503, url='https://fixture.invalid',
                        effective_url='https://fixture.invalid', exit_code=0, error=None, bytes=1)

        create(folder / 'primary/requests.json', [request('primary', not (partial or failed))])
        if partial:
            create(folder / 'retries/requests.json', [request('retry', False)])
        if failed:
            create(folder / 'failure.json', dict(failedAt=finished.isoformat(), reason='fixture transport failure'))
        else:
            checks = (dict(allRecords=0, spRecords=0) if phase == 'register' else
                      {code: dict(threeSourceOhlc=not partial or code != '513100', catalogTransport=True,
                                  volume={'status':'confirmed'}, catalog={'status':'complete'},
                                  marketEvidenceReady=not partial or code != '513100')
                       for code in self.codes})
            create(folder / 'result.json', dict(day=day.isoformat(), phase=phase, state='evidence_collected',
                                                 readyAt=finished.isoformat(), checks=checks, researchAdmission=False,
                                                 tryCount=2 if partial else 1,
                                                 failedAttempts=['primary', 'retry'] if partial else []))
        seal(folder)
        return folder, finished

    def test_only_first_confirmed_pair_starts_and_fifth_registration_controls_seal(self):
        self.receipt(self.days[0], 'close')
        self.receipt(self.days[0], 'register', manual=True)
        for day in self.days[1:6]:
            self.receipt(day, 'close', partial=day == self.days[2])
            if day != self.days[5]:
                self.receipt(day, 'register')
        due = datetime.combine(self.days[5] + timedelta(days=1), collector.SLOTS['register'], TZ)
        overview = status(self.root, due - timedelta(minutes=1))
        self.assertEqual(overview['firstScheduledDay'], self.days[1].isoformat())
        self.assertEqual(overview['weeklyPeriods'][0]['reviewStatus']['state'], 'awaiting_register')
        self.assertEqual(seal_ready_reviews(self.root, due + timedelta(minutes=2)), [])
        self.assertFalse(review_folder(self.root, 1).exists())

        _, finished = self.receipt(self.days[5], 'register')
        sealed = finished + timedelta(seconds=4)
        result = seal_ready_reviews(self.root, finished, clock=lambda: sealed)
        self.assertEqual(len(result), 1)
        self.assertEqual(status(self.root, finished)['weeklyPeriods'][0]['reviewStatus']['state'], 'awaiting_seal')
        detail = api.answer('review', 'period=1', self.root, sealed)
        self.assertEqual(detail['state'], 'sealed')
        self.assertEqual(detail['report']['counts']['scheduledPairs'], 5)
        self.assertEqual(detail['report']['counts']['completeMarketSessions'], 4)
        self.assertEqual(detail['report']['counts']['failedRequests'], 2)
        self.assertEqual(detail['report']['counts']['retryRequests'], 1)
        self.assertEqual(detail['report']['counts']['admittedSessions'], 0)
        self.assertEqual(detail['report']['counts']['completePriceSessions'], 4)
        self.assertEqual(detail['report']['counts']['unknownAdmissionSessions'], 4)
        self.assertEqual(detail['report']['counts']['blockedAdmissionSessions'], 1)
        self.assertIn(self.days[2].isoformat(), next(fund for fund in detail['report']['funds']
                                                    if fund['code'] == '513100')['missingQuoteDays'])
        self.assertEqual(seal_ready_reviews(self.root, sealed), [])
        self.assertEqual(verify_review(self.root, 1, sealed)['reportSha256'], detail['reportSha256'])

    def test_scheduled_registration_failure_seals_review_and_propagates(self):
        for i, day in enumerate(self.days[:5]):
            self.receipt(day, 'close')
            if i < 4:
                self.receipt(day, 'register')
        day = self.days[4]
        due = datetime.combine(day + timedelta(days=1), collector.SLOTS['register'], TZ)
        trigger = due + timedelta(seconds=1)
        observed = trigger + timedelta(seconds=1)
        failure = ValueError('fixture registration failed')
        with (patch.object(collector, 'ROOT', self.root),
              patch.object(sys, 'argv', ['collect_etf_expansion.py']),
              patch.object(collector, 'clock', return_value=observed),
              patch.object(collector, 'scheduled_phase', return_value=('register', day, self.timer_evidence(trigger))),
              patch.object(collector, 'capture', side_effect=failure),
              patch('etf_expansion_review.seal_ready_reviews',
                    side_effect=lambda root, cutoff: seal_ready_reviews(root, cutoff, clock=lambda: observed)),
              self.assertRaises(ValueError) as raised):
            collector.main()
        self.assertIs(raised.exception, failure)
        report = read(review_folder(self.root, 1) / 'review.json')
        last = report['days'][-1]
        self.assertEqual(last['phases']['register']['state'], 'failed')
        self.assertEqual(report['counts']['scheduledPairs'], 4)
        receipt, = [item for item in last['attempts'] if item['phase'] == 'register']
        self.assertTrue(receipt['scheduled'])
        self.assertEqual(receipt['error'], str(failure))
        self.assertTrue(verify_review(self.root, 1, observed)['verified'])

    def test_pre_capture_failure_respects_grace_period_and_manual_run_never_seals(self):
        for i, day in enumerate(self.days[:5]):
            self.receipt(day, 'close')
            if i < 4:
                self.receipt(day, 'register')
        day = self.days[4]
        due = datetime.combine(day + timedelta(days=1), collector.SLOTS['register'], TZ)
        error = ValueError('fixture failure before any receipt')
        for observed, expected in ((due + timedelta(seconds=3), False), (due + timedelta(days=1, seconds=3), True)):
            target = observed.date() - timedelta(days=1)
            with (
                self.subTest(observed=observed),
                patch.object(collector, 'ROOT', self.root),
                patch.object(sys, 'argv', ['collect_etf_expansion.py']),
                patch.object(collector, 'clock', return_value=observed),
                patch.object(collector, 'scheduled_phase', return_value=('register', target, self.timer_evidence(observed))),
                patch.object(collector, 'collect', side_effect=error),
                patch('etf_expansion_review.seal_ready_reviews',
                      side_effect=lambda root, cutoff: seal_ready_reviews(root, cutoff, clock=lambda: observed)),
                self.assertRaises(ValueError) as raised,
            ):
                collector.main()
            self.assertIs(raised.exception, error)
            self.assertEqual(review_folder(self.root, 1).is_dir(), expected)
        report = read(review_folder(self.root, 1) / 'review.json')
        self.assertEqual(report['days'][-1]['phases']['register']['state'], 'not_captured')

        with (patch.object(collector, 'ROOT', self.root),
              patch.object(sys, 'argv', ['collect_etf_expansion.py', '--day', str(day), '--phase', 'register']),
              patch.object(collector, 'collect', side_effect=error),
              patch.object(collector, 'publish_ready_reviews') as publish,
              self.assertRaises(ValueError)):
            collector.main()
        publish.assert_not_called()

    def test_review_exception_does_not_replace_original_collection_failure(self):
        day = self.days[0]
        observed = datetime.combine(day + timedelta(days=1), collector.SLOTS['register'], TZ)
        error = ValueError('fixture collection failure')
        with (patch.object(collector, 'ROOT', self.root),
              patch.object(sys, 'argv', ['collect_etf_expansion.py']),
              patch.object(collector, 'clock', return_value=observed),
              patch.object(collector, 'scheduled_phase', return_value=('register', day, self.timer_evidence(observed))),
              patch.object(collector, 'collect', side_effect=error),
              patch.object(collector, 'publish_ready_reviews', side_effect=OSError('fixture review failure')),
              self.assertLogs('collect_etf_expansion', 'ERROR') as logged,
              self.assertRaises(ValueError) as raised):
            collector.main()
        self.assertIs(raised.exception, error)
        self.assertIn('fixture review failure', logged.output[0])

    def test_review_retains_earlier_price_supplements_and_verifies_legacy_schema(self):
        close = Path('data/snapshots') / PRICE_CLOSE
        copytree(ROOT / close, self.root / close)
        for name in (NOTICE_REVIEW, *(report[1] for report in PRICE_REPORTS)):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            copyfile(ROOT / name, target)
        days = sessions_between(CALENDAR.ranges, date(2026, 12, 11), date(2026, 12, 17))
        self.assertEqual(len(days), 5)
        self.receipt(days[0], 'register', manual=True)
        checked_time = datetime(2026, 12, 12, 8, 16, tzinfo=TZ)
        self.assertEqual(status(self.root, checked_time)['scheduledPairs'], 0)
        for day in days:
            self.receipt(day, 'register', suffix='confirmed-fixture')
            if day != days[0]:
                self.receipt(day, 'close')
        observed = datetime(2026, 12, 18, 9, 0, tzinfo=TZ)
        view = status(self.root, observed)
        self.assertEqual(view['scheduledPairs'], 5)
        self.assertEqual(view['latestScheduledSession']['day'], '2026-12-17')
        report = build_review(self.root, view, 1, 5)
        first = report['days'][0]['evidence']
        self.assertEqual((first['scheduledPrices'], first['reconciledPrices']), (7, 12))
        self.assertEqual(first, api.answer('day', 'day=2026-12-11', self.root, observed)['evidence'])
        self.assertEqual(report['counts']['completePriceSessions'], 5)
        self.assertEqual(report['counts']['completeMarketSessions'], 4)
        self.assertEqual(report['counts']['admittedSessions'], 0)
        self.assertEqual(first['funds']['513500']['registration'], 'unknown')
        legacy = build_review(self.root, view, 1, 5, version=1)
        self.assertIsNone(legacy['counts']['admittedSessions'])
        self.assertNotIn('evidence', legacy['days'][0])
        folder = review_folder(self.root, 1)
        create(folder / 'review.json', legacy)
        create(folder / 'seal.json', dict(sealedAt=observed.isoformat()))
        seal(folder)
        self.assertTrue(verify_review(self.root, 1, observed)['verified'])

    def test_first_actual_close_is_visible_before_it_counts_as_a_paired_day(self):
        take = self.days[0]
        _, ready = self.receipt(take, 'close', partial=True)
        view = status(self.root, ready + timedelta(seconds=1))
        self.assertEqual(view['scheduledPairs'], 0)
        self.assertIsNone(view['firstScheduledDay'])
        self.assertEqual(view['weeklyPeriods'], [])
        stage = view['latestScheduledSession']
        self.assertEqual(stage['day'], str(take))
        self.assertEqual(stage['phases']['close']['coverage'], 'partial')
        self.assertEqual(stage['phases']['register']['state'], 'upcoming')
        self.assertFalse(stage['closeChecks']['513100']['marketEvidenceReady'])

    def test_calendar_preview_uses_only_verified_days_and_keeps_actual_once_confirmed(self):
        take = date(2026, 12, 11)
        _, ready = self.receipt(take, 'close')
        preview = status(self.root, ready)
        plan = preview['calendarPlan']
        self.assertEqual((plan['basis'], plan['startDay'], plan['verifiedThrough']),
                         ('awaiting_registration', '2026-12-11', '2026-12-31'))
        self.assertEqual(len(plan['plannedSessions']), 15)
        self.assertEqual(plan['awaitingCalendarDays'], 15)
        self.assertEqual(plan['plannedSessions'][-1], '2026-12-31')
        self.assertEqual(
            [(row['endDay'], row['registerDueAt']) for row in plan['reviewTargets']],
            [
                ('2026-12-17', '2026-12-18T08:15:00+08:00'),
                ('2026-12-24', '2026-12-25T08:15:00+08:00'),
                ('2026-12-31', '2027-01-01T08:15:00+08:00'),
                (None, None), (None, None), (None, None),
            ],
        )
        self.assertEqual((preview['tradingDaysInWindow'], preview['scheduledPairs']), (0, 0))
        self.assertEqual(preview['weeklyPeriods'], [])

        _, registered = self.receipt(take, 'register')
        confirmed = status(self.root, registered)
        self.assertEqual(confirmed['calendarPlan'], dict(plan, basis='confirmed'))
        self.assertEqual((confirmed['tradingDaysInWindow'], confirmed['scheduledPairs']), (1, 1))

        # An independently adopted year extends the schedule, without supplying collection receipts.
        ranges = dict(CALENDAR.ranges, **{'2027': (('01-01', '01-03'),)})
        with patch('etf_expansion_status.calendar_at',
                   return_value=SimpleNamespace(ranges=ranges, digest='verified-calendar-fixture')):
            expanded = status(self.root, registered)
        full = expanded['calendarPlan']
        self.assertEqual((len(full['plannedSessions']), full['awaitingCalendarDays']), (30, 0))
        self.assertEqual(full['plannedSessions'][15], '2027-01-04')
        self.assertEqual((expanded['tradingDaysInWindow'], expanded['scheduledPairs']), (1, 1))

    def test_failed_registration_does_not_assign_a_provisional_calendar_start(self):
        take = date(2026, 12, 11)
        self.receipt(take, 'close')
        _, failed = self.receipt(take, 'register', failed=True)
        result = status(self.root, failed)
        plan = result['calendarPlan']
        self.assertEqual(plan['basis'], 'not_started')
        self.assertIsNone(plan['startDay'])
        self.assertIsNone(plan['awaitingCalendarDays'])
        self.assertEqual(plan['plannedSessions'], [])
        self.assertEqual(len(plan['reviewTargets']), 6)
        self.assertEqual(result['scheduledPairs'], 0)

    def test_date_package_replays_actual_stage_and_remains_partial_before_registration(self):
        day = self.days[0]
        source, ready = self.receipt(day, 'close')
        with TemporaryDirectory() as output, patch('prepare_etf_expansion_receipts.verify_close',
                                                  return_value={'scheduled':True}) as replay:
            package = Path(output)/'publication'
            waiting = prepare(self.root, package, day, ready, require_pair=True)
            self.assertEqual(waiting['status'], 'awaiting_receipts')
            self.assertFalse(package.exists())
            proof = prepare(self.root, package, day, ready)
            self.assertEqual(proof['status'], 'prepared')
            self.assertFalse(proof['completeScheduledPair'])
            self.assertEqual(proof['scheduledAttempts'], 1)
            self.assertTrue((package/'preparation.json').is_file())
            verify_bundle(package/'project'/source.relative_to(self.root))
            self.assertEqual(replay.call_count, 2)
            with self.assertRaisesRegex(ValueError, 'new directory'):
                prepare(self.root, package, day, ready)

    def test_daily_restore_keeps_failed_and_pending_attempts_at_the_original_cutoff(self):
        day = self.days[0]
        self.receipt(day, 'close', partial=True)
        failed, _ = self.receipt(day, 'close', manual=True, failed=True, suffix='failed-manual')
        pending, later = self.receipt(day, 'register', wait=900)
        cutoff = later - timedelta(seconds=890)
        with TemporaryDirectory() as output, patch('prepare_etf_expansion_receipts.verify_close',
                                                  return_value={'scheduled':True}):
            package = Path(output)/'prepared'
            proof = prepare(self.root, package, day, cutoff)
            self.assertEqual(proof['manualAttempts'], 1)
            self.assertEqual(proof['startedOnlyAttempts'], 1)
            self.assertEqual(proof['phases']['register']['state'], 'awaiting_receipt')
            self.assertEqual(proof['marketEvidence']['scheduledPrices'], 11)
            self.assertTrue((package/'project'/failed.relative_to(self.root)/'failure.json').is_file())
            self.assertEqual([file.name for file in (package/'project'/pending.relative_to(self.root)).iterdir()],
                             ['started.json'])
            restored = Path(output)/'restored'
            copytree(package/'project', restored)
            for name in proof['baselineFileSha256']:
                target = restored/name
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(self.root/name, target)
            copytree(pending, restored/pending.relative_to(self.root), dirs_exist_ok=True)
            rebuilt = verify_package(restored, package, later)
            self.assertEqual(rebuilt['baselineStatus'], 'files_verified')
            self.assertEqual(rebuilt['marketEvidence'], proof['marketEvidence'])
            self.assertFalse(rebuilt['completeScheduledPair'])
            with self.assertRaisesRegex(ValueError, 'lacks its scheduled close and registration pair'):
                verify_package(restored, package, later, require_pair=True)
            registry = restored/'config/etf_expansion_releases.json'
            registry.write_bytes(registry.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'daily baseline'):
                verify_package(restored, package, later)

    def test_strict_daily_restore_requires_the_original_two_scheduled_receipts(self):
        day = self.days[0]
        close, _ = self.receipt(day, 'close')
        manual, before = self.receipt(day, 'register', manual=True, suffix='manual')
        register, ready = self.receipt(day, 'register', wait=10)

        def verify_fixture(root, folder, *, require_scheduled):
            self.assertTrue(require_scheduled)
            self.assertTrue(folder.is_relative_to(root))
            record = read(folder/'result.json')
            return dict(day=record['day'], scheduled=True, readyAt=record['readyAt'],
                        receiptManifestSha256=sha256((folder/'manifest.json').read_bytes()).hexdigest())

        with (TemporaryDirectory() as scratch,
              patch('prepare_etf_expansion_receipts.verify_close', side_effect=verify_fixture),
              patch('prepare_etf_expansion_receipts.verify_registration', side_effect=verify_fixture),
              patch('observation_public_readback.compare_git_blobs') as check_git):
            output, restored = Path(scratch)/'pair', Path(scratch)/'restored'
            self.assertEqual(prepare(self.root, output, day, before, require_pair=True)['status'], 'awaiting_receipts')
            self.assertFalse(output.exists())
            prepared = prepare(self.root, output, day, ready, require_pair=True)
            self.assertTrue(prepared['completeScheduledPair'])
            self.assertEqual(prepared['scheduledAttempts'], 2)
            self.assertEqual(prepared['manualAttempts'], 1)
            self.assertEqual(prepared['phases']['register']['receipt'], register.name)
            self.assertNotEqual(prepared['phases']['register']['receipt'], manual.name)

            copytree(output/'project', restored)
            for name in prepared['baselineFileSha256']:
                target = restored/name
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(self.root/name, target)
            with self.assertRaisesRegex(ValueError, 'had not reached its recorded cutoff'):
                verify_package(restored, output, before, require_pair=True)
            verified = verify_package(restored, output, ready, git_commit='1' * 40, require_pair=True)
            self.assertTrue(verified['completeScheduledPair'])
            self.assertEqual(verified['baselineStatus'], 'git_verified')
            for phase, folder in (('close', close), ('register', register)):
                digest = sha256((folder/'manifest.json').read_bytes()).hexdigest()
                self.assertEqual(verified['comparisons'][phase]['receiptManifestSha256'], digest)
            baseline = prepared['baselineFileSha256']
            check_git.assert_called_once_with(restored.resolve(), '1' * 40, sorted(baseline), baseline)

    def test_weekly_package_preserves_verified_preterminal_capture_at_its_original_cutoff(self):
        self.mock_reference.stop()
        for day in self.days[:4]:
            self.receipt(day, 'close')
            self.receipt(day, 'register')
        day = self.days[4]
        self.receipt(day, 'close')
        interrupted, finished = self.receipt(day, 'register')
        late, _ = self.receipt(day, 'register', manual=True, suffix='manual-later')
        cutoff = datetime.combine(day + timedelta(days=1), collector.SLOTS['register'], TZ) + timedelta(minutes=11)

        def fragments(folder, ready):
            (folder / 'result.json').unlink()
            (folder / 'manifest.json').unlink()
            group = folder / 'primary'
            (group / 'requests.json').unlink()
            body = b'503 diagnostic response'
            (group / 'interrupted.body').write_bytes(body)
            create(group / 'requests.json', [dict(name='interrupted', status=503, exit_code=0,
                                                  requested_at_utc=(ready - timedelta(seconds=1)).isoformat(),
                                                  sha256=sha256(body).hexdigest(), bytes=len(body),
                                                  url='https://fixture.invalid')])
            seal(group)
            write_fragment(folder, 'primary', clock=lambda: ready)

        fragments(interrupted, finished)
        fragments(late, cutoff + timedelta(seconds=1))
        result, = seal_ready_reviews(self.root, cutoff, clock=lambda: cutoff)
        self.assertEqual(result['period'], 1)
        report = read(review_folder(self.root, 1) / 'review.json')
        self.assertEqual(report['counts']['scheduledPairs'], 4)
        self.assertEqual(report['counts']['failedRequests'], 0)

        with TemporaryDirectory() as temp:
            package = Path(temp) / 'round-trip'
            prepared = prepare_review(self.root, package, 1, cutoff)
            names = set(prepared['fileSha256'])
            prefix = interrupted.relative_to(self.root).as_posix()
            future = late.relative_to(self.root).as_posix()
            self.assertTrue({prefix + suffix for suffix in (
                '/capture-primary.json', '/primary/manifest.json', '/primary/requests.json', '/primary/interrupted.body',
            )} <= names)
            self.assertEqual({name for name in names if name.startswith(future)}, {future + '/started.json'})
            self.assertEqual(verify_package(self.root, package, cutoff + timedelta(minutes=1))['status'], 'verified')
            restored = Path(temp) / 'restored'
            copytree(package / 'project', restored)
            for name in prepared['baselineFileSha256']:
                target = restored / name
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(self.root / name, target)
            self.assertEqual(verify_package(restored, package, cutoff + timedelta(minutes=1))['status'], 'verified')

    def test_weekly_package_rebuilds_the_sealed_cutoff_and_keeps_failed_sources(self):
        self.mock_reference.stop()
        comparison = api.PAIR_RELEASES['initial'][0]
        for name in (HOLDINGS_FILE, api.INDEX_REPORT, f'{comparison}/manifest.json', f'{comparison}/comparisons.json'):
            target = self.root/name
            target.parent.mkdir(parents=True, exist_ok=True)
            copyfile(ROOT/name, target)
        before, _ = self.receipt(self.days[0], 'register', failed=True)
        for day in self.days[1:6]:
            self.receipt(day, 'close')
            _, cutoff = self.receipt(day, 'register')
        failed, _ = self.receipt(self.days[2], 'close', failed=True, manual=True, suffix='failed-manual')
        later, later_finished = self.receipt(self.days[5], 'register', manual=True, wait=900, suffix='late-manual')
        unsealed, _ = self.receipt(self.days[3], 'close', manual=True, failed=True, suffix='unsealed-failure')
        (unsealed/'manifest.json').unlink()
        damaged, _ = self.receipt(self.days[4], 'close', manual=True, failed=True, suffix='damaged-manifest')
        (damaged/'manifest.json').write_bytes(b'{')
        sealed_at = cutoff + timedelta(seconds=2)
        with TemporaryDirectory() as output:
            package = Path(output)/'publication'
            self.assertEqual(prepare_review(self.root, package, 1, cutoff)['status'], 'awaiting_review')
            self.assertFalse(package.exists())

            seal_ready_reviews(self.root, cutoff, clock=lambda: sealed_at)
            self.assertEqual(prepare_review(self.root, package, 1, cutoff)['status'], 'awaiting_review')
            result = prepare_review(self.root, package, 1, later_finished)
            self.assertEqual(result['asOf'], cutoff.isoformat())
            self.assertEqual(result['contextDays'], [self.days[0].isoformat()])
            self.assertEqual(result['sealedAttemptBundles'], 12)
            self.assertEqual(result['startedOnlyAttempts'], 3)
            self.assertEqual(read(package/'preparation.json'), result)
            project = package/'project'
            for bundle in (failed, before):
                restored = project/bundle.relative_to(self.root)
                verify_bundle(restored)
                source = 'primary/requests.json'
                self.assertEqual((restored/source).read_bytes(), (bundle/source).read_bytes())

            pending = project/later.relative_to(self.root)
            self.assertEqual(sorted(path.name for path in pending.iterdir()), ['started.json'])
            self.assertEqual((pending/'started.json').read_bytes(), (later/'started.json').read_bytes())
            self.assertFalse((project/unsealed.relative_to(self.root)/'manifest.json').exists())
            self.assertEqual((project/unsealed.relative_to(self.root)/'failure.json').read_bytes(),
                             (unsealed/'failure.json').read_bytes())
            self.assertEqual((project/damaged.relative_to(self.root)/'manifest.json').read_bytes(), b'{')
            baseline = result['baselineFileSha256']
            report = read(project/review_folder(self.root, 1).relative_to(self.root)/'review.json')
            self.assertIn(BASE_PATH, baseline)
            self.assertEqual(report['schemaVersion'], 3)
            self.assertNotIn(f'{comparison}/manifest.json', baseline)
            self.assertNotIn(HOLDINGS_FILE, baseline)
            self.assertNotIn(api.INDEX_REPORT, baseline)
            self.assertIsNone(report['research']['indexesVerified'])
            self.assertFalse(set(baseline) & set(result['fileSha256']))
            restored_root = Path(output)/'restored'
            copytree(project, restored_root)
            for name in baseline:
                target = restored_root/name
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(self.root/name, target)
            # A later sealed attempt may exist in the full restore, but the weekly package only knew it had started.
            for filename in ('manifest.json', 'result.json', 'primary/requests.json'):
                target = restored_root/later.relative_to(self.root)/filename
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(later/filename, target)
            rebuilt = verify_package(restored_root, package, later_finished)
            self.assertEqual(rebuilt['reportSha256'], result['reviewSha256'])
            self.assertEqual(rebuilt['manifestSha256'], result['reviewManifestSha256'])
            self.assertEqual(rebuilt['baselineStatus'], 'files_verified')
            with self.assertRaisesRegex(ValueError, 'only be required when verifying a daily evidence package'):
                verify_package(restored_root, package, later_finished, require_pair=True)
            with patch('observation_public_readback.compare_git_blobs') as check:
                self.assertEqual(verify_package(restored_root, package, later_finished,
                                                git_commit='1' * 40)['baselineStatus'], 'git_verified')
            check.assert_called_once_with(restored_root.resolve(), '1' * 40, sorted(baseline), baseline)

            preparation = package/'preparation.json'
            def replace_receipt(receipt):
                preparation.unlink()
                create(preparation, receipt)

            without_file = dict(result, fileSha256=dict(result['fileSha256']))
            member = (failed/'failure.json').relative_to(self.root).as_posix()
            missing = project/member
            original = missing.read_bytes()
            missing.unlink()
            del without_file['fileSha256'][member]
            replace_receipt(without_file)
            with self.assertRaisesRegex(ValueError, 'weekly package omits'):
                verify_package(restored_root, package, later_finished)
            missing.write_bytes(original)

            future_member = (later/'result.json').relative_to(self.root).as_posix()
            future = project/future_member
            copyfile(later/'result.json', future)
            with_later = dict(result, fileSha256=dict(result['fileSha256']))
            with_later['fileSha256'][future_member] = sha256(future.read_bytes()).hexdigest()
            replace_receipt(with_later)
            with self.assertRaisesRegex(ValueError, 'outside its cutoff'):
                verify_package(restored_root, package, later_finished)
            future.unlink()

            replace_receipt(dict(result, sealedAttemptBundles=0))
            with self.assertRaisesRegex(ValueError, 'attempt counts'):
                verify_package(restored_root, package, later_finished)

            without_baseline = dict(result)
            without_baseline.pop('baselineFileSha256')
            replace_receipt(without_baseline)
            with self.assertRaisesRegex(ValueError, 'missing its required evidence baseline'):
                verify_package(restored_root, package, later_finished)
            replace_receipt(result)

            target = restored_root/'config/etf_expansion_releases.json'
            target.write_bytes(target.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'weekly baseline'):
                verify_package(restored_root, package, later_finished)

    def test_missing_and_failed_scheduled_phases_remain_in_all_six_denominators(self):
        for i, day in enumerate(self.days):
            if i != 8:
                self.receipt(day, 'close', wait=620 if i == 13 else 5)
            self.receipt(day, 'register', failed=i == 4)
        self.receipt(self.days[8], 'close', manual=True, suffix='manual')
        observed = datetime.combine(self.days[-1] + timedelta(days=1), time(10), TZ)
        result = seal_ready_reviews(self.root, observed, clock=lambda: observed)
        self.assertEqual([record['period'] for record in result], list(range(1, 7)))
        view = status(self.root, observed)
        self.assertEqual((view['tradingDaysInWindow'], view['scheduledPairs']), (30, 28))
        self.assertEqual(sum(len(item['sessions']) for item in view['weeklyPeriods']), 30)
        details = [api.answer('review', f'period={i}', self.root, observed)['report'] for i in range(1, 7)]
        self.assertTrue(all(review['counts']['expectedSessions'] == 5 for review in details))
        self.assertEqual(details[0]['days'][-1]['phases']['register']['state'], 'failed')
        self.assertEqual(details[0]['counts']['failedRequests'], 1)
        self.assertEqual(details[1]['counts']['manualAttempts'], 1)
        self.assertEqual(details[1]['counts']['missingPhases'], 1)
        self.assertEqual(details[2]['counts']['latePhases'], 1)
        self.assertTrue(all(verify_review(self.root, i, observed)['verified'] for i in range(1, 7)))
        with (patch('verify_etf_expansion_run.verify_close', side_effect=self.replay_test_receipt),
              patch('verify_etf_expansion_run.verify_registration', side_effect=self.replay_test_receipt)):
            audit = audit_run(self.root, observed)
        self.assertEqual((audit['elapsedSessions'], audit['scheduledPairs'], audit['verifiedReviews']), (30, 28, 6))
        self.assertTrue(audit['archiveReady'])
        coverage = audit['runCoverage']
        self.assertEqual(coverage['sessionsNotYetObserved'], 0)
        self.assertEqual(coverage['phases']['close']['late'], 1)
        self.assertEqual(coverage['phases']['close']['not_captured'], 1)
        self.assertEqual(coverage['phases']['register']['failed'], 1)
        self.assertEqual(len(coverage['onTimePairDays']), 27)
        self.assertEqual((coverage['sourceRequests'], coverage['failedRequests'], coverage['retryRequests']), (60, 1, 0))
        self.assertEqual(audit['acceptance']['sessionWindow'], 'verified')
        self.assertEqual(audit['acceptance']['reviewArchive'], 'verified')
        self.assertEqual(audit['acceptance']['restoredWorkbench'], 'not_checked')
        self.assertEqual(audit['acceptance']['githubReadback'], 'not_checked')
        self.assertEqual(audit['days'][4]['phases']['register']['state'], 'failed')
        self.assertEqual(audit['days'][8]['phases']['close']['state'], 'not_captured')
        self.assertEqual(audit['days'][8]['attempts'], 2)
        compare_archives(audit, dict(audit))
        with self.assertRaisesRegex(ValueError, 'scheduledPairs'):
            compare_archives(audit, dict(audit, scheduledPairs=29))
        report = review_folder(self.root, 6) / 'review.json'
        report.write_bytes(report.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'Bundle hash mismatch'):
            verify_review(self.root, 6, observed)

    @staticmethod
    def replay_test_receipt(root, bundle, require_scheduled):
        from etf_research.publication import sha

        result = read(bundle / 'result.json')
        return dict(day=result['day'], readyAt=result['readyAt'], receiptManifestSha256=sha(bundle / 'manifest.json'))

    def test_run_audit_reparses_actual_partial_close_without_claiming_any_reviews(self):
        observed = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
        result = audit_run(ROOT, observed)
        self.assertFalse(result['archiveReady'])
        self.assertIsNone(result['firstScheduledDay'])
        self.assertEqual((result['elapsedSessions'], result['scheduledPairs'], result['verifiedReviews']), (0, 0, 0))
        self.assertEqual(result['runCoverage']['sessionsNotYetObserved'], 30)
        self.assertEqual(result['runCoverage']['sourceRequests'], 0)
        self.assertEqual(result['acceptance']['sessionWindow'], 'incomplete')
        self.assertEqual(result['acceptance']['reviewArchive'], 'incomplete')
        self.assertEqual(result['reviews'][5], dict(period=6, sessions=[], state='collecting', verified=False))
        preview = result['firstClosePreview']
        self.assertEqual(preview['day'], '2026-12-11')
        self.assertEqual(preview['scheduledPrices'], 7)
        self.assertEqual(preview['reconciledPrices'], 12)
        self.assertEqual(preview['phases']['close']['verification']['sourceRequests'], 72)
        self.assertEqual(preview['phases']['close']['timing'], 'on_time')
        self.assertEqual(preview['phases']['register']['timing'], 'upcoming')
        self.assertEqual((preview['sourceRequests'], preview['retryRequests']), (72, 24))
        self.assertIsNone(preview['phases']['register']['verification'])

    def test_agent_requires_valid_period_and_exposes_empty_actual_state(self):
        now = datetime(2026, 12, 11, 8, tzinfo=timezone.utc)
        for bad in ('', 'period=0', 'period=7', 'period=01', 'period=1&period=2',
                    'period=3&asOf=2026-12-12T08:00:00Z'):
            with self.subTest(query=bad), self.assertRaises(InputError):
                api.answer('review', bad, self.root, now)
        early = api.answer('review', 'period=1', self.root, now)
        self.assertEqual((early['state'], early['sessions']), ('collecting', []))
        self.assertIsNone(early['manifestSha256'])
        self.assertNotIn('report', early)

    def test_historical_reference_binds_original_statistics_and_disclosure(self):
        result = research_evidence(ROOT)
        self.assertEqual(result['holdingsFunds'], 12)
        self.assertEqual(result['pairedCases'], 4)
        self.assertEqual(result['indexesVerified'], 1)
        self.assertEqual(result['comparisonThrough'], '2026-12-10')
        self.assertEqual(result['historicalComparisons'][0]['results']['candidate']['2']['count'], 242)
        self.assertTrue(result['examplePortfolioConcentration'])
        old = research_evidence(ROOT, datetime(2026,12,11,8,27,tzinfo=timezone.utc))
        current = research_evidence(ROOT, datetime(2026,12,11,8,28,tzinfo=timezone.utc))
        self.assertEqual(old['pairedCases'], 4)
        self.assertEqual(current['pairedCases'], 7)
        self.assertNotEqual(old['comparisonSha256'], current['comparisonSha256'])

    def test_review_binds_common_windows_and_nav_as_of_their_real_release(self):
        before = research_evidence(ROOT, datetime(2026, 12, 11, 9, 55, tzinfo=timezone.utc))
        after = research_evidence(ROOT, datetime(2026, 12, 11, 9, 56, tzinfo=timezone.utc))
        self.assertNotIn('commonWindowEvidence', before)
        self.assertNotIn('navCoverageEvidence', before)
        common = after['commonWindowEvidence']
        self.assertEqual(common['sha256'], api.ARCHIVED_STUDIES['common-windows'][1])
        self.assertEqual(common['cohorts']['1']['windowCount'], 226)
        self.assertEqual(common['cohorts']['2']['comparisonCount'], 6)
        guide = common['cohorts']['1']['comparisons']['sse_dividend']
        self.assertEqual((guide['candidate']['reached'], guide['reference']['reached']), (167, 155))
        self.assertEqual(after['navCoverageEvidence']['funds'], 12)
        self.assertEqual(after['navCoverageEvidence']['periodEnd'], '2026-09-30')
        self.assertEqual(after['indexesVerified'], 1)
        updated = research_evidence(ROOT, datetime(2026, 12, 11, 10, 11, tzinfo=timezone.utc))
        self.assertEqual(updated['indexesVerified'], 2)
        self.assertEqual(updated['indexSupplementSha256'], api.INDEX_SUPPLEMENT_SHA)
