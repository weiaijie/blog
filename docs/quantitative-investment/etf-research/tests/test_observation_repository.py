from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from audit_observation_repository import CATALOG, audit, verify_published_evaluation, verify_session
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
            view = audit(ROOT,catalog,live_spool=spool)['liveComparison']
            self.assertEqual(view['unpublishedBatchIds'],[])
            next_export = seal_export(recovery/'ledger',recovery/'pack/archive',ROOT/catalog['seed']['pack'],
                                      catalog['seed']['manifestSha256'],spool,instant(receipt['asOf'])+timedelta(seconds=2),
                                      dict(unit=TIMER,invocationId='f'*32,timerRealtimeUsec=None))
            result = audit(ROOT,catalog,live_spool=spool)
            self.assertEqual(result['publishedThrough'],receipt['asOf'])
            self.assertEqual(result['liveComparison']['unpublishedBatchIds'],[next_export['latest']['batchId']])
            self.assertEqual(result['liveComparison']['sealedBatchCount'],2)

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
            at_ready = verify_published_evaluation(ROOT, recovery, through, as_of=ready, archive=archive)
            self.assertEqual(at_ready['report'], latest['report'])
            self.assertEqual(at_ready['receipt'], receipt)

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
