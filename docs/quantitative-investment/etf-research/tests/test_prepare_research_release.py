from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

import prepare_research_release as release
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha

OBSERVED = instant('2026-12-03T22:30:00+08:00')


class CombinedResearchReleaseTests(unittest.TestCase):
    def test_strict_preseal_check_keeps_diagnostics_and_returns_failure(self):
        with TemporaryDirectory() as temp:
            preparation = Path(temp)/'preparation.json'
            create(preparation, {'status': 'prepared'})
            args = ['release', '--verify-prepared', str(preparation), '--preseal-expectation', 'preseal.json']
            for status, strict, expected_code in (
                ('preseal_evidence_after_cutoff', False, 0),
                ('preseal_evidence_after_cutoff', True, 2),
                ('awaiting_formal_label', True, 2),
                ('different_results', True, 2),
                ('preseal_public_prefix_unknown', True, 2),
                ('preseal_public_prefix_cutoff_mismatch', True, 2),
                ('matched', True, 0),
            ):
                with self.subTest(status=status, strict=strict):
                    summary = dict(status='verified', presealComparison={'status': status})
                    command = [*args, '--require-preseal-match'] if strict else args
                    output = StringIO()
                    with (patch.object(sys, 'argv', command), redirect_stdout(output),
                          patch.object(release, 'verify_prepared', return_value=summary)):
                        self.assertEqual(release.main(), expected_code)
                    report = json.loads(output.getvalue())
                    self.assertEqual(report['presealComparison']['status'], status)
                    self.assertEqual(report['status'], 'preseal_check_failed' if expected_code else 'verified')

    def test_prefix_binds_the_original_cutoff_and_inputs(self):
        entry = date(2026, 11, 30)
        cutoff = '2026-11-30T22:20:00+08:00'
        sealed = '2026-11-30T22:20:06+08:00'
        manifest = '1'*64
        batch = dict(packManifestSha256=manifest, batchId='prior-batch',
                     evidenceCutoffAt=cutoff, sealedAt=sealed)
        catalog = dict(seed=dict(manifestSha256='2'*64))
        checked = dict(batchTimeline=[batch])
        expected = dict(independentPublicManifestSha256=manifest, independentPublicCutoff=cutoff,
                        marketAsOf='2026-12-04T17:10:00+08:00', decision={'archiveSha256':'3'*64},
                        openingReceipts=[{'receipt':'b'}, {'receipt':'a'}])
        earlier = dict(status='eligible_inputs', decision=expected['decision'],
                       opening={'receipts':list(reversed(expected['openingReceipts']))}, label={'receipt':None})

        def check(value):
            return release.preseal_public_prefix(ROOT, ROOT, catalog, checked, value, entry)['status']

        with patch.object(release, 'verify_session', return_value=earlier) as restore:
            self.assertEqual(check(dict(expected, independentPublicManifestSha256='0'*64)),
                             'preseal_public_prefix_unknown')
            self.assertEqual(check(dict(expected, independentPublicCutoff='2026-11-29T22:20:00+08:00')),
                             'preseal_public_prefix_cutoff_mismatch')
            self.assertEqual(check(dict(expected, marketAsOf=cutoff)), 'preseal_public_prefix_sealed_late')
            restore.assert_not_called()
            self.assertEqual(check(expected), 'verified')
            restore.assert_called_once_with(ROOT, ROOT, entry, cutoff)
            self.assertEqual(check(dict(expected, openingReceipts=[])), 'preseal_public_prefix_opening_mismatch')
            earlier['label']['receipt'] = {'archiveSha256':'4'*64}
            self.assertEqual(check(expected), 'preseal_public_prefix_already_has_label')


    def test_strict_preseal_check_requires_an_expectation_file(self):
        errors = StringIO()
        with (patch.object(sys, 'argv', ['release', '--verify-prepared', 'preparation.json',
                                        '--require-preseal-match']), redirect_stderr(errors),
              self.assertRaises(SystemExit) as exit_status):
            release.main()
        self.assertEqual(exit_status.exception.code, 2)
        self.assertIn('--require-preseal-match requires --preseal-expectation', errors.getvalue())

    def test_only_the_published_checkpoint_prefix_may_be_extended(self):
        published = dict(as_of='2026-11-30', checkpoint='published')
        unrelated = dict(as_of='2026-11-30', checkpoint='other')
        active = dict(as_of='2026-12-02', checkpoint='newest')
        first = dict(as_of='2026-12-01', checkpoint='first')
        sources = {date(2026, 12, 1):dict(account_after=first, account_before=published),
                   date(2026, 12, 2):dict(account_after=active, account_before=first)}

        def locate(root, day, observed, **options):
            return sources.get(day, {}), root

        with (patch.object(release, 'admitted_operation', side_effect=locate),
              patch.object(release, 'published_account_bundle', return_value=(published,))):
            self.assertEqual(list(release.account_days(ROOT, ROOT, published, active, OBSERVED)), list(sources))
            sources[date(2026, 12, 1)]['account_before'] = unrelated
            with self.assertRaisesRegex(ValueError, 'does not extend'):
                list(release.account_days(ROOT, ROOT, published, active, OBSERVED))

    def test_independent_delta_can_advance_without_an_account_day(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project, source, spool = [root/name for name in ('published', 'running', 'spool')]
            pointer = dict(as_of='2026-12-03', checkpoint='published')
            for tree in (project,source):
                create(tree/release.ACTIVE, pointer)
            create(project/release.CATALOG, {'old': True})
            leaf = 'reports/research-observation-publication/batches/demo/receipt.json'
            create(project/leaf, {'body':'original'})
            spool.mkdir()

            def prepare_observations(project, spool, independent, *, observed):
                self.assertEqual(observed,OBSERVED)
                create(independent/release.CATALOG, {'old': False})
                create(independent/leaf, {'body':'original'})
                return dict(status='prepared', baseCatalogSha256=sha(project/release.CATALOG),
                            unpublishedBatchIds=['demo'])

            output = root/'candidate'
            earlier = date(2026, 11, 27)
            with (patch.object(release,'prepare_observations',side_effect=prepare_observations),
                  patch.object(release,'failure_days',return_value=[]) as failures):
                result = release.prepare(project, source, spool, output, OBSERVED, failure_since=earlier)
                failures.assert_called_once_with(source,earlier,OBSERVED)
            self.assertEqual(result['accountDays'], [])
            self.assertEqual(result['failureScanFrom'],str(earlier))
            self.assertEqual(set(result['fileSha256']), {release.CATALOG})
            self.assertTrue((output/'preparation.json').exists())
            self.assertFalse((output/'project'/release.ACTIVE).exists())
            self.assertEqual(read(project/release.CATALOG), {'old': True})
            self.assertEqual(read(output/'project'/release.CATALOG), {'old': False})

            create(project/'existing.json', {'body':'original'})
            create(root/'different.json', {'body':'changed'})
            with self.assertRaisesRegex(ValueError, 'Published immutable evidence differs'):
                release.include_file(project, output/'project', root/'different.json', 'existing.json',
                                     sha(root/'different.json'), {})

    def test_overlaid_candidate_checks_bytes_before_replaying_each_new_label_batch(self):
        with TemporaryDirectory() as temp:
            project = Path(temp)
            batch_ids = ['20261202T142000000000Z-aaaaaaaa', '20261203T142000000000Z-bbbbbbbb']
            pointer = project/release.ACTIVE
            catalog = project/release.CATALOG
            evidence = project/'reports/prepared.json'
            create(pointer, {'as_of':'2026-12-03'})
            create(catalog, {'batches':[{'batchId':'previous'}, *[{'batchId':batch} for batch in batch_ids]]})
            create(evidence, {'preserved':'raw receipt'})
            report=dict(schemaVersion=1,status='prepared',observedAt=OBSERVED.isoformat(),
                        baseSha256={release.ACTIVE:sha(pointer),release.CATALOG:'1'*64},
                        accountPublishedThrough='2026-12-03',accountPreparedThrough='2026-12-03',
                        accountDays=[],failedAttempts=[],fileSha256={'reports/prepared.json':sha(evidence)},
                        observations=dict(unpublishedBatchIds=batch_ids,baseCatalogSha256='1'*64,
                                          preparedCatalogSha256=sha(catalog),preparedThrough=OBSERVED.isoformat(),
                                          currentlyPublishedThrough='2026-12-01T22:20:00+08:00',
                                          preparedManifestSha256='2'*64))
            audited=dict(publishedThrough=OBSERVED.isoformat(),publishedManifestSha256='2'*64,
                         batchTimeline=[dict(batchId=batch,sealedAt=OBSERVED.isoformat()) for batch in batch_ids])
            with (patch.object(release,'audit',return_value=audited) as check,
                  patch.object(release,'verify_label_batch',side_effect=lambda *args:{'batchId':args[-1]}) as labels):
                verified=release.verify_prepared(project,report)
                self.assertEqual(verified['status'],'verified')
                self.assertEqual(verified['labelBatches'],[{'batchId':batch} for batch in batch_ids])
                self.assertEqual([call.args[-1] for call in labels.call_args_list],batch_ids)
                self.assertEqual(check.call_count,1)
                def git(*args):
                    return subprocess.check_output(
                        ['git','-C',str(project),'-c','core.autocrlf=false',
                         '-c','core.hooksPath='+str(project/'empty-hooks'),
                         '-c','user.name=ETF release test','-c','user.email=test@example.invalid',
                         '-c','commit.gpgsign=false',*args])

                git('init','-q')
                with self.assertRaisesRegex(ValueError,'Candidate Git object differs'):
                    release.verify_prepared(project,report,git_index=True)
                git('add','--','reports/prepared.json')
                indexed=release.verify_prepared(project,report,git_index=True)
                self.assertEqual(indexed['gitEvidence'],dict(source='index',commit=None,files=1))
                git('commit','-qm','测试：写入原字节')
                committed=release.verify_prepared(project,report,git_commit='HEAD')
                self.assertEqual(committed['gitEvidence'],dict(source='commit',
                                 commit=git('rev-parse','HEAD').decode().strip(),files=1))
                original=evidence.read_bytes()
                evidence.write_bytes(original.replace(b'\n',b'\r\n'))
                git('add','--','reports/prepared.json')
                evidence.write_bytes(original)
                with self.assertRaisesRegex(ValueError,'Candidate Git object differs'):
                    release.verify_prepared(project,report,git_index=True)
                self.assertEqual(release.verify_prepared(project,report,git_commit='HEAD')['gitEvidence'],
                                 committed['gitEvidence'])
                journal = project/'labels.jsonl'
                with (patch.object(release,'read_journal',return_value=['service result']) as load,
                      patch.object(release,'audit_run',
                                   side_effect=lambda batch, entries: dict(batch=batch['batchId'],entries=entries))):
                    with_journal = release.verify_prepared(project,report,label_journal=journal)
                load.assert_called_once_with(journal)
                self.assertEqual([row['labelRunAudit'] for row in with_journal['labelBatches']],
                                 [dict(batch=batch, entries=['service result']) for batch in batch_ids])
                cutoff = OBSERVED-timedelta(minutes=10)
                audited['publishedThrough'] = report['observations']['preparedThrough'] = cutoff.isoformat()
                expectation = project/'preseal.json'
                entry = date(2026, 11, 30)
                expected = dict(entryDay=str(entry))
                create(expectation, expected)
                decision = {'status': 'eligible_inputs'}
                formal = {'receipt': None}
                with (patch.object(release, 'decision_row', return_value=decision) as read_decision,
                      patch.object(release, 'verify_session_label', return_value=formal) as verify_label,
                      patch.object(release, 'compare_verified_preseal',
                                   return_value={'status': 'preseal_evidence_after_cutoff'}) as compare):
                    with_comparison = release.verify_prepared(project, report, preseal_expectation=expectation)
                restored = check.call_args.kwargs['destination']
                ledger, store = restored/'ledger', restored/'pack/archive'
                read_decision.assert_called_once_with(ledger, store, entry, cutoff, planned=True)
                verify_label.assert_called_once_with(project, ledger, store, entry, cutoff, decision)
                compare.assert_called_once_with(ledger, expected, formal, cutoff)
                self.assertEqual(with_comparison['presealComparison'],
                                 dict(status='preseal_evidence_after_cutoff', expectationSha256=sha(expectation)))
                expected['schemaVersion'] = 2
                expectation.write_text(json.dumps(expected),encoding='utf-8')
                unknown = {'status':'preseal_public_prefix_unknown'}
                with (patch.object(release, 'decision_row', return_value=decision),
                      patch.object(release, 'verify_session_label', return_value=formal),
                      patch.object(release, 'compare_verified_preseal', return_value={'status':'matched'}),
                      patch.object(release, 'preseal_public_prefix', return_value=unknown) as check_prefix):
                    with_bad_origin = release.verify_prepared(project,report,preseal_expectation=expectation)
                check_prefix.assert_called_once_with(project, check.call_args.kwargs['destination'],
                                                     read(catalog), audited, expected, entry)
                self.assertEqual(with_bad_origin['presealComparison'],
                                 dict(status=unknown['status'], publicPrefix=unknown, expectationSha256=sha(expectation)))
                late = dict(audited['batchTimeline'][-1],
                            sealedAt=(OBSERVED+timedelta(microseconds=1)).isoformat())
                audited['batchTimeline'][-1] = late
                labels.reset_mock()
                with self.assertRaisesRegex(ValueError,'sealed after the release observation time'):
                    release.verify_prepared(project,report)
                labels.assert_not_called()
                check.reset_mock()
                evidence.write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'Candidate file differs from the prepared delta'):
                    release.verify_prepared(project,report)
                check.assert_not_called()
