"""Exercise the prepared comparison while the scheduled December 11 receipt is pending."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from etf_research.publication import create, read, seal, sha, verify_bundle
import prepare_etf_v9_change as comparison
import prepare_etf_v9_defaults as defaults
from prepare_etf_v9_provider import CandidateProvider, THROUGH


CUTOFF = datetime.fromisoformat('2026-12-11T18:45:14+00:00')


class IsolatedV9ChangeTests(unittest.TestCase):

    def test_mature_window_drawdown_uses_own_peak_and_first_recovery(self):
        start = date(2024, 1, 1)

        def risk(values):
            rows = [dict(date=start + timedelta(days=i), equity=Decimal(value))
                    for i, value in enumerate(values)]
            return comparison.bridge.maturity_drawdown(rows)

        recovered = risk([100, 120, 120, 90, 90, 119, 120, 130])
        self.assertEqual(recovered, dict(max_drawdown=Decimal('-.25'),
                                        peak=date(2024, 1, 3), trough=date(2024, 1, 4),
                                        recovery=date(2024, 1, 7), trough_to_recovery_sessions=3,
                                        observed_since_trough_sessions=None))
        unrecovered = risk([100, 125, 100, 110, 115])
        self.assertEqual(unrecovered['max_drawdown'], Decimal('-.2'))
        self.assertIsNone(unrecovered['recovery'])
        self.assertIsNone(unrecovered['trough_to_recovery_sessions'])
        self.assertEqual(unrecovered['observed_since_trough_sessions'], 2)
        self.assertEqual(risk([100, 100, 110]), dict(max_drawdown=Decimal(0), peak=None, trough=None,
                                                  recovery=None, trough_to_recovery_sessions=None,
                                                  observed_since_trough_sessions=None))
    def test_real_cutoff_waits_without_inspecting_fake_paths_or_writing(self):
        with TemporaryDirectory() as temporary:
            missing = Path(temporary) / 'missing'
            output = missing / 'change'
            result = comparison.prepare_change(output, missing/'candidate', missing/'defaults', CUTOFF)
            self.assertEqual(result['state'], 'awaiting_scheduled_registration')
            self.assertEqual(result['registration']['state'], 'upcoming')
            self.assertFalse(result['researchAdmission'])
            self.assertFalse(result['replayVersionPublished'])
            self.assertFalse(output.parent.exists())

    def test_synthetic_outputs_bind_the_same_sealed_defaults_and_reject_any_other_candidate(self):
        flags = dict(researchAdmission=False, replayVersionPublished=False)
        evidence = dict(**flags, label='test-only')
        volume = dict(label='test-only')
        provider = CandidateProvider((None, evidence, ({}, volume)))
        identity = dict(flags, state='isolated_provider_ready', through=str(THROUGH), candidateManifestSha256='a' * 64,
                        sourceRegisterManifestSha256='b' * 64, historicalSessionCount=1,
                        registration=dict(readyAt=CUTOFF.isoformat(), receipt='fixture-only'), observedAt=CUTOFF.isoformat())

        def fixture_builder(folder, scope):
            folder.mkdir()
            for name, values in defaults.DEFAULT_REPORTS.items():
                key = 'method-fixture' if name == 'default-methods.json' else 'technical-fixture'
                report = dict(dataVersion=scope, admittedThrough=str(THROUGH), lastSession=str(THROUGH),
                              parameters=dict(values, end=str(THROUGH)), periods={'1':{key: 2}, '2':{key: 1}})
                (folder / name).write_bytes(comparison.work.encode(report))
            for name, payload in (('admission.json', evidence), ('volume.json', volume), ('default-timings.json', {})):
                (folder / name).write_bytes(comparison.work.encode(payload))

        with (TemporaryDirectory() as temporary,
              patch.object(defaults, 'prepare_provider', return_value=(identity, provider)),
              patch.object(defaults.builder, 'build', side_effect=fixture_builder),
              patch.object(comparison, 'prepare_provider', return_value=(identity, provider)) as prepare,
              patch.object(comparison, 'candidate_comparison') as build,
              patch('verify_etf_v9_announcement_refresh.verify') as verify_notices):
            directory = Path(temporary)
            path = directory / 'defaults'
            output = directory / 'comparison'
            self.assertEqual(comparison.prepare_change(output, None, None, CUTOFF)['state'], 'awaiting_isolated_defaults')
            self.assertFalse(output.exists())
            defaults.prepare_defaults(path, None, CUTOFF)
            initial = comparison.isolated_defaults(path, provider, identity, CUTOFF)

            prepare.return_value = (dict(identity, candidateManifestSha256='c' * 64), provider)
            with self.assertRaisesRegex(ValueError, 'do not belong'):
                comparison.prepare_change(output, None, path, CUTOFF)
            self.assertFalse(output.exists())
            build.assert_not_called()

            prepare.return_value = (identity, provider)
            self.assertEqual(comparison.prepare_change(output, None, path, CUTOFF)['state'],
                             'awaiting_post_registration_notice_refresh')
            verify_notices.assert_not_called()
            notice_path = directory / 'notice-refresh'
            create(notice_path/'verification.json', {'fixture': True})
            seal(notice_path)
            record = dict(readyAt=CUTOFF.isoformat(), marketDay=str(THROUGH), postRegistrationNoticeGate=True,
                          registration=dict(identity['registration'], manifestSha256='c' * 64))
            failure = dict(state='capture_failed', registration=identity['registration'],
                           postRegistrationNoticeGate=False)
            verify_notices.return_value = failure
            with self.assertRaisesRegex(ValueError, 'same completed scheduled register'):
                comparison.prepare_change(output, None, path, CUTOFF, notice_refresh=notice_path)
            self.assertFalse(output.exists())

            verify_notices.return_value = record
            with self.assertRaisesRegex(ValueError, 'same completed scheduled register'):
                comparison.prepare_change(output, None, path, CUTOFF, notice_refresh=notice_path)
            build.assert_not_called()
            self.assertFalse(output.exists())

            record['registration']['manifestSha256'] = identity['sourceRegisterManifestSha256']
            build.return_value = dict(scenarios=[dict(periods={'1':{'addedMaturities':1}}, newHaltBlockedOrders=0)],
                                      controls=[])
            sealed = comparison.prepare_change(output, None, path, CUTOFF, notice_refresh=notice_path)
            verify_bundle(output)
            build.assert_called_once_with(provider, initial[0], initial[1])
            self.assertEqual(read(output/'change.json'), sealed)
            self.assertEqual(sealed['defaultsManifestSha256'], sha(path/'manifest.json'))
            self.assertEqual(sealed['noticeRefreshManifestSha256'], sha(notice_path/'manifest.json'))
            self.assertEqual(sealed['comparisonSha256'], sha(output/'comparison.json'))
            self.assertFalse(sealed['replayVersionPublished'])
            self.assertEqual(sealed['maturityCount'], 1)
            with self.assertRaisesRegex(ValueError, 'new comparison directory'):
                comparison.prepare_change(output, None, path, CUTOFF)

    def test_notice_proof_matches_the_same_actual_close_and_excludes_other_benchmarks(self):
        report = read(ROOT / comparison.NOTICE_REVIEW)
        source = report['actualScheduledComparison']
        audit = dict(through=report['day'], replayOpeningBlocked=['513500'], close=dict(
            readyAt=source['actualReadyAtUtc'], receiptManifestSha256=source['actualRunManifestSha256'],
        ))
        notice, = comparison.reviewed_halts(audit)
        self.assertEqual((notice['symbol'], notice['date']), ('513500', '2026-12-11'))
        self.assertNotEqual(notice['sha256'], '')
        audit['close']['receiptManifestSha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'sealed closing receipt'):
            comparison.reviewed_halts(audit)

    def test_isolated_replay_uses_the_authentic_v8_control_without_registering_a_profile(self):
        scenario = comparison.bridge.change.SCENARIOS['market-sp500']
        recorded = next(row for row in comparison.bridge.report()['controls'] if row['scenario'] == scenario['id'])
        v8 = comparison.previous
        scope = 'isolated-comparison-control-v8'
        original = comparison.work.current.get()

        def check_replay_context(previous, following, before_profile, after_profile, *args,
                                 replay_context, include_drawdown, **kwargs):
            self.assertTrue(include_drawdown)
            self.assertIs(following, v8)
            with replay_context(after_profile):
                self.assertEqual(comparison.work.current.get(), scope)
                _, orders = comparison.bridge.change.cross_book(scenario, comparison.bridge.PRIOR, comparison.bridge.THROUGH)
            blocked, = [item for item in orders if item['reason'] == 'opening_halt']
            self.assertEqual(blocked['symbol'], '513500')
            self.assertEqual(blocked['requested'], recorded['order']['requested'])
            self.assertEqual(blocked['filled'], 0)
            self.assertEqual(comparison.work.current.get(), original)
            return orders

        with (patch.object(comparison, 'reviewed_halts', return_value=[]),
              patch.object(comparison.bridge, 'build_comparison', side_effect=check_replay_context)):
            self.assertTrue(comparison.candidate_comparison(v8, scope, {}))


if __name__ == '__main__':
    unittest.main()
