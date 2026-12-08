"""Live status may advance, but it must still point to sealed verified records."""
from pathlib import Path
from unittest.mock import patch
import contextlib,io,json,shutil,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import verify_project
from etf_research.evidence_archive import capture, restore
from etf_research.publication import create,read,sha,seal

@unittest.skipUnless(sys.platform=='linux','Ubuntu runtime integrity')
class RuntimeIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'project'
        create(self.root/'data/snapshots/example/body.json',{'source':'fixture'})
        create(self.root/'data/snapshots/example/manifest.json',{'body.json':sha(self.root/'data/snapshots/example/body.json')})
        create(self.root/'immutable.json',{'code':'fixture'})
        create(self.root/verify_project.IMMUTABLE_MANIFEST,{'immutable.json':sha(self.root/'immutable.json')})
        state=read(ROOT/'reports/2026-11-06-close/forward_checkpoint.json')
        folder=self.root/'reports/daily/example';create(folder/'forward_checkpoint.json',state);seal(folder)
        create(self.root/'config/active_run.json',dict(as_of=state['as_of'],checkpoint_sha256=state['checkpoint_sha256'],checkpoint='reports/daily/example/forward_checkpoint.json',bundle='reports/daily/example',bundle_manifest_sha256=sha(folder/'manifest.json')))
    def verify(self):
        with patch.object(verify_project,'ROOT',self.root),contextlib.redirect_stdout(io.StringIO()):verify_project.main()
    def status(self,name):
        folder=self.root/'reports/operations'/name;result=dict(phase='success',operation=str(folder.relative_to(self.root)))
        create(folder/'result.json',result);seal(folder)
        p=self.root/'site/operation_status.json';p.parent.mkdir(exist_ok=True);p.write_text(json.dumps(result))
    def test_new_live_operation_is_valid_without_rewriting_static_manifest(self):
        self.status('one');self.verify();self.status('two');self.verify()
    def test_status_not_matching_sealed_result_rejected(self):
        self.status('one');p=self.root/'site/operation_status.json';r=read(p);r['phase']='failed';p.write_text(json.dumps(r))
        with self.assertRaisesRegex(ValueError,'sealed record'):self.verify()
    def test_corrupt_current_checkpoint_rejected(self):
        (self.root/'reports/daily/example/forward_checkpoint.json').write_text('{}')
        with self.assertRaises((ValueError,KeyError)):self.verify()
    def test_static_inputs_remain_hash_protected(self):
        (self.root/'immutable.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'Hash mismatch'):self.verify()
    def test_health_pointer_must_match_sealed_observation(self):
        observation='reports/health/one';result=dict(observation=observation,state='current')
        create(self.root/observation/'result.json',result);seal(self.root/observation)
        create(self.root/'site/health_status.json',dict(result,state='market_closed'))
        with self.assertRaisesRegex(ValueError,'Health status'):self.verify()

    def copy_frozen_engine(self):
        engine = self.root / 'src/etf_research'
        engine.mkdir(parents=True)
        for filename in verify_project.ENGINE_FILES:
            shutil.copyfile(ROOT / 'src/etf_research' / filename, engine / filename)
        return engine

    def test_live_verification_checks_runtime_instead_of_historical_checkout(self):
        engine = self.copy_frozen_engine()
        self.status('live')
        self.assertRaisesRegex(ValueError, 'build manifest', verify_project.verify_live, self.root)
        create(self.root / 'site/workbench/.vite/manifest.json', {'entry': {'file': 'entry.js'}})
        (self.root / 'site/workbench/index.html').write_bytes(b'html')
        (self.root / 'site/workbench/entry.js').write_bytes(b'js')
        (self.root / 'immutable.json').write_bytes(b'new bytes in live directory')
        with self.assertRaisesRegex(ValueError, 'Hash mismatch'):
            self.verify()
        summary = verify_project.verify_live(self.root)
        self.assertEqual(summary['scope'], 'live_runtime')
        self.assertEqual(summary['sourceManifests'], 1)
        self.assertEqual(summary['registeredWorkbenchFiles'], 2)
        self.assertEqual(summary['operationPhase'], 'success')
        (engine / 'forward.py').write_bytes(b'changed engine')
        with self.assertRaisesRegex(ValueError, 'frozen account engine'):
            verify_project.verify_live(self.root)

    def test_active_checkpoint_must_be_bound_to_the_sealed_bundle(self):
        path = self.root / 'config/active_run.json'
        pointer = read(path)
        shutil.copyfile(self.root / pointer['checkpoint'], self.root / 'equivalent-checkpoint.json')
        pointer['checkpoint'] = 'equivalent-checkpoint.json'
        path.write_text(json.dumps(pointer), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'outside the sealed bundle'):
            self.verify()

    def test_recovered_project_checks_archive_and_frozen_engine(self):
        engine = self.copy_frozen_engine()
        self.status('restored')
        reported = self.root/verify_project.IMMUTABLE_MANIFEST
        reported.write_text(json.dumps({'immutable.json': '0'*64}), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Hash mismatch'):
            self.verify()
        base = Path(self.tmp.name)
        recovered = base/'recovered'
        store = base/'archive'
        files = [file.relative_to(self.root).as_posix() for file in self.root.rglob('*') if file.is_file()]
        identity = capture(self.root, store, files)['snapshot']
        restore(store, identity, recovered)
        info = verify_project.verify_recovered(recovered, store, identity)
        self.assertEqual(info['restoredFiles'], len(files))
        self.assertEqual(info['operationPhase'], 'success')
        extra = recovered/'unrecorded.py'
        extra.write_bytes(b'')
        with self.assertRaisesRegex(ValueError, 'file set'):
            verify_project.verify_recovered(recovered, store, identity)
        extra.unlink()
        (recovered/'immutable.json').write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, 'file contents'):
            verify_project.verify_recovered(recovered, store, identity)

        (engine/'forward.py').write_bytes(b'changed engine')
        altered_identity = capture(self.root, store, files)['snapshot']
        altered_root = base/'altered'
        restore(store, altered_identity, altered_root)
        with self.assertRaisesRegex(ValueError, 'frozen account engine'):
            verify_project.verify_recovered(altered_root, store, altered_identity)

if __name__=='__main__':unittest.main()
