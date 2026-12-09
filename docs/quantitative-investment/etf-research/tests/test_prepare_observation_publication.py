from datetime import timedelta
from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from audit_observation_repository import CATALOG, audit
from etf_research.evidence_archive import public_catalog_history_path, public_catalog_proof_path
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha
from prepare_observation_publication import prepare


class PrepareObservationPublicationTests(unittest.TestCase):
    def setUp(self):
        temporary=TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work=Path(temporary.name)
        current=read(ROOT/CATALOG)
        self.row=current['batches'][0]
        self.original=ROOT/self.row['receipt']
        self.receipt=read(self.original)
        self.spool=self.work/'spool'
        batch=self.spool/'batches'/self.row['batchId']
        copytree(ROOT/self.row['pack'],batch/'pack')
        (batch/'receipt.json').write_bytes(self.original.read_bytes())
        create(batch/'started.json',{key:self.receipt[key] for key in ('asOf','after','trigger')})
        self.before=dict(current,batches=[],head=dict(batchId=None,manifestSha256=current['seed']['manifestSha256']))
        self.after=dict(current,batches=[self.row],head=dict(batchId=self.row['batchId'],
                                                            manifestSha256=self.receipt['packManifestSha256']))

    def test_staged_release_is_byte_identical_and_can_be_restored(self):
        catalog=self.work/'before.json'
        create(catalog,self.before)
        stage=self.work/'prepared'
        result=prepare(ROOT,self.spool,stage,catalog_path=catalog)
        patched=read(stage/CATALOG)
        batch=patched['batches'][0]
        self.assertEqual(result['baseCatalogSha256'],sha(catalog))
        self.assertEqual(result['preparedCatalogSha256'],sha(stage/CATALOG))
        self.assertEqual(result['unpublishedBatchIds'],[self.row['batchId']])
        self.assertEqual(result['preparedManifestSha256'],self.receipt['packManifestSha256'])
        self.assertEqual(read(catalog),self.before)
        self.assertFalse((ROOT/public_catalog_proof_path(sha(catalog))).exists())
        self.assertEqual((stage/public_catalog_history_path(sha(catalog))).read_bytes(),catalog.read_bytes())
        self.assertEqual((stage/batch['receipt']).read_bytes(),self.original.read_bytes())
        seed=self.before['seed']['pack']
        copytree(ROOT/seed,stage/seed)
        checked=audit(stage,patched,live_spool=self.spool,destination=self.work/'restored')
        self.assertEqual(checked['liveComparison']['unpublishedBatchIds'],[])
        self.assertEqual(checked['restored']['receipts']['observation'],11)

    def test_release_uses_seal_time_and_selects_only_the_ready_prefix(self):
        catalog = self.work/'before.json'
        create(catalog,self.before)
        second = read(ROOT/CATALOG)['batches'][1]
        next_receipt = read(ROOT/second['receipt'])
        batch = self.spool/'batches'/second['batchId']
        copytree(ROOT/second['pack'],batch/'pack')
        (batch/'receipt.json').write_bytes((ROOT/second['receipt']).read_bytes())
        create(batch/'started.json',{key:next_receipt[key] for key in ('asOf','after','trigger')})
        seal = instant(self.receipt['sealedAt'])
        before = seal-timedelta(microseconds=1)
        self.assertLess(instant(self.receipt['asOf']),before)

        stage = self.work/'absent'
        unavailable = prepare(ROOT,self.spool,stage,catalog_path=catalog,observed=before)
        self.assertEqual(unavailable['status'],'up_to_date')
        self.assertEqual(unavailable['unpublishedBatchIds'],[])
        self.assertEqual(unavailable['deferredBatchIds'],[self.row['batchId'],second['batchId']])
        self.assertFalse(stage.exists())

        stage = self.work/'first-only'
        result = prepare(ROOT,self.spool,stage,catalog_path=catalog,observed=seal)
        self.assertEqual(result['unpublishedBatchIds'],[self.row['batchId']])
        self.assertEqual(result['deferredBatchIds'],[second['batchId']])
        staged = read(stage/CATALOG)
        self.assertEqual(staged['head'],self.after['head'])
        self.assertEqual([row['batchId'] for row in staged['batches']],[self.row['batchId']])
        self.assertEqual((stage/staged['batches'][0]['receipt']).read_bytes(),self.original.read_bytes())
        self.assertEqual(instant(result['preparedThrough']),instant(self.receipt['asOf']))

        baseline = self.work/'after.json'
        create(baseline,self.after)
        with self.assertRaisesRegex(ValueError,'baseline was not sealed'):
            prepare(ROOT,self.spool,self.work/'premature',catalog_path=baseline,observed=before)

    def test_no_new_batch_creates_no_output_and_divergent_history_is_rejected(self):
        catalog=self.work/'after.json'
        create(catalog,self.after)
        stage=self.work/'prepared'
        self.assertEqual(prepare(ROOT,self.spool,stage,catalog_path=catalog)['status'],'up_to_date')
        self.assertFalse(stage.exists())
        path=self.spool/'batches'/self.row['batchId']/'receipt.json'
        path.write_text('{}',encoding='utf-8')
        with self.assertRaises((ValueError,KeyError)):
            prepare(ROOT,self.spool,stage,catalog_path=catalog)
        self.assertFalse(stage.exists())
