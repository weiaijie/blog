from datetime import datetime, timedelta
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from backup_independent_observations import backup, export_completion, recover, recovery_preflight
from etf_research.evidence_archive import restore_preflight
from etf_research.publication import atomic, lock, read, sha
from pack_observation_evidence import merge_packs, restore_ledger, verify
from run_observation_export import PUBLISHED, SERVICE, TIMER, capture_export_clock, chain, register_existing, seal_export

SEED=ROOT/'reports/2026-11-27-portable-observation/pack'
DELTA=ROOT/'reports/2026-11-27-after-filing/pack'
CUTOFF=datetime.fromisoformat('2026-11-27T22:07:00+08:00')
TRIGGER=dict(unit=TIMER,invocationId='e'*32,timerRealtimeUsec=None)


class ObservationExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary=TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        base=Path(temporary.name)
        merged=base/'merged'
        merge_packs([SEED,DELTA],merged)
        cls.ledger=base/'ledger'
        restore_ledger(merged,cls.ledger)
        cls.store=merged/'archive'
        cls.seed_sha=sha(SEED/'manifest.json')

    def publish(self,spool,cutoff=CUTOFF):
        return seal_export(self.ledger,self.store,SEED,self.seed_sha,spool,cutoff,TRIGGER)

    def test_recovery_capture_includes_live_receipts_ahead_of_the_night_export(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            spool, target = base/'spool', base/'backup'
            before = datetime.fromisoformat(verify(SEED)['asOf'])+timedelta(seconds=1)
            night = self.publish(spool, before)
            self.assertEqual(night['latest']['receipts'],{})
            with self.assertRaisesRegex(ValueError, 'different filesystem'):
                backup(self.ledger,self.store,spool,SEED,self.seed_sha,target,CUTOFF)
            self.assertFalse(target.exists())

            env = dict(MONITOR_UNIT=SERVICE, MONITOR_SERVICE_RESULT='success', MONITOR_EXIT_CODE='exited',
                       MONITOR_EXIT_STATUS='0', MONITOR_INVOCATION_ID=TRIGGER['invocationId'])
            trigger = export_completion(SERVICE,env)
            with self.assertRaisesRegex(ValueError,'successful systemd export'):
                export_completion(SERVICE,dict(env,MONITOR_EXIT_STATUS='1'))
            # The isolated test models a separate volume without mounting another filesystem.
            with patch('backup_independent_observations.require_separate_volume'):
                with self.assertRaisesRegex(ValueError,'did not seal the current batch'):
                    backup(self.ledger,self.store,spool,SEED,self.seed_sha,target,CUTOFF,
                           trigger=dict(trigger,invocationId='a'*32))
                saved = backup(self.ledger,self.store,spool,SEED,self.seed_sha,target,CUTOFF,trigger=trigger)
                repeated = backup(self.ledger,self.store,spool,SEED,self.seed_sha,target,CUTOFF,trigger=trigger)
            self.assertEqual(repeated['new_objects'],0)
            self.assertEqual(saved['nightExports']['manifestSha256'],night['manifestSha256'])
            self.assertGreater(saved['livePack']['receipts']['observation'],verify(SEED)['receipts']['observation'])
            destination = base/'restored'
            snapshot = saved['snapshot']
            pack_only = restore_preflight(target,snapshot,destination)
            plan = recovery_preflight(target,snapshot,destination)
            self.assertFalse(destination.exists())
            self.assertEqual(plan['snapshotFiles'],pack_only['verified_files'])
            self.assertGreater(plan['ledgerFiles'],0)
            self.assertEqual(plan['logical_bytes'],pack_only['logical_bytes']+plan['ledgerLogicalBytes'])
            self.assertGreater(plan['required_inodes'],pack_only['required_inodes'])
            if plan['block_bytes'] is not None:
                self.assertGreater(plan['estimated_bytes_with_directory_blocks'],plan['estimated_file_bytes'])
            limited = dict(available_bytes=pack_only['estimated_bytes_with_directory_blocks'] or pack_only['logical_bytes'],
                           available_inodes=plan['required_inodes'],block_bytes=pack_only['block_bytes'])
            with patch('etf_research.evidence_archive.target_capacity',return_value=limited):
                with self.assertRaisesRegex(ValueError,'space for backup and ledger restore'):
                    recover(target,snapshot,destination)
            self.assertFalse(destination.exists())
            limited.update(available_bytes=plan['available_bytes'],available_inodes=pack_only['required_inodes'])
            with patch('etf_research.evidence_archive.target_capacity',return_value=limited):
                with self.assertRaisesRegex(ValueError,'inodes for backup and ledger restore'):
                    recover(target,snapshot,destination)
            self.assertFalse(destination.exists())
            recovered = recover(target,snapshot,destination)
            ledger_files = [item for item in (destination/'ledger').rglob('*') if item.is_file()]
            self.assertEqual(plan['ledgerFiles'],len(ledger_files))
            self.assertEqual(plan['ledgerLogicalBytes'],sum(item.stat().st_size for item in ledger_files))
            self.assertEqual(recovered['nightExports'],saved['nightExports'])
            self.assertEqual(recovered['nightReceiptCoverage'],saved['nightReceiptCoverage'])
            self.assertEqual(recovered['nightReceiptCoverage']['liveOnlyReceipts'],1)
            self.assertEqual(recovered['exportTrigger'],dict(trigger,batchId=night['latest']['batchId']))
            self.assertEqual(recovered['restored']['receipts'],saved['livePack']['receipts'])
            self.assertFalse(recovered['restored']['activates_services'])

    def test_backup_rejects_missing_previously_exported_receipt(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            spool, target = base/'spool', base/'backup'
            sealed = self.publish(spool)
            pack = spool/'batches'/sealed['latest']['batchId']/'pack'
            receipt, = read(pack/'index.json')['receipts']
            self.assertEqual(receipt['kind'],'observation')
            shortened = base/'shortened-ledger'
            restore_ledger(SEED, shortened)
            self.assertFalse((shortened/receipt['receipt']).exists())
            with patch('backup_independent_observations.require_separate_volume'):
                with self.assertRaisesRegex(ValueError,'Night export receipt missing from the live pack'):
                    backup(shortened,self.store,spool,SEED,self.seed_sha,target,CUTOFF)
            # Reproduce an older writer that accepted the two packets independently.
            with (patch('backup_independent_observations.require_separate_volume'),
                  patch('backup_independent_observations.verify_night_receipts',return_value={})):
                legacy = backup(shortened,self.store,spool,SEED,self.seed_sha,target,CUTOFF)
            with self.assertRaisesRegex(ValueError,'Night export receipt missing from the live pack'):
                recover(target,legacy['snapshot'],base/'restored')

    def test_single_batch_is_verified_and_same_invocation_cannot_append(self):
        with TemporaryDirectory() as temporary:
            spool=Path(temporary)/'export'
            result=self.publish(spool)
            self.assertEqual(result['status'],'sealed')
            self.assertEqual(result['batchCount'],1)
            self.assertEqual(result['latest']['receipts'],{'observation':1})
            pack=spool/'batches'/result['latest']['batchId']/'pack'
            self.assertEqual(verify(pack)['after'],result['seedAsOf'])
            self.assertEqual(self.publish(spool,CUTOFF+timedelta(seconds=1))['status'],'already_sealed')
            self.assertEqual(chain(SEED,self.seed_sha,spool)['batchCount'],1)
            following=seal_export(self.ledger,self.store,SEED,self.seed_sha,spool,
                                  CUTOFF+timedelta(seconds=2),dict(TRIGGER,invocationId='f'*32))
            self.assertEqual(following['batchCount'],2)
            self.assertEqual(following['latest']['receipts'],{})
            self.assertEqual(following['latest']['after'],result['through'])

    def timed_trigger(self):
        clock = int(CUTOFF.timestamp())*1_000_000-80_000
        return dict(TRIGGER, timerRealtimeUsec=clock-86_400_000_000,
                    manager_clock=dict(timer=TIMER, service=SERVICE, invocation_id=TRIGGER['invocationId'],
                                       last_trigger_usec=clock, start_limit_interval_usec=10_000_000),
                    manager_clock_checked_at=(CUTOFF+timedelta(milliseconds=20)).isoformat(),
                    manager_clock_error=None)

    def test_manager_clock_binds_export_and_preserves_stale_environment_time(self):
        with TemporaryDirectory() as temporary:
            spool=Path(temporary)/'export'
            trigger=self.timed_trigger()
            result=seal_export(self.ledger,self.store,SEED,self.seed_sha,spool,CUTOFF,trigger)
            self.assertEqual(result['latest']['asOf'],CUTOFF.isoformat())
            self.assertEqual(chain(SEED,self.seed_sha,spool,full=True)['latest']['trigger'],trigger)
            self.assertLess(trigger['timerRealtimeUsec'],trigger['manager_clock']['last_trigger_usec'])

    def test_bad_manager_invocation_cannot_enter_export_chain(self):
        with TemporaryDirectory() as temporary:
            spool=Path(temporary)/'export'
            trigger=self.timed_trigger()
            trigger['manager_clock']['invocation_id']='1'*32
            with self.assertRaisesRegex(ValueError,'does not prove this invocation'):
                seal_export(self.ledger,self.store,SEED,self.seed_sha,spool,CUTOFF,trigger)
            status=chain(SEED,self.seed_sha,spool)
            self.assertEqual(status['batchCount'],0)
            self.assertEqual(status['stagedAttempts'],1)
            self.assertEqual(self.publish(spool)['batchCount'],1)

    def test_unconfirmed_manager_clock_preserves_the_export_and_raw_value(self):
        with TemporaryDirectory() as temporary:
            spool=Path(temporary)/'export'
            fixture=self.timed_trigger()
            fields={k:v for k,v in fixture.items() if k.startswith('manager_clock')}
            fields['manager_clock']['last_trigger_usec']-=86_400_000_000
            with patch('run_observation_export.capture_service_clock', return_value=fields):
                trigger=capture_export_clock(TRIGGER,CUTOFF)
            self.assertIsNone(trigger['manager_clock'])
            self.assertEqual(trigger['manager_clock_error'],'UnconfirmedActivation')
            self.assertEqual(trigger['unconfirmed_manager_clock']['invocation_id'],TRIGGER['invocationId'])
            result=seal_export(self.ledger,self.store,SEED,self.seed_sha,spool,CUTOFF,trigger)
            self.assertEqual(chain(SEED,self.seed_sha,spool,full=True)['latest']['trigger'],result['latest']['trigger'])

    def test_failure_preserves_staging_and_retries_same_boundary(self):
        with TemporaryDirectory() as temporary:
            spool=Path(temporary)/'export'
            with patch('run_observation_export.export',side_effect=OSError('test interrupted')):
                with self.assertRaisesRegex(OSError,'test interrupted'):
                    self.publish(spool)
            failed=chain(SEED,self.seed_sha,spool)
            self.assertEqual(failed['batchCount'],0)
            self.assertEqual(failed['stagedAttempts'],1)
            actual=self.publish(spool)
            self.assertEqual(actual['latest']['after'],failed['through'])
            self.assertEqual(actual['latest']['receipts'],{'observation':1})

    def test_corrupt_link_blocks_future_export(self):
        with TemporaryDirectory() as temporary:
            spool=Path(temporary)/'export'
            result=self.publish(spool)
            path=spool/'batches'/result['latest']['batchId']/'receipt.json'
            payload=read(path)
            atomic(path,dict(payload,previousManifestSha256='0'*64))
            with self.assertRaisesRegex(ValueError,'Published receipt changed'):
                chain(SEED,self.seed_sha,spool)
            (spool/PUBLISHED/(result['latest']['batchId']+'.json')).rename(Path(temporary)/'legacy-receipt.json')
            with self.assertRaisesRegex(ValueError,'Broken export chain'):
                chain(SEED,self.seed_sha,spool)
            with self.assertRaisesRegex(ValueError,'Pinned seed'):
                chain(SEED,'0'*64,spool)

    def test_older_content_damage_blocks_export_until_exact_recovery(self):
        with TemporaryDirectory() as temporary:
            spool=Path(temporary)/'export'
            first=self.publish(spool)
            next_trigger=dict(TRIGGER,invocationId='f'*32)
            second_cutoff=CUTOFF+timedelta(seconds=2)
            second=seal_export(self.ledger,self.store,SEED,self.seed_sha,spool,second_cutoff,next_trigger)
            self.assertEqual(second['verifiedBatchCount'],2)
            self.assertEqual(chain(SEED,self.seed_sha,spool)['verifiedBatchCount'],1)
            self.assertEqual(chain(SEED,self.seed_sha,spool,full=True)['verifiedBatchCount'],2)

            old_pack=spool/'batches'/first['latest']['batchId']/'pack'
            obj=next((old_pack/'archive/objects').glob('*/*'))
            reference=DELTA/obj.relative_to(old_pack)
            self.assertEqual(sha(reference),sha(obj))
            obj.write_bytes(b'corrupt older content')
            fast=chain(SEED,self.seed_sha,spool)
            self.assertEqual(fast['manifestSha256'],second['manifestSha256'])
            with self.assertRaisesRegex(ValueError,first['latest']['batchId']):
                chain(SEED,self.seed_sha,spool,full=True)

            third_cutoff=CUTOFF+timedelta(seconds=4)
            third_trigger=dict(TRIGGER,invocationId='a'*32)
            with self.assertRaisesRegex(ValueError,first['latest']['batchId']):
                seal_export(self.ledger,self.store,SEED,self.seed_sha,spool,third_cutoff,third_trigger)
            self.assertEqual(chain(SEED,self.seed_sha,spool),fast)
            [failure]=(spool/'audit-failures').glob('*.json')
            self.assertIn(first['latest']['batchId'],read(failure)['error'])
            self.assertEqual(read(failure)['trigger'],third_trigger)

            obj.write_bytes(reference.read_bytes())
            repaired=seal_export(self.ledger,self.store,SEED,self.seed_sha,spool,third_cutoff,third_trigger)
            self.assertEqual(repaired['verifiedBatchCount'],3)
            self.assertEqual(repaired['latest']['after'],second['through'])
            self.assertTrue(failure.is_file())

    def test_published_suffix_cannot_disappear_or_start_over(self):
        with TemporaryDirectory() as temporary:
            base=Path(temporary)
            spool=base/'export'
            first=self.publish(spool)
            later=CUTOFF+timedelta(seconds=2)
            trigger=dict(TRIGGER,invocationId='1'*32)
            second=seal_export(self.ledger,self.store,SEED,self.seed_sha,spool,later,trigger)
            self.assertEqual(second['registeredBatchCount'],2)
            tail=second['latest']['batchId']
            path=spool/'batches'/tail
            pinned=spool/PUBLISHED/(tail+'.json')
            self.assertEqual(sha(pinned),sha(path/'receipt.json'))

            # Existing valid exports can be registered again after an interrupted backfill.
            elsewhere=base/pinned.name
            pinned.rename(elsewhere)
            legacy=chain(SEED,self.seed_sha,spool,full=True)
            self.assertEqual(legacy['registeredBatchCount'],1)
            with lock(spool/'export.lock'):
                self.assertEqual(register_existing(spool,legacy)['registeredBatchCount'],2)
            self.assertEqual(sha(pinned),sha(elsewhere))

            relocated=base/'restored-from-backup'
            path.rename(relocated)
            with self.assertRaisesRegex(ValueError,'Published export batch is missing: '+tail):
                chain(SEED,self.seed_sha,spool)
            retry=later+timedelta(seconds=2)
            third=dict(TRIGGER,invocationId='2'*32)
            with self.assertRaisesRegex(ValueError,'Published export batch is missing: '+tail):
                seal_export(self.ledger,self.store,SEED,self.seed_sha,spool,retry,third)
            self.assertEqual([p.name for p in (spool/'batches').iterdir()],[first['latest']['batchId']])
            self.assertIn(tail,read(next((spool/'audit-failures').glob('*.json')))['error'])

            relocated.rename(path)
            result=seal_export(self.ledger,self.store,SEED,self.seed_sha,spool,retry,third)
            self.assertEqual(result['latest']['after'],second['through'])
            self.assertEqual(result['registeredBatchCount'],3)
