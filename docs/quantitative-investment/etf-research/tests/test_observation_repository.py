from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
from shutil import copyfile, copytree
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from audit_observation_repository import (
    CATALOG, EXPERIMENT, PROTOCOL, audit, margin_timing, verify_label_batch, verify_midterm_review, verify_published_evaluation, verify_session, verify_session_label,
)
from observation_margin_reconciliation import decompose
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha
from run_observation_export import TIMER, seal_export


def first_published_batch():
    catalog = read(ROOT/CATALOG)
    catalog['batches'] = catalog['batches'][:1]
    row = catalog['batches'][0]
    receipt = read(ROOT/row['receipt'])
    catalog['head'] = dict(batchId=row['batchId'],manifestSha256=receipt['packManifestSha256'])
    return catalog


class ObservationRepositoryTests(unittest.TestCase):
    def test_sample_denominator_preserves_tail_with_unpublished_next_year(self):
        from observation_out_of_sample import evaluate
        from observation_sample_accounting import fold_sample_accounting
        from seal_observation_evaluation import CALENDAR

        origin = dict(date='2026-07-10',archiveVerifiedAt='2026-07-10T08:25:00+08:00')
        observed = instant('2026-12-31T22:20:00+08:00')
        with TemporaryDirectory() as directory:
            root = Path(directory)
            target = root/CALENDAR
            target.parent.mkdir(parents=True)
            copyfile(ROOT/CALENDAR,target)
            with patch('observation_out_of_sample.first_archive',return_value=origin):
                report = evaluate(root,root,observed)
            accounting = fold_sample_accounting(root,report)
        first = accounting['folds'][0]
        self.assertEqual(accounting['status'],'calendar_incomplete')
        self.assertEqual(first['calendarMissingYear'],2027)
        self.assertFalse(first['crossBoundaryDueEntries'])
        self.assertEqual(len(first['unresolvedTailDueEntries']),4)
        self.assertEqual(first['verifiedDueDays'],len(first['eligibleDueEntries'])+4)
        self.assertIsNone(accounting['pairCapacity']['combined']['pairUpperBoundWithoutForecastRecovery'])
        self.assertIsNone(accounting['pairCapacity']['combined']['foldUpperBoundWithoutForecastRecovery'])

    def test_first_published_midterm_is_rebuilt_with_its_original_cutoff(self):
        from observation_out_of_sample import evaluate, midterm_review
        from pack_observation_evidence import export, restore_ledger
        from seal_observation_evaluation import CALENDAR, archive_evaluation

        origin = dict(date='2026-05-28',archiveVerifiedAt='2026-05-28T08:25:00+08:00')
        boundary = instant('2026-11-28T00:00:00+08:00')
        first = instant('2026-11-28T20:45:01+08:00')
        second = instant('2026-11-29T20:45:02+08:00')
        with TemporaryDirectory() as directory:
            base=Path(directory)
            root,store=base/'root',base/'archive'
            (root/'reports/research-observation').mkdir(parents=True)
            (store/'snapshots').mkdir(parents=True)
            paths=(CALENDAR,EXPERIMENT,PROTOCOL,'config/research_observation.json')
            for name in paths:
                target=root/name
                target.parent.mkdir(parents=True,exist_ok=True)
                copyfile(ROOT/name,target)

            def save(report, timestamp, invocation):
                with (patch('seal_observation_evaluation.CODE', paths),
                      patch('seal_observation_evaluation.now', return_value=timestamp),
                      patch('etf_research.evidence_archive.datetime') as clock):
                    clock.now.return_value=timestamp
                    return archive_evaluation(root,store,report,invocation)

            def policy_review(_root, _store, observed):
                return dict(independentEventIds=[] if observed<origin_clock else
                            ['after-start','late'] if observed>boundary else ['after-start'])

            origin_clock=instant(origin['archiveVerifiedAt'])
            with (patch('run_research_observation.first_archive',return_value=origin),
                  patch('observation_out_of_sample.first_archive',return_value=origin),
                  patch('observation_out_of_sample.review_progress',side_effect=policy_review),
                  patch('observation_policy_event_accounting.audit_policy_events',
                        return_value={'reviewedDuringStudy':['after-start']}) as policy_audit):
                before=verify_midterm_review(ROOT,root,store,boundary-timedelta(microseconds=1))
                self.assertEqual(before['status'],'awaiting_midterm')
                self.assertIsNone(before['review'])
                self.assertEqual(verify_midterm_review(ROOT,root,store,boundary)['status'],
                                 'awaiting_midterm_publication')
                snap=evaluate(root,store,first)
                snap['midtermReview']=midterm_review(root,store,snap)
                self.assertEqual(snap['midtermReview']['policy']['independentEventIds'],['after-start'])
                first_receipt=save(snap,first,'a'*32)
                newer=dict(snap,asOf=second.isoformat())
                save(newer,second,'b'*32)
                pack=base/'public-pack'
                export(root,store,pack,second)
                restored=base/'restored'
                restore_ledger(pack,restored)
                # This fixture has no source captures, so the pack has no collection paths.
                (restored/'reports/research-observation').mkdir()
                still_waiting=verify_midterm_review(ROOT,restored,pack/'archive',first-timedelta(microseconds=1))
                self.assertEqual(still_waiting['status'],'awaiting_midterm_publication')
                checked=verify_midterm_review(ROOT,restored,pack/'archive',second)
                self.assertEqual(checked['firstReceipt'],first_receipt)
                self.assertEqual(checked['verifiedCopies'],2)
                self.assertEqual(checked['review'],snap['midtermReview'])
                continuity = checked['collectionContinuity']
                self.assertEqual(continuity['scope'],'from_study_origin')
                self.assertGreater(continuity['trackedSessions'],20)
                self.assertEqual(continuity['days'][0]['day'],'2026-05-28')
                self.assertEqual(continuity['days'][-1]['day'],'2026-11-27')
                self.assertEqual(continuity['acquisition'],snap['midtermReview']['acquisition'])
                with patch('observation_continuity.audit',
                           return_value=dict(acquisition=dict(continuity['acquisition'],qualified=1))):
                    with self.assertRaisesRegex(ValueError,'Midterm acquisition differs'):
                        verify_midterm_review(ROOT,restored,pack/'archive',second)
                self.assertEqual(instant(policy_audit.call_args.args[2]['asOf']),boundary)
                self.assertEqual(checked['policyEventAccounting']['reviewedDuringStudy'],['after-start'])
                policy_audit.return_value = {'reviewedDuringStudy':['late']}
                with self.assertRaisesRegex(ValueError,'Midterm policy event inventory differs'):
                    verify_midterm_review(ROOT,restored,pack/'archive',second)
                policy_audit.return_value = {'reviewedDuringStudy':['after-start']}
                first_fold = checked['holdoutAccounting']['folds'][0]
                self.assertEqual(len(first_fold['crossBoundaryDueEntries']),4)
                self.assertFalse(first_fold['unresolvedTailDueEntries'])
                self.assertEqual(first_fold['verifiedDueDays'],len(first_fold['eligibleDueEntries'])+4)
                self.assertEqual(sum(first_fold['comparisons']['combined']['exclusions'].values()),
                                 len(first_fold['eligibleDueEntries']))

                from observation_sample_accounting import fold_sample_accounting

                missing_day = evaluate(root,store,boundary)
                missing_day['comparisons']['combined']['coverage'].pop()
                with self.assertRaisesRegex(ValueError,'Missing or inconsistent combined assessment window'):
                    fold_sample_accounting(root,missing_day)
                third=second+timedelta(seconds=1)
                modified=deepcopy(newer)
                modified['asOf']=third.isoformat()
                modified['midtermReview']['policy']['independentEventIds'].append('late')
                save(modified,third,'c'*32)
                with self.assertRaisesRegex(ValueError,'Published midterm review changed'):
                    verify_midterm_review(ROOT,root,store,third)

    def test_financing_components_reconcile_with_revised_prior_summary(self):
        previous = dict(detail={'600000': {'rzye': 100}, '600001': {'rzye': 20},
                                '510300': {'rzye': 5}, '511010': {'rzye': 0}},
                        summary={'rzye': 145}, totals={'rzye': 125})
        current = dict(day='2026-12-02', previousSummary={'rzye': 146},
                       detail={'600000': {'rzye': 115, 'rzmre': 20, 'rzche': 6},
                               '600002': {'rzye': 12, 'rzmre': 0, 'rzche': 0},
                               '510300': {'rzye': 5, 'rzmre': 2, 'rzche': 1},
                               '511010': {'rzye': 0, 'rzmre': 0, 'rzche': 0}},
                       summaryGap={'rzye': 19, 'rzmre': 0, 'rzche': 3},
                       margin={'balanceIdentity': {'residualCny': '-7'}})
        parts = decompose(current, previous)
        self.assertEqual(parts['sharedResidualCny'], 0)
        self.assertEqual(parts['sharedScopeResiduals'], {
            'stockCodes': dict(symbols=1, positiveSymbols=1, negativeSymbols=0, zeroSymbols=0,
                               positiveCny=1, negativeCny=0, netCny=1),
            'otherCodes': dict(symbols=2, positiveSymbols=0, negativeSymbols=1, zeroSymbols=1,
                               positiveCny=0, negativeCny=-1, netCny=-1),
        })
        self.assertEqual(parts['largestShared'][0],
                         dict(symbol='510300', residualCny=-1, priorBalanceCny=5, balanceCny=5,
                              buyCny=2, reportedRepaymentCny=1, impliedRepaymentCny=2))
        self.assertEqual(parts['addedSymbols'], ['600002'])
        self.assertEqual(parts['addedResidualCny'], 12)
        self.assertEqual(parts['removedSymbols'], ['600001'])
        self.assertEqual(parts['removedResidualCny'], -20)
        self.assertEqual(parts['changeInSummaryMinusDetailCny'], 1)
        self.assertEqual(parts['priorSummaryRevisionCny'], 1)
        current['margin']['balanceIdentity']['residualCny'] = '0'
        with self.assertRaisesRegex(ValueError, 'does not add up'):
            decompose(current, previous)

    def test_batch_timeline_keeps_legacy_trigger_distinct_from_verified_activation(self):
        catalog = read(ROOT/CATALOG)
        catalog['batches'] = catalog['batches'][:4]
        row = catalog['batches'][-1]
        receipt = read(ROOT/row['receipt'])
        catalog['head'] = dict(batchId=row['batchId'],manifestSha256=receipt['packManifestSha256'])
        output = audit(ROOT,catalog,include_batch_timeline=True)
        legacy, _, _, confirmed = output['batchTimeline']
        self.assertEqual(legacy['clockState'],'legacy_unrecorded')
        self.assertIsNone(legacy['managerActivatedAt'])
        self.assertEqual(confirmed['clockState'],'manager_verified')
        self.assertLessEqual(instant(confirmed['managerActivatedAt']),instant(confirmed['evidenceCutoffAt']))
        self.assertEqual(confirmed['sealDelayUsec'],4_611_260)
        self.assertEqual(confirmed['receipts']['opening'],2)
        self.assertEqual(confirmed['receiptSha256'],row['receiptSha256'])

    def test_public_exports_match_live_prefix_and_restore_original_evidence(self):
        catalog = first_published_batch()
        row = catalog['batches'][0]
        with TemporaryDirectory() as temp:
            base = Path(temp)
            recovery = base/'recovery'
            result = audit(ROOT,catalog,destination=recovery)
            self.assertEqual(result['publishedBatchCount'],1)
            self.assertEqual(result['restored']['receipts'],
                             {'observation':11,'policy_review':2,'evaluation':1})
            self.assertFalse(result['restored']['activates_services'])
            receipt = read(ROOT/row['receipt'])
            spool = base/'spool'
            batch = spool/'batches'/row['batchId']
            copytree(ROOT/row['pack'],batch/'pack')
            (batch/'receipt.json').write_bytes((ROOT/row['receipt']).read_bytes())
            create(batch/'started.json',{key:receipt[key] for key in ('asOf','after','trigger')})
            (spool/'staging'/'retained-attempt').mkdir(parents=True)
            view = audit(ROOT,catalog,live_spool=spool)['liveComparison']
            self.assertEqual(view['unpublishedBatchIds'],[])
            self.assertEqual(view['stagingEntries'],1)
            self.assertEqual(view['registeredBatchCount'],0)
            next_export = seal_export(recovery/'ledger',recovery/'pack/archive',ROOT/catalog['seed']['pack'],
                                      catalog['seed']['manifestSha256'],spool,instant(receipt['asOf'])+timedelta(seconds=2),
                                      dict(unit=TIMER,invocationId='f'*32,timerRealtimeUsec=None))
            result = audit(ROOT,catalog,live_spool=spool)
            self.assertEqual(result['publishedThrough'],receipt['asOf'])
            self.assertEqual(result['liveComparison']['unpublishedBatchIds'],[next_export['latest']['batchId']])
            self.assertEqual(result['liveComparison']['sealedBatchCount'],2)
            self.assertEqual(result['liveComparison']['registeredBatchCount'],2)
            self.assertEqual(result['liveComparison']['stagingEntries'],1)

    def test_requested_cutoff_after_publication_does_not_restore(self):
        catalog = first_published_batch()
        published = audit(ROOT,catalog)
        ceiling = instant(published['publishedThrough'])
        with TemporaryDirectory() as temp:
            recovery = Path(temp)/'recovery'
            with self.assertRaisesRegex(ValueError,'later than verified public evidence'):
                audit(ROOT,catalog,destination=recovery,
                      audit_as_of=ceiling+timedelta(microseconds=1))
            self.assertFalse(recovery.exists())
            at_cutoff = audit(ROOT,catalog,destination=recovery,audit_as_of=ceiling)
            self.assertEqual(at_cutoff['publishedThrough'],published['publishedThrough'])
            observed = ceiling - timedelta(days=1)
            earlier = verify_session(ROOT,recovery,date(2026,11,27),at_cutoff['publishedThrough'],as_of=observed)
            self.assertEqual(earlier['status'],'after_requested_cutoff')
            self.assertEqual(earlier['asOf'],observed.isoformat())
            self.assertIsNone(earlier['decision'])
            future = verify_session(ROOT,recovery,date(2026,11,30),at_cutoff['publishedThrough'])
            self.assertEqual(future['status'],'after_publication_cutoff')
            self.assertIsNone(future['opening'])

    def test_public_evaluation_is_reproduced_only_when_its_archive_is_visible(self):
        catalog = first_published_batch()
        with TemporaryDirectory() as temp:
            recovery = Path(temp)/'recovery'
            published = audit(ROOT, catalog, destination=recovery)
            through = published['publishedThrough']
            latest = verify_published_evaluation(ROOT, recovery, through)
            self.assertEqual(latest['status'], 'reproduced')
            self.assertEqual(latest['report']['status'], 'observation_origin_pending')
            receipt = latest['receipt']
            ready = instant(receipt['archiveVerifiedAt'])
            archive = receipt['archiveSha256']
            before = verify_published_evaluation(ROOT, recovery, through,
                                                as_of=ready-timedelta(microseconds=1), archive=archive)
            self.assertEqual(before['status'], 'awaiting_evaluation')
            self.assertIsNone(before['report'])
            original = Path(temp)/'evaluation'
            at_ready = verify_published_evaluation(ROOT, recovery, through, as_of=ready, archive=archive,
                                                    restore_to=original)
            self.assertEqual(at_ready['report'], latest['report'])
            self.assertEqual(at_ready['receipt'], receipt)
            packet = read(original/receipt['path']/'records/evaluation.json')
            self.assertEqual(packet['report'], latest['report'])
            source_audit = at_ready['evaluationSourceAudit']
            self.assertEqual({row['path']:row['archivedSha256'] for row in source_audit['files']},packet['codeSha256'])
            for row in source_audit['files']:
                name = row['path']
                self.assertEqual(sha(original/name),row['archivedSha256'])
                current = sha(ROOT/name) if (ROOT/name).is_file() else None
                self.assertEqual(row['checkoutSha256'],current)
                self.assertEqual(row['matchesCheckout'],current==row['archivedSha256'])
            matching = {row['path'] for row in source_audit['files'] if row['matchesCheckout']}
            self.assertTrue({PROTOCOL,EXPERIMENT}.issubset(matching))
            self.assertEqual(source_audit['changedOrMissingFiles'],len(packet['codeSha256'])-len(matching))
            self.assertFalse(at_ready['evaluationRestore']['activates_services'])
            with self.assertRaisesRegex(ValueError,'destination must not exist'):
                verify_published_evaluation(ROOT, recovery, through, as_of=ready, archive=archive,
                                            restore_to=original)

            drift = Path(temp)/'checkout-with-different-experiment'
            (drift/EXPERIMENT).parent.mkdir(parents=True)
            (drift/EXPERIMENT).write_text('# changed',encoding='utf-8')
            (drift/PROTOCOL).write_bytes((ROOT/PROTOCOL).read_bytes())
            exact = Path(temp)/'exact-evidence-after-replay-failure'
            with self.assertRaisesRegex(ValueError,'Frozen experiment implementation differs'):
                verify_published_evaluation(drift, recovery, through, as_of=ready, archive=archive,
                                            restore_to=exact)
            self.assertEqual(sha(exact/EXPERIMENT),sha(original/EXPERIMENT))

    def test_label_replay_uses_original_evidence_cutoff_after_verified_publication(self):
        from observation_labels import label_window
        from seal_observation_labels import archive_label
        from etf_research.exchange_calendar import BASE_PATH

        day = date(2026, 11, 30)
        observed = instant('2026-12-04T20:15:01+08:00')
        ready = observed + timedelta(seconds=2)
        decision_id = '1'*32
        label_id = '2'*32
        relative = f'reports/research-decisions/{day}/{decision_id}'
        decision = dict(status='eligible_inputs', latest=dict(id=decision_id,
                        archiveSha256='3'*64, receiptSha256='4'*64))
        protocol = 'PROTOCOL_OBSERVATION_V1.md'
        with TemporaryDirectory() as tmp:
            root, store = Path(tmp)/'ledger', Path(tmp)/'store'
            (root/BASE_PATH).parent.mkdir(parents=True)
            for name in (BASE_PATH, protocol):
                (root/name).write_bytes((ROOT/name).read_bytes())
            (root/relative).mkdir(parents=True)
            window = label_window(root, day, observed)
            saved = dict(mode='scheduled_candidate', status='evidence_complete', entryDay=str(day),
                         sessions=[str(item) for item in window.sessions], anchorDay=str(window.anchor),
                         lastSession=str(window.last), notBefore='2026-12-04T16:00:00+08:00',
                         observedAt=observed.isoformat(), labels={'example': ['100000', '100500']},
                         gaps={}, decision=dict(path=relative, archiveSha256='3'*64, receiptSha256='4'*64))
            with (patch('seal_observation_labels.BINDINGS', (protocol,)),
                  patch('seal_observation_labels.now', return_value=ready),
                  patch('etf_research.evidence_archive.datetime') as clock):
                clock.now.return_value = ready
                original_receipt = archive_label(root, store, label_id, saved)
            accounting = dict(matchedCases=6, marksPerCase=6, verifiedAtCutoff=observed.isoformat())
            with (patch('observation_labels.assemble_label', return_value=saved) as assemble,
                  patch('observation_label_accounting_audit.reconcile_complete_payload',
                        return_value=accounting) as reconcile):
                before = verify_session_label(ROOT, root, store, day, ready-timedelta(microseconds=1), decision)
                self.assertEqual(before['status'], 'mature_unsealed')
                self.assertIsNone(before['reproducedPayload'])
                assemble.assert_not_called()
                reconcile.assert_not_called()
                at = verify_session_label(ROOT, root, store, day, ready+timedelta(days=1), decision)
                self.assertEqual(at['status'], 'evidence_complete')
                self.assertEqual(at['receipt']['archiveSha256'], original_receipt['archiveSha256'])
                self.assertEqual(at['reproducedPayload'], saved)
                self.assertEqual(at['accountingAudit'], accounting)
                reconcile.assert_called_once_with(ROOT,saved)
                assemble.assert_called_once_with(ROOT, root, store, day, observed, decision_folder=root/relative)
                assemble.return_value = dict(saved, labels={'example': ['100000', '100501']})
                with self.assertRaisesRegex(ValueError, 'label does not reproduce'):
                    verify_session_label(ROOT, root, store, day, ready, decision)

    def test_batch_replays_both_missing_and_complete_attempts_before_selecting_visible_label(self):
        from observation_labels import label_window
        from pack_observation_evidence import export, restore_ledger
        from seal_observation_labels import archive_label
        from etf_research.exchange_calendar import BASE_PATH

        day = date(2026, 11, 30)
        checked = instant('2026-12-04T20:15:00+08:00')
        complete_checked = checked + timedelta(minutes=1)
        seal_lag = timedelta(seconds=1)
        protocol = 'PROTOCOL_OBSERVATION_V1.md'
        decision_id = '1'*32
        relative = f'reports/research-decisions/{day}/{decision_id}'
        decision = dict(status='eligible_inputs', latest=dict(id=decision_id,
                        archiveSha256='3'*64, receiptSha256='4'*64))
        with TemporaryDirectory() as temp:
            top = Path(temp)
            root, store, project = top/'source', top/'store', top/'project'
            root.mkdir()
            project.mkdir()
            for name in (BASE_PATH, protocol):
                dest = root/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes((ROOT/name).read_bytes())
            (project/protocol).write_bytes((ROOT/protocol).read_bytes())
            create(root/'config/research_observation.json', {})
            window = label_window(root, day, checked)
            missing = dict(mode='scheduled_candidate', status='evidence_missing', entryDay=str(day),
                           sessions=[str(item) for item in window.sessions], anchorDay=str(window.anchor),
                           lastSession=str(window.last), notBefore='2026-12-04T16:00:00+08:00',
                           observedAt=checked.isoformat(), labels=None, gaps={'2026-12-04':'missing'},
                           decision=dict(path=relative, archiveSha256='3'*64, receiptSha256='4'*64))
            complete = dict(missing, status='evidence_complete', observedAt=complete_checked.isoformat(),
                            priceEvidenceVersion=2, labels={'fixture': ['100000', '100001']}, gaps={})
            for attempt, payload, at in (('a'*32, missing, checked), ('b'*32, complete, complete_checked)):
                ready = at + seal_lag
                with (patch('seal_observation_labels.BINDINGS', (protocol, BASE_PATH)),
                      patch('seal_observation_labels.now', return_value=ready),
                      patch('etf_research.evidence_archive.datetime') as clock):
                    clock.now.return_value = ready
                    archive_label(root, store, attempt, payload)

            batch='20261204T142000000000Z-aaaaaaaa'
            recovered=top/'recovered'
            pack=recovered/'pack'
            export(root, store, pack, complete_checked+seal_lag)
            empty_batch='20261204T121500000000Z-cccccccc'
            missing_batch='20261204T121501000000Z-dddddddd'
            lower=instant('2026-12-03T22:20:00+08:00')
            export(root, store, project/'empty', checked, after=lower)
            export(root, store, project/'missing', checked+seal_lag, after=lower)
            catalog={'batches':[dict(batchId=batch,pack='pack'),
                                dict(batchId=empty_batch,pack='empty'),
                                dict(batchId=missing_batch,pack='missing')]}
            copytree(pack,project/'pack')
            restored=recovered/'ledger'
            restore_ledger(pack,restored)
            def compute(project, root, store, entry, observed, *, decision_folder, allow_catchup=False):
                self.assertEqual((entry,decision_folder), (day,restored/relative))
                self.assertEqual(allow_catchup,observed==complete_checked)
                return missing if observed==checked else complete

            def select(root, store, entry, observed, *, planned):
                return decision if entry == day else {'status': 'missing'}

            accounting = dict(matchedCases=6, marksPerCase=6, verifiedAtCutoff=complete_checked.isoformat())
            with (patch('observation_decision_status.decision_row', side_effect=select),
                  patch('observation_labels.assemble_label', side_effect=compute) as assemble,
                  patch('observation_label_accounting_audit.reconcile_complete_payload',
                        return_value=accounting) as reconcile):
                empty=verify_label_batch(project,recovered,catalog,empty_batch)
                self.assertEqual(empty['reproduced'], 0)
                self.assertEqual(empty['windowCoverage']['newlyMatured'], [str(day)])
                self.assertEqual(empty['windowCoverage']['dueWithoutVerifiedAttempt'], [str(day)])
                self.assertEqual(empty['windowCoverage']['unresolved'][0]['status'], 'mature_unsealed')
                assemble.assert_not_called()
                incomplete=verify_label_batch(project,recovered,catalog,missing_batch)
                self.assertEqual(incomplete['reproduced'], 1)
                self.assertEqual(incomplete['windowCoverage']['dueWithoutVerifiedAttempt'], [])
                self.assertEqual(incomplete['windowCoverage']['unresolved'][0]['status'], 'evidence_missing')
                self.assertIsNone(incomplete['attempts'][0]['accountingAudit'])
                reconcile.assert_not_called()
                assemble.reset_mock()
                proof=verify_label_batch(project,recovered,catalog,batch)
                self.assertEqual((proof['reproduced'],proof['complete'],proof['missing']), (2,1,1))
                self.assertEqual(proof['windowCoverage']['counts']['ready'], 1)
                self.assertEqual(proof['windowCoverage']['unresolved'], [])
                self.assertEqual(proof['attempts'][0]['gaps'], missing['gaps'])
                self.assertIsNone(proof['attempts'][0]['accountingAudit'])
                self.assertEqual(proof['attempts'][1]['accountingAudit'],accounting)
                reconcile.assert_called_once_with(project,complete)
                visible=proof['visible'][0]
                self.assertEqual(visible['selectedArchiveSha256'],proof['attempts'][1]['archiveSha256'])
                self.assertEqual(visible['readyAt'], (complete_checked+seal_lag).isoformat())
                self.assertEqual([args.args[4] for args in assemble.call_args_list], [checked,complete_checked])
                reconcile.side_effect = ValueError('Independent cash and price marks disagree with the sealed label')
                with self.assertRaisesRegex(ValueError,'Label batch attempt did not reproduce .*Independent cash'):
                    verify_label_batch(project,recovered,catalog,batch)
                assemble.side_effect=lambda *_args, **_kwargs: dict(missing,gaps={})
                with self.assertRaisesRegex(ValueError,'does not reproduce at its original cutoff'):
                    verify_label_batch(project,recovered,catalog,batch)
            with self.assertRaisesRegex(ValueError,'not present in the verified catalog'):
                verify_label_batch(project,recovered,catalog,'20261204T142000000000Z-bbbbbbbb')

    def test_financing_timing_uses_dated_responses_and_excludes_later_absence(self):
        day = date(2026,11,30)
        records, replies = [], {}

        def attempt(start, finish, response, *, identity, status, http, scheduled, verified=False):
            receipt = dict(archive=identity, archiveVerifiedAt=finish)
            view = dict(archiveSha256=identity, archivedAt=finish, scheduled=scheduled,
                        qualificationEvidence={'timer':{'state':'scheduled_slot_verified' if scheduled else 'manual',
                                                        'plannedAt':start if scheduled else None}},
                        sources={'etf':{}, 'market':{'margin':{'status':'verified' if verified else 'unknown',
                                                              'readyAt':finish if verified else None}}})
            records.append((receipt,dict(startedAt=start,view=view)))
            replies[identity]=dict(requests=[dict(source='margin',httpStatus=http,state=status,
                                                   expectedDates=['2026-11-27',str(day)],
                                                   returnedDates=['2026-11-27'],receivedAt=response,
                                                   request='margin',rowCount=1,sha256='0'*64)])

        attempt('2026-11-30T19:40:00+08:00','2026-11-30T19:40:10+08:00','2026-11-30T19:40:05+08:00',
                identity='evening',status='date_mismatch',http=200,scheduled=True)
        attempt('2026-12-01T07:30:00+08:00','2026-12-01T07:30:10+08:00','2026-12-01T07:30:05+08:00',
                identity='timeout',status='response_unavailable',http=0,scheduled=False)
        attempt('2026-12-01T08:25:00+08:00','2026-12-01T08:25:10+08:00','2026-12-01T08:25:05+08:00',
                identity='morning',status='dates_present',http=200,scheduled=True,verified=True)
        attempt('2026-12-01T08:30:00+08:00','2026-12-01T08:30:10+08:00','2026-12-01T08:30:05+08:00',
                identity='after',status='date_mismatch',http=200,scheduled=False)

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            create(root/'ledger/config/research_observation.json', {'observationEarliestDate':str(day)})
            with (patch('observation_status.expected_days',return_value=((day,date(2026,12,1)),None)),
                  patch('observation_status.archive_index',return_value=({str(day):records},{})),
                  patch('observation_status.view_attempt',side_effect=lambda receipt, record: record['view']),
                  patch('observation_status.latest_source_evidence',side_effect=lambda store, receipt: replies[receipt['archive']])):
                result=margin_timing(root,'2026-12-01T09:00:00+08:00')['days'][0]
            self.assertEqual(result['firstScheduledVerified']['archiveSha256'],'morning')
            self.assertEqual(result['firstScheduledVerified']['status'],'on_time')
            self.assertEqual(result['lastResponseMissingDate']['margin']['archiveSha256'],'evening')

    def test_deleted_tail_and_changed_receipt_are_rejected(self):
        current = first_published_batch()
        broken = deepcopy(current)
        broken['batches'] = []
        with self.assertRaisesRegex(ValueError,'head does not match'):
            audit(ROOT,broken)
        broken = deepcopy(current)
        broken['batches'][0]['receiptSha256'] = '0'*64
        with self.assertRaisesRegex(ValueError,'Public batch receipt changed'):
            audit(ROOT,broken)

    def test_correct_receipt_hash_cannot_replace_previous_manifest_reference(self):
        catalog = first_published_batch()
        row = catalog['batches'][0]
        receipt = read(ROOT/row['receipt'])
        with TemporaryDirectory() as temp:
            root = Path(temp)
            copytree(ROOT/catalog['seed']['pack'],root/catalog['seed']['pack'])
            copytree(ROOT/row['pack'],root/row['pack'])
            path = root/row['receipt']
            create(path,dict(receipt,previousManifestSha256='0'*64))
            row['receiptSha256'] = sha(path)
            with self.assertRaisesRegex(ValueError,'Broken export chain'):
                audit(root,catalog)
