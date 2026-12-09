from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from observation_public_readback import (
    BRANCH_REF, CATALOG, PREFIX, compare_git_blobs, evidence_inventory_sha256, proof_path, public_evidence,
    public_readback_selection, verify_fetched_objects, verify_public_readback,
)
from observation_status import attempt_evidence, report
from etf_research.evidence_archive import object_path, public_catalog_history_path
from etf_research.observation_slots import CALENDAR, TIMER
from etf_research.publication import create, encoded, read, sha
from pack_observation_evidence import restore_ledger
from sync_observation_public_catalog import sync

PROOF = ROOT/'reports/2026-11-27-observation-launch'
OBSERVED = datetime.fromisoformat('2026-11-27T17:10:00+08:00')


class ObservationStatusTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Path(folder.name)
        (self.store/'snapshots').mkdir()
        for manifest in PROOF.glob('archive-*.json'):
            (self.store/'snapshots'/manifest.name.removeprefix('archive-')).write_bytes(manifest.read_bytes())

    def test_live_shape_compares_attempts_and_excludes_manual_complete(self):
        status = report(ROOT,self.store,observed=OBSERVED)
        self.assertEqual(status['counts'],dict(expected=1,archived=1,qualified=0,missing=0))
        self.assertIsNone(status['firstQualifiedArchive'])
        self.assertIsNone(status['latestQualifiedEvidence'])
        self.assertEqual([day['day'] for day in status['sessions']],['2026-11-27','2026-11-26'])
        detail = report(ROOT,self.store,day='2026-11-27',observed=OBSERVED)['session']
        self.assertEqual(detail['archivedAttempts'],2)
        self.assertEqual(detail['status'],'partial')
        self.assertTrue(all(row['scheduled'] for row in detail['attempts']))
        fields = detail['latest']['sources']
        self.assertEqual(fields['market']['turnover']['cny'],'930379000000.00')
        self.assertEqual(fields['market']['margin']['status'],'unknown')
        self.assertIsNone(fields['etf']['511010']['featureReadyAt'])
        evidence=detail['latest']['qualificationEvidence']
        self.assertEqual(evidence['timer']['state'],'manager_clock_unavailable')
        self.assertIn('margin',evidence['missingSources'])
        self.assertIn('511010',evidence['missingSources'])

    def test_git_readback_checks_fetched_branch_membership_and_exact_bytes(self):
        path = self.store/'data.json'
        path.write_bytes(b'published bytes\n')
        commit, tip = 'a'*40, 'b'*40
        replies = [b'https://github.com/weiaijie/blog.git\n',b'',tip.encode()+b'\n']
        checks = 'observation_public_readback.subprocess.'
        with (patch(checks+'check_output',side_effect=replies) as git, patch(checks+'run') as status,
              patch('observation_public_readback.compare_git_blobs') as compare):
            status.return_value.returncode = 0
            observed = verify_fetched_objects(self.store,commit,['data.json'],'origin')
            self.assertEqual(observed['readbackBranchTip'],tip)
            self.assertIn(BRANCH_REF,git.call_args_list[1].args[0])
            compare.assert_called_once_with(self.store,commit,['data.json'],None)
        with patch(checks+'check_output',side_effect=replies), patch(checks+'run') as status:
            status.return_value.returncode = 1
            with self.assertRaisesRegex(ValueError,'not in the fetched'):
                verify_fetched_objects(self.store,commit,['data.json'],'origin')

    def test_git_batch_reads_full_blobs_and_rejects_an_omitted_or_changed_object(self):
        def git(*args):
            return subprocess.check_output(['git','-C',str(self.store),*args])

        git('init','-q')
        present, missing = 'pack/archive/objects/present', 'pack/archive/objects/omitted'
        original = b'header\0\r\n'+b'research\n'*46000
        path = self.store/PREFIX/present
        path.parent.mkdir(parents=True)
        path.write_bytes(original)
        git('-c','core.autocrlf=false','add','--',PREFIX)
        git('-c','user.name=ETF Test','-c','user.email=etf-test@example.com','commit','-qm','fixture')
        commit = git('rev-parse','HEAD').decode().strip()
        matching = {present:sha256(original).hexdigest()}
        compare_git_blobs(self.store,commit,[present],matching)
        with self.assertRaisesRegex(ValueError,'read-back differs: '+present):
            compare_git_blobs(self.store,commit,[present],{present:'0'*64})
        with self.assertRaisesRegex(ValueError,'read-back differs: '+missing):
            compare_git_blobs(self.store,commit,[present,missing],{**matching,missing:'0'*64})

    def test_public_readback_does_not_skip_manifest_leaf_objects(self):
        root = self.store
        seed, batch = 'reports/exports/seed', 'reports/exports/batch/pack'
        leaf = 'archive/objects/aa/example'
        for pack in (seed,batch):
            create(root/pack/'index.json',dict(schemaVersion=1))
            create(root/pack/'manifest.json',{'index.json':sha(root/pack/'index.json'), leaf:'e'*64})
        receipt = 'reports/exports/batch/receipt.json'
        create(root/receipt,dict(batchId='batch',asOf=OBSERVED.isoformat(),sealedAt=OBSERVED.isoformat(),
                                 packManifestSha256=sha(root/batch/'manifest.json')))
        create(root/CATALOG,dict(schemaVersion=1,seed=dict(pack=seed,manifestSha256=sha(root/seed/'manifest.json')),
                                 batches=[dict(batchId='batch',pack=batch,receipt=receipt,receiptSha256=sha(root/receipt))],
                                 head=dict(batchId='batch',manifestSha256=sha(root/batch/'manifest.json'))))
        with (patch('audit_observation_repository.audit'),
              patch('observation_public_readback.verify_fetched_objects',return_value={}) as fetch):
            result = verify_public_readback(root,'a'*40,None,git_remote='origin')
            self.assertEqual(fetch.call_args.kwargs['expected_hashes'][batch+'/'+leaf],'e'*64)
            self.assertEqual(fetch.call_args.kwargs['expected_hashes'][seed+'/'+leaf],'e'*64)
            self.assertEqual(result['filesReadBack'],8)
            self.assertEqual(result['readbackScope'],'complete_evidence_chain')
            self.assertEqual(result['inventorySha256'],
                             evidence_inventory_sha256(fetch.call_args.kwargs['expected_hashes']))
            path = root/proof_path(result['catalogSha256'])
            create(path,result)
            observed = datetime.fromisoformat(result['verifiedAt'])
            selected, catalog = public_readback_selection(root,observed)
            self.assertEqual(selected['inventorySha256'],result['inventorySha256'])
            self.assertEqual(catalog,read(root/CATALOG))
            for changes in (dict(filesReadBack=9), dict(inventorySha256='0'*64)):
                path.write_bytes(encoded(dict(result,**changes)))
                with self.assertRaisesRegex(ValueError,'inventory differs'):
                    public_readback_selection(root,observed)
                with tempfile.TemporaryDirectory() as directory:
                    runtime = Path(directory)
                    with self.assertRaisesRegex(ValueError,'inventory differs'):
                        sync(root,runtime)
                    self.assertEqual(list(runtime.iterdir()),[])
            with patch('observation_public_readback.readback_time',
                       return_value={'verifiedAt':'2026-11-27T17:09:59+08:00'}):
                with self.assertRaisesRegex(ValueError,'precedes the Ubuntu archive seal'):
                    verify_public_readback(root,'a'*40,None,git_remote='origin',clock_host='ubuntu-server')

    def test_public_readback_respects_verification_time_and_local_hashes(self):
        project = self.store
        cutoff = '2026-11-30T14:20:00+00:00'
        verified = '2026-12-04T05:40:00+00:00'
        batch_id = '20261130T142000650615Z-d18208b9'
        pack = 'reports/pack'
        manifest = project/pack/'manifest.json'
        create(manifest, {})
        receipt = project/'reports/receipt.json'
        create(receipt, dict(batchId=batch_id, asOf=cutoff, sealedAt='2026-11-30T14:20:06+00:00',
                             packManifestSha256=sha(manifest)))
        catalog = project/CATALOG
        create(catalog, dict(schemaVersion=1, head=dict(batchId=batch_id, manifestSha256=sha(manifest)),
                             batches=[dict(batchId=batch_id, pack=pack, receipt='reports/receipt.json',
                                           receiptSha256=sha(receipt))]))
        check_at = datetime.fromisoformat(verified)
        self.assertEqual(public_evidence(project, check_at), dict(status='awaiting_readback'))
        create(project/proof_path(sha(catalog)), dict(schemaVersion=1, commit='a'*40,
               verifiedAt=verified, through=cutoff, catalogSha256=sha(catalog), manifestSha256=sha(manifest),
               batchCount=1, batchId=batch_id, filesReadBack=6))
        self.assertEqual(public_evidence(project, check_at - timedelta(microseconds=1)),
                         dict(status='awaiting_readback'))
        now = public_evidence(project, check_at)
        self.assertEqual((now['status'], now['through'], now['batchCount']), ('verified', cutoff, 1))
        self.assertEqual((now['readbackScope'],now['filesReadBack']),('catalog_manifests',6))
        self.assertIn('a'*40, now['catalogUrl'])
        manifest.write_text('modified', encoding='utf-8')
        self.assertEqual(public_evidence(project, check_at), dict(status='unverified'))
        catalog.write_text('{}', encoding='utf-8')
        self.assertEqual(public_evidence(project, check_at), dict(status='awaiting_readback'))

    def test_advanced_catalog_keeps_the_previously_verified_cutoff(self):
        project = self.store
        rows = []
        seed = {'pack': 'reports/seed', 'manifestSha256': '0'*64}
        first_verified = datetime.fromisoformat('2026-12-04T05:40:00+00:00')
        current_verified = first_verified + timedelta(minutes=1)
        for index, verified in enumerate((first_verified, current_verified), start=1):
            batch = f'2026113{index-1}T142000650615Z-d18208b9'
            through = f'2026-12-0{index}T14:20:00+00:00'
            pack = f'reports/pack-{index}'
            manifest = project/pack/'manifest.json'
            create(manifest, {'batch': index})
            receipt = f'reports/receipt-{index}.json'
            create(project/receipt, dict(batchId=batch, asOf=through, sealedAt=through,
                                         packManifestSha256=sha(manifest)))
            rows.append(dict(batchId=batch, pack=pack, receipt=receipt, receiptSha256=sha(project/receipt)))
            path = project/CATALOG
            body = dict(schemaVersion=1, seed=seed, head=dict(batchId=batch, manifestSha256=sha(manifest)),
                        batches=rows)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(encoded(body))
            key = sha(path)
            create(project/proof_path(key), dict(schemaVersion=1, commit='a'*40, verifiedAt=verified.isoformat(),
                   through=through, catalogSha256=key, manifestSha256=sha(manifest), batchCount=index, batchId=batch))
            if index == 1:
                create(project/public_catalog_history_path(key), body)
        earlier = public_evidence(project, first_verified - timedelta(microseconds=1))
        self.assertEqual(earlier, dict(status='awaiting_readback'))
        self.assertEqual(public_evidence(project, first_verified)['batchCount'], 1)
        self.assertEqual(public_evidence(project, current_verified - timedelta(microseconds=1))['batchCount'], 1)
        self.assertEqual(public_evidence(project, current_verified)['batchCount'], 2)

    def test_verified_clock_and_data_gaps_are_independent(self):
        planned=datetime.fromisoformat('2026-11-28T08:34:00+08:00')
        trigger=dict(unit=TIMER,invocationId='a'*32,
                     managerTimer=dict(calendar=sorted(CALENDAR),lastTriggerUsec=int(planned.timestamp()*1_000_000)),
                     managerTimerCheckedAt=planned.isoformat(),managerTimerError=None)
        result=dict(startedAt=(planned+timedelta(seconds=1)).isoformat(),trigger=trigger)
        streams=dict(policy={'status':'archived'},etf={'510300':{'status':'verified_estimate'},
                     '511010':{'status':'verified_estimate'}},
                     market={'turnover':{'status':'verified'},'margin':{'status':'unknown'}})
        verified=attempt_evidence(result,streams)
        self.assertEqual(verified['timer']['state'],'scheduled_slot_verified')
        self.assertEqual(verified['timer']['plannedAt'],planned.isoformat())
        self.assertEqual(verified['missingSources'],['margin'])
        late=attempt_evidence(dict(result,startedAt=(planned+timedelta(minutes=1)).isoformat()),streams)
        self.assertEqual(late['timer']['state'],'scheduled_slot_unverified')
        self.assertIsNone(late['timer']['plannedAt'])
        self.assertEqual(late['timer']['recordedTriggerAt'],planned.isoformat())
        manual=attempt_evidence(dict(result,trigger=None),None)
        self.assertEqual(manual['timer']['state'],'manual')
        self.assertIsNone(manual['missingSources'])

    def test_source_gaps_are_classified_from_archived_objects(self):
        day = '2026-11-27'
        head = '20261127T115450Z-c4c154d1'
        ledger = ROOT/'reports/research-observation'
        identity = read(ledger/'archives'/day/(head+'.json'))['archive']
        proof = ROOT/'reports/2026-11-27-policy-runtime/archive-proofs/snapshots'/(identity+'.json')
        snapshot = self.store/'snapshots'/(identity+'.json')
        snapshot.write_bytes(proof.read_bytes())
        prefix = f'reports/research-observation/runs/{day}/{head}/inputs/'
        for name,entry in read(snapshot)['files'].items():
            if name.startswith(prefix):
                obj = object_path(self.store,entry['sha256'])
                obj.parent.mkdir(parents=True,exist_ok=True)
                obj.write_bytes((ROOT/name).read_bytes())
        def evidence():
            row = report(ROOT,self.store,day=day,observed=datetime.fromisoformat(day+'T20:00:00+08:00'))['session']
            self.assertEqual(row['status'],'partial')
            self.assertEqual(row['latestSourceEvidence']['archiveSha256'],identity)
            return {e['request']:e for e in row['latestSourceEvidence']['requests']}

        rows = evidence()
        self.assertEqual(rows['shares_20261127']['state'],'empty_response')
        self.assertEqual(rows['shares_20261127']['httpStatus'],200)
        self.assertEqual(rows['nav_510300']['returnedDates'],['2026-11-26',day])
        self.assertEqual(rows['nav_511010_20261130']['httpStatus'],404)
        self.assertEqual(rows['nav_511010_20261130']['state'],'response_unavailable')
        self.assertEqual(rows['nav_511010_20261130']['expectedDates'],[day])
        self.assertEqual(rows['margin']['state'],'date_mismatch')
        self.assertEqual(rows['margin']['returnedDates'],['2026-11-26'])
        self.assertEqual(rows['detail_20261127_1']['rowCount'],0)
        self.assertEqual(rows['detail_20261127_2']['rowCount'],0)
        object_path(self.store,rows['margin']['sha256']).write_bytes(b'bad hash')
        self.assertEqual(evidence()['margin']['state'],'unverified')

    def test_as_of_distinguishes_future_running_and_archived_attempts(self):
        pack=ROOT/'reports/2026-11-27-portable-observation/pack'
        day='2026-11-27'
        latest='20261127T115450Z-c4c154d1'
        ledger=self.store/'restored'
        restore_ledger(pack,ledger)
        folder=ledger/'reports/research-observation/runs'/day/latest
        started=datetime.fromisoformat(read(folder/'started.json')['startedAt'])
        archive=read(ledger/'reports/research-observation/archives'/day/(latest+'.json'))
        ready=datetime.fromisoformat(archive['archiveVerifiedAt'])
        before=report(ledger,pack/'archive',day=day,observed=started-timedelta(seconds=1))['session']
        self.assertEqual(before['latest']['id'],'20261127T114000Z-18f4f01f')
        self.assertEqual(before['archivedAttempts'],8)
        self.assertEqual(before['issues'],[])
        running=report(ledger,pack/'archive',day=day,observed=started)['session']
        self.assertEqual(running['issues'],[dict(id=latest,status='pending_archive')])
        self.assertEqual(running['latestSourceEvidence']['archiveSha256'],before['latest']['archiveSha256'])
        verified=report(ledger,pack/'archive',day=day,observed=ready)['session']
        self.assertEqual(verified['archivedAttempts'],9)
        self.assertEqual(verified['latest']['id'],latest)
        self.assertEqual(verified['latestSourceEvidence']['archiveSha256'],archive['archive'])
        self.assertEqual(verified['issues'],[])

    def test_missing_record_separate_from_unverified_archive(self):
        path = ROOT/'reports/research-observation/archives/2026-11-27'
        for receipt in path.glob('*.json'):
            identity = read(receipt)['archive']
            (self.store/'snapshots'/(identity+'.json')).write_text('bad digest',encoding='utf-8')
        detail = report(ROOT,self.store,day='2026-11-27',observed=OBSERVED)['session']
        self.assertEqual(detail['status'],'unverified')
        self.assertEqual(detail['attempts'],[])
        missing = report(ROOT,self.store,day='2026-11-30',
                        observed=datetime.fromisoformat('2026-11-30T18:00:00+08:00'))['session']
        self.assertEqual(missing['status'],'missing')

    def test_missing_collection_keeps_waiting_separate_from_past_cutoff(self):
        day = '2026-11-30'
        for at, state, awaiting, late in (
            ('2026-11-30T19:39:59+08:00','awaiting_first_poll',1,0),
            ('2026-11-30T19:40:00+08:00','awaiting_cutoff',1,0),
            ('2026-12-01T08:54:59+08:00','awaiting_cutoff',1,0),
            ('2026-12-01T08:55:00+08:00','missing_after_cutoff',0,1),
        ):
            with self.subTest(at=at):
                observed = datetime.fromisoformat(at)
                overview = report(ROOT,self.store,observed=observed)
                self.assertEqual(overview['counts']['missing'],1)
                self.assertEqual(overview['missingCollectionCounts'],
                                 dict(awaiting=awaiting,afterCutoff=late,cutoffUnknown=0))
                detail = report(ROOT,self.store,day=day,observed=observed)['session']
                self.assertEqual(detail['status'],'missing')
                self.assertEqual(detail['missingCollectionWindow'],dict(
                    state=state,firstPollAt=day+'T19:40:00+08:00',
                    cutoffAt='2026-12-01T08:55:00+08:00'))

    def test_missing_collection_does_not_guess_next_year_cutoff(self):
        day = '2026-12-31'
        observed = datetime.fromisoformat('2027-01-04T10:00:00+08:00')
        detail = report(ROOT,self.store,day=day,observed=observed)['session']
        self.assertEqual(detail['missingCollectionWindow'],dict(
            state='cutoff_unknown',firstPollAt=day+'T19:40:00+08:00',cutoffAt=None))

    def test_qualification_uses_first_archive_completion(self):
        stamp = '2026-12-01T02:30:00+00:00'
        rec = dict(id='first',forwardEligible=True,session='2026-11-27',
                   archiveVerifiedAt=stamp,archive='a'*64,phase='complete',
                   trigger=None,attempt='x/first',resultSha256='b'*64)
        body = dict(startedAt=stamp,finishedAt=stamp,coverage=None,errors={},trigger=None)
        origin = dict(date='2026-12-01',archiveVerifiedAt=stamp,
                      receiptPath='reports/research-observation/archives/2026-11-27/first.json',
                      archiveSha256=rec['archive'])
        with patch('observation_status.archive_index',return_value=({'2026-11-27':[(rec,body)]},{})), \
             patch('observation_status.first_archive',return_value=origin):
            result = report(ROOT,self.store,observed=datetime.fromisoformat('2026-12-01T17:00:00+08:00'))
        self.assertEqual(result['counts']['qualified'],1)
        self.assertEqual(result['firstQualifiedArchive']['date'],'2026-12-01')
        self.assertEqual(result['firstQualifiedArchive']['session'],'2026-11-27')
        self.assertEqual(result['firstQualifiedArchive']['midtermOn'],'2027-06-01')
        self.assertEqual(result['firstQualifiedArchive']['finalOn'],'2027-12-01')
        self.assertEqual(result['latestQualifiedEvidence'],dict(
            session='2026-11-27',archivedAt=stamp,archiveSha256=rec['archive'],
            status='unverified',values=None))

    def test_unconfirmed_year_preserves_known_previous_days(self):
        observed = datetime.fromisoformat('2027-01-05T18:00:00+08:00')
        overview = report(ROOT,self.store,observed=observed)
        self.assertEqual(overview['calendarUnknownYear'],2027)
        self.assertTrue(overview['calendarThrough'].startswith('2026-12-'))
        self.assertEqual(report(ROOT,self.store,day='2027-01-05',observed=observed)['session']['status'],
                         'calendar_unknown')
