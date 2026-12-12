from pathlib import Path
import gzip, hashlib, os, shutil, subprocess, sys, tempfile, unittest
from unittest.mock import patch
from etf_research.evidence_archive import (
    capture, verify, restore, restore_preflight, compare, mirror_snapshot, mirror_preflight,
    object_path, safe_path, inventory, snapshot_delta,
    PUBLIC_OBSERVATION_CATALOG, PUBLIC_OBSERVATION_DIR, PUBLIC_OBSERVATION_SEED, public_catalog_history_path,
)
from etf_research.publication import create, read, encoded, sha

@unittest.skipUnless(sys.platform=='linux','Ubuntu archive locks')
class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name)
        self.root=self.base/'project';self.store=self.base/'archive'
        create(self.root/'evidence.json',{'public':'one'})
    def snapshot(self):return capture(self.root,self.store,['evidence.json'])['snapshot']
    def test_incremental_and_new_directory_restore(self):
        first=self.snapshot();second=capture(self.root,self.store,['evidence.json']);self.assertEqual(second['new_objects'],0)
        result=restore(self.store,first,self.base/'recovered');self.assertEqual(result['verified_files'],1)
        self.assertEqual((self.base/'recovered/evidence.json').read_bytes(),(self.root/'evidence.json').read_bytes())

    def test_automatic_archive_restores_an_active_backtest_release_marker(self):
        create(self.root/'config/archive_inventory.json', {'files': ['evidence.json']})
        marker = 'config/etf_backtest_v9.json'
        before = capture(self.root, self.store)['snapshot']
        self.assertNotIn(marker, verify(self.store, before)['files'])

        create(self.root/marker, {'schemaVersion': 1, 'profile': 'verified-2026-12-11'})
        create(self.root/'config/unrelated.json', {'ignored': True})
        self.assertEqual(inventory(self.root), [marker, 'evidence.json'])
        after = capture(self.root, self.store)['snapshot']
        recovered = self.base/'recovered'
        restore(self.store, after, recovered)
        self.assertEqual((recovered/marker).read_bytes(), (self.root/marker).read_bytes())
        self.assertNotIn(marker, verify(self.store, before)['files'])

    def test_snapshot_delta_counts_reused_bytes_once_and_preserves_old_objects(self):
        old_file = self.root/'evidence.json'
        old_body = old_file.read_bytes()
        baseline = self.snapshot()
        duplicate = self.root/'reports/daily/older.body'
        duplicate.parent.mkdir(parents=True)
        duplicate.write_bytes(old_body)
        added = duplicate.with_name('newer.body')
        added.write_bytes(b'next')
        old_file.write_bytes(b'next')
        current = capture(self.root,self.store,['evidence.json','reports/daily/older.body',
                                               'reports/daily/newer.body'],compress_manifest=True)['snapshot']
        result = snapshot_delta(self.store,baseline,current)
        self.assertEqual((result['added_paths'],result['changed_existing_paths'],result['removed_paths']), (2,1,0))
        self.assertEqual(result['changed_path_logical_bytes'],len(old_body)+8)
        self.assertEqual((result['newly_referenced_objects'],result['newly_referenced_object_bytes']),(1,4))
        self.assertEqual(result['no_longer_referenced_objects'],0)
        self.assertEqual(result['changed_paths_by_scope']['reports/daily'],dict(paths=2,logical_bytes=len(old_body)+4))
        latest = capture(self.root,self.store,['evidence.json'])['snapshot']
        old = snapshot_delta(self.store,baseline,latest)
        self.assertEqual(old['no_longer_referenced_object_bytes'],len(old_body))
        self.assertEqual(verify(self.store,baseline)['files']['evidence.json']['bytes'],len(old_body))
        with self.assertRaisesRegex(ValueError,'Baseline archive is newer'):
            snapshot_delta(self.store,latest,baseline)

    def test_delta_hashes_shared_objects_once_and_checks_all_path_sizes(self):
        original = self.root/'evidence.json'
        duplicate = self.root/'duplicate.json'
        duplicate.write_bytes(original.read_bytes())
        baseline = self.snapshot()
        names = ['evidence.json', 'duplicate.json']
        snapshot = capture(self.root, self.store, names)['snapshot']
        with patch('etf_research.evidence_archive.sha', wraps=sha) as hashed:
            snapshot_delta(self.store, baseline, snapshot)
            hashed.assert_called_once_with(object_path(self.store, sha(original)))

        manifest = verify(self.store, snapshot)
        manifest['files']['evidence.json']['bytes'] += 1
        changed = hashlib.sha256(encoded(manifest)).hexdigest()
        create(self.store/'snapshots'/f'{changed}.json', manifest)
        for check in (lambda: verify(self.store, changed),
                      lambda: snapshot_delta(self.store, baseline, changed)):
            with self.assertRaisesRegex(ValueError,'Archive content mismatch: evidence.json'):
                check()
        object_path(self.store, sha(original)).write_bytes(b'x'*original.stat().st_size)
        with self.assertRaisesRegex(ValueError,'Archive content mismatch'):
            snapshot_delta(self.store, baseline, snapshot)

    def test_restore_preflight_counts_output_files_and_missing_directories(self):
        payload = (self.root/'evidence.json').read_bytes()
        duplicate = self.root/'nested/duplicate.json'
        duplicate.parent.mkdir()
        duplicate.write_bytes(payload)
        snapshot = capture(self.root, self.store, ['evidence.json', 'nested/duplicate.json'])
        self.assertEqual(snapshot['new_objects'],1)
        target = self.base/'missing/recovery'
        with patch('etf_research.evidence_archive.target_capacity',
                   return_value=dict(available_bytes=8192,available_inodes=5,block_bytes=4096)) as measure:
            result = restore_preflight(self.store,snapshot['snapshot'],target)
        measure.assert_called_once_with(self.base.resolve())
        self.assertEqual(result['logical_bytes'],2*len(payload))
        self.assertEqual(result['estimated_file_bytes'],8192)
        self.assertEqual(result['estimated_bytes_with_directory_blocks'],20480)
        self.assertEqual(result['required_inodes'],5)
        self.assertFalse(result['fits_reported_bytes'])
        self.assertTrue(result['fits_reported_inodes'])
        self.assertFalse((self.base/'missing').exists())

    def test_destination_conflict_no_overwrite(self):
        identity=self.snapshot();before=(self.root/'evidence.json').read_bytes()
        with self.assertRaises(ValueError):restore(self.store,identity,self.root)
        self.assertEqual((self.root/'evidence.json').read_bytes(),before)

    def test_restore_checks_capacity_before_creating_destination(self):
        identity = self.snapshot()
        target = self.base/'restore'
        capacity = dict(available_bytes=4096, available_inodes=100, block_bytes=4096)
        with patch('etf_research.evidence_archive.target_capacity', return_value=capacity):
            with self.assertRaisesRegex(ValueError, 'Insufficient free space for restore'):
                restore(self.store, identity, target)
            self.assertFalse(target.exists())
            capacity.update(available_bytes=8192, available_inodes=1)
            with self.assertRaisesRegex(ValueError, 'Insufficient free inodes for restore'):
                restore(self.store, identity, target)
            self.assertFalse(target.exists())
    def test_corrupt_object_rejected_before_destination_created(self):
        identity=self.snapshot();snap=verify(self.store,identity);obj=object_path(self.store,snap['files']['evidence.json']['sha256']);obj.write_bytes(b'bad')
        with self.assertRaises(ValueError):restore(self.store,identity,self.base/'restore')
        self.assertFalse((self.base/'restore').exists())
        with self.assertRaises(ValueError):self.snapshot()
    def test_changed_snapshot_manifest_rejected(self):
        identity=self.snapshot();(self.store/'snapshots'/f'{identity}.json').write_text('{}')
        with self.assertRaises(ValueError):verify(self.store,identity)
    def test_compressed_manifest_preserves_identity_and_restores_alongside_legacy(self):
        old = self.snapshot()
        result = capture(self.root,self.store,['evidence.json'],compress_manifest=True)
        identity = result['snapshot']
        manifest = self.store/'snapshots'/f'{identity}.json.gz'
        self.assertEqual(hashlib.sha256(gzip.decompress(manifest.read_bytes())).hexdigest(),identity)
        self.assertFalse(manifest.with_suffix('').exists())
        self.assertEqual(result['new_objects'],0)
        self.assertEqual(verify(self.store,old)['files'],verify(self.store,identity)['files'])
        restore(self.store,identity,self.base/'compressed-recovery')
        self.assertEqual((self.base/'compressed-recovery/evidence.json').read_bytes(),
                         (self.root/'evidence.json').read_bytes())
        manifest.write_bytes(gzip.compress(b'{}'))
        with self.assertRaisesRegex(ValueError,'Archive manifest changed'):
            verify(self.store,identity)
        manifest.write_bytes(b'interrupted gzip')
        with self.assertRaisesRegex(ValueError,'manifest is unreadable'):
            verify(self.store,identity)

    def test_compressed_manifest_is_not_published_when_commit_is_interrupted(self):
        previous = self.snapshot()
        with patch('etf_research.evidence_archive.os.link',side_effect=InterruptedError('before manifest commit')):
            with self.assertRaises(InterruptedError):
                capture(self.root,self.store,['evidence.json'],compress_manifest=True)
        self.assertEqual([path.name for path in (self.store/'snapshots').iterdir()],[previous+'.json'])
        self.assertEqual(read(self.root/'.runtime/archive_status.json')['snapshot'],previous)
        verify(self.store,previous)

    def test_mirror_keeps_exact_manifest_and_reuses_objects_after_interruption(self):
        identity = capture(self.root, self.store, ['evidence.json'], compress_manifest=True)['snapshot']
        mirror = self.base/'mirror'
        original = (self.store/'snapshots'/f'{identity}.json.gz').read_bytes()
        publish = os.link

        def interrupt_manifest(source, target):
            if target.parent.name == 'snapshots':
                raise InterruptedError('cannot seal yet')
            return publish(source, target)

        with patch('etf_research.evidence_archive.os.link', side_effect=interrupt_manifest):
            with self.assertRaises(InterruptedError):
                mirror_snapshot(self.store, identity, mirror)
        mirrored_manifest = mirror/'snapshots'/f'{identity}.json.gz'
        self.assertFalse(mirrored_manifest.exists())
        plan = mirror_preflight(self.store, identity, mirror)
        self.assertFalse(plan['mirror_sealed'])
        self.assertEqual((plan['missing_objects'], plan['reused_objects']), (0, 1))
        self.assertFalse(mirrored_manifest.exists())
        resumed = mirror_snapshot(self.store, identity, mirror)
        self.assertEqual(resumed['copied_objects'], 0)
        self.assertEqual(resumed['reused_objects'], 1)
        self.assertTrue(resumed['manifest_written'])
        self.assertEqual(mirrored_manifest.read_bytes(), original)
        self.assertFalse(mirror_snapshot(self.store, identity, mirror)['manifest_written'])
        sealed = mirror_preflight(self.store, identity, mirror)
        self.assertTrue(sealed['mirror_sealed'])
        self.assertEqual((sealed['required_bytes'], sealed['required_inodes']), (0, 0))

        # The target can be restored using only its own manifest and content objects.
        self.store.rename(self.base/'moved-source')
        restored = self.base/'isolated-restore'
        restore(mirror, identity, restored)
        self.assertEqual(compare(mirror, identity, restored)['identical'], 1)

    def test_mirror_rejects_corrupt_or_undersized_destination(self):
        identity = self.snapshot()
        mirror = self.base/'mirror'
        capacity = dict(available_bytes=1, available_inodes=100, block_bytes=4096)
        with patch('etf_research.evidence_archive.target_capacity', return_value=capacity):
            with self.assertRaisesRegex(ValueError, 'Insufficient archive free space'):
                mirror_snapshot(self.store, identity, mirror)
        self.assertFalse((mirror/'objects').exists())
        self.assertFalse((mirror/'snapshots').exists())
        digest = verify(self.store, identity)['files']['evidence.json']['sha256']
        object_file = object_path(mirror, digest)
        object_file.parent.mkdir(parents=True)
        object_file.write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError, 'Mirror object is corrupt'):
            mirror_snapshot(self.store, identity, mirror)
        self.assertEqual(object_file.read_bytes(), b'corrupt')
        self.assertFalse((mirror/'snapshots').exists())

    def test_mirror_preflight_counts_inodes_without_writing(self):
        identity = self.snapshot()
        mirror = self.base/'missing'/'mirror'
        capacity = dict(available_bytes=1024**3, available_inodes=1, block_bytes=4096)
        with patch('etf_research.evidence_archive.target_capacity', return_value=capacity) as measure:
            plan = mirror_preflight(self.store, identity, mirror)
            measure.assert_called_once_with(self.base.resolve())
            self.assertEqual(plan['required_inodes'], 8)
            self.assertEqual(plan['required_bytes'], 7*4096)
            self.assertTrue(plan['fits_reported_bytes'])
            self.assertEqual(plan['missing_objects'], 1)
            self.assertFalse(plan['fits_reported_inodes'])
            self.assertFalse(mirror.parent.exists())
            with self.assertRaisesRegex(ValueError, 'Insufficient archive free inodes for mirror'):
                mirror_snapshot(self.store, identity, mirror)
        self.assertFalse((mirror/'objects').exists())
        self.assertFalse((mirror/'snapshots').exists())

    def test_new_snapshot_formats_require_review_and_seal(self):
        directory = self.root/'data/snapshots/public'
        directory.mkdir(parents=True)
        files = [directory/'responses.zip', directory/'bars.jsonl']
        for f in files:
            f.write_bytes(b'public market response')
        manifest = directory/'manifest.json'
        create(manifest, {f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in files})
        names = [f.relative_to(self.root).as_posix() for f in files]
        approved = self.root/'config/archive_inventory.json'
        create(approved, {'files':names})
        result = capture(self.root,self.store)
        self.assertTrue(all(n in verify(self.store,result['snapshot'])['files'] for n in names))
        approved.write_bytes(encoded({'files':names[:1]}))
        with self.assertRaises(ValueError): inventory(self.root)
        approved.write_bytes(encoded({'files':names}))
        files[0].write_bytes(b'changed')
        with self.assertRaises(ValueError): inventory(self.root)

    def test_active_workbench_build_is_captured_from_its_manifest(self):
        create(self.root/'config/archive_inventory.json', {'files': ['evidence.json']})
        workbench = self.root/'site/workbench'
        manifest = workbench/'.vite/manifest.json'
        create(manifest, {'index.html': {'file': 'assets/main.js', 'css': ['assets/main.css']},
                          'lazy.js': {'file': 'assets/lazy.js', 'assets': ['assets/font.woff2']}})
        active = ('index.html', 'assets/main.js', 'assets/main.css', 'assets/lazy.js', 'assets/font.woff2')
        (workbench/'assets').mkdir()
        for name in (*active, 'assets/old.js'):
            (workbench/name).write_bytes(name.encode())
        first = capture(self.root, self.store)['snapshot']
        destination = self.base/'workbench-recovery'
        restore(self.store, first, destination)
        for name in (*active, '.vite/manifest.json'):
            self.assertEqual((destination/'site/workbench'/name).read_bytes(), (workbench/name).read_bytes())
        self.assertFalse((destination/'site/workbench/assets/old.js').exists())

        (workbench/'assets/lazy.js').unlink()
        with self.assertRaisesRegex(ValueError, 'Invalid workbench asset'):
            capture(self.root, self.store)
        self.assertEqual(read(self.root/'.runtime/archive_status.json')['snapshot'], first)

    def test_public_observation_catalog_restores_its_packs_and_readback(self):
        create(self.root/'config/archive_inventory.json', {'files': ['evidence.json']})
        batch_id = '20261130T142000650615Z-d18208b9'
        folder = f'{PUBLIC_OBSERVATION_DIR}/batches/{batch_id}'
        pack = folder+'/pack'
        receipt = folder+'/receipt.json'
        for name in (PUBLIC_OBSERVATION_SEED, pack):
            index = self.root/name/'index.json'
            create(index, {'public': name})
            create(self.root/name/'manifest.json', {'index.json': sha(index)})
        seed_hash = sha(self.root/PUBLIC_OBSERVATION_SEED/'manifest.json')
        batch_hash = sha(self.root/pack/'manifest.json')
        create(self.root/receipt, dict(batchId=batch_id, previousManifestSha256=seed_hash,
                                       packManifestSha256=batch_hash))
        catalog = self.root/PUBLIC_OBSERVATION_CATALOG
        create(catalog, dict(schemaVersion=1, head=dict(batchId=batch_id,manifestSha256=batch_hash),
                             seed=dict(pack=PUBLIC_OBSERVATION_SEED,manifestSha256=seed_hash),
                             batches=[dict(batchId=batch_id, pack=pack, receipt=receipt,
                                           receiptSha256=sha(self.root/receipt))]))
        proof = f'{PUBLIC_OBSERVATION_DIR}/readbacks/{sha(catalog)}.json'
        past = read(catalog)
        past['batches'] = []
        past['head'] = dict(batchId=None, manifestSha256=seed_hash)
        past_sha = hashlib.sha256(encoded(past)).hexdigest()
        history = public_catalog_history_path(past_sha)
        create(self.root/history, past)
        past_proof = f'{PUBLIC_OBSERVATION_DIR}/readbacks/{past_sha}.json'
        create(self.root/past_proof, dict(catalogSha256=past_sha, manifestSha256=seed_hash))
        create(self.root/proof, dict(catalogSha256=sha(catalog), manifestSha256=batch_hash))
        unreferenced = f'{PUBLIC_OBSERVATION_DIR}/batches/unfinished/private.json'
        create(self.root/unreferenced, {'public': False})

        snapshot = capture(self.root,self.store)['snapshot']
        destination = self.base/'complete-public-recovery'
        restore(self.store,snapshot,destination)
        paths = (PUBLIC_OBSERVATION_CATALOG, PUBLIC_OBSERVATION_SEED+'/manifest.json',
                 pack+'/index.json', pack+'/manifest.json', receipt, proof, history, past_proof)
        for name in paths:
            self.assertEqual((destination/name).read_bytes(), (self.root/name).read_bytes())
        self.assertFalse((destination/unreferenced).exists())

        (self.root/pack/'index.json').write_bytes(b'incomplete')
        with self.assertRaisesRegex(ValueError, 'Public observation file hash mismatch'):
            capture(self.root,self.store)
        self.assertEqual(read(self.root/'.runtime/archive_status.json')['snapshot'],snapshot)
        (self.root/pack/'index.json').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing inventory file'):
            capture(self.root,self.store)
        self.assertEqual(read(self.root/'.runtime/archive_status.json')['snapshot'],snapshot)

    def test_explicit_archive_reproduces_with_only_archived_module_dependencies(self):
        modules = self.base/'code/etf_research'
        modules.mkdir(parents=True)
        (modules/'__init__.py').touch()
        installed = Path(__file__).resolve().parents[1]/'src/etf_research'
        for name in ('evidence_archive.py', 'publication.py'):
            shutil.copyfile(installed/name, modules/name)
        program = '''
from pathlib import Path
import sys
base, root, store, destination = map(Path, sys.argv[1:])
sys.path.insert(0, str(base / 'code'))
from etf_research.evidence_archive import capture, restore
snapshot = capture(root, store, ['evidence.json'])['snapshot']
assert restore(store, snapshot, destination)['verified_files'] == 1
assert (root / 'evidence.json').read_bytes() == (destination / 'evidence.json').read_bytes()
'''
        subprocess.run([sys.executable, '-I', '-B', '-c', program, str(self.base), str(self.root),
                        str(self.store), str(self.base/'restored')], check=True, capture_output=True, text=True)

    def test_malicious_paths_rejected(self):
        for name in ['../escape','/absolute','C:/secret','a\\b','a/../b','a//b']:
            with self.subTest(name=name),self.assertRaises(ValueError):safe_path(self.root,name)
    def test_symlink_rejected(self):
        (self.root/'link').symlink_to(self.base,target_is_directory=True)
        with self.assertRaises(ValueError):safe_path(self.root,'link/elsewhere')
    def test_compare_reports_conflict_without_write(self):
        identity=self.snapshot();(self.root/'evidence.json').write_bytes(b'changed')
        result=compare(self.store,identity,self.root);self.assertEqual(result['conflicts'],['evidence.json']);self.assertEqual(result['writes_performed'],0)
    def test_store_inside_project_rejected(self):
        with self.assertRaises(ValueError):capture(self.root,self.root/'backup',['evidence.json'])
    def test_private_runtime_file_blocked(self):
        create(self.root/'config/archive_inventory.json',{'files':['evidence.json']})
        create(self.root/'reports/operations/x/.env',{'secret':'fixture'})
        with self.assertRaises(ValueError):inventory(self.root)
    def test_missing_object_rejected(self):
        identity=self.snapshot();snap=verify(self.store,identity)
        object_path(self.store,snap['files']['evidence.json']['sha256']).unlink()
        with self.assertRaises(FileNotFoundError):restore(self.store,identity,self.base/'restore')
    def test_interrupted_capture_never_creates_a_complete_snapshot(self):
        with patch('etf_research.evidence_archive.sync_dir',side_effect=InterruptedError('test interruption')):
            with self.assertRaises(InterruptedError):self.snapshot()
        self.assertFalse((self.store/'snapshots').exists())
        result=capture(self.root,self.store,['evidence.json'])
        self.assertEqual(result['new_objects'],0);verify(self.store,result['snapshot'])
    def test_incomplete_object_is_never_published(self):
        with patch('etf_research.evidence_archive.os.link',side_effect=InterruptedError('before object publish')):
            with self.assertRaises(InterruptedError):self.snapshot()
        self.assertFalse((self.store/'snapshots').exists())
        self.assertFalse(any(p.is_file() and len(p.name)==64 for p in (self.store/'objects').rglob('*')))
        identity=self.snapshot();verify(self.store,identity)
