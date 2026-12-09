from datetime import timedelta
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

import forward_public_readback as readback
from etf_research.evidence_archive import capture, restore
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha


FIRST = '2026-12-09T16:26:02.168744+00:00'
COMMIT = 'a'*40
BRANCH = 'b'*40


def evidence(day, checkpoint, operation, op_digest):
    return dict(operation=operation, operationReceiptSha256=op_digest*64,
                checkpointSha256=checkpoint*64, valuationThrough=day,
                hostReadyAt='2026-12-09T09:10:15.281450+00:00', files={'anchor.json':'9'*64})


def proof(source, when):
    return dict(schemaVersion=1, commit=COMMIT, readbackBranchTip=BRANCH,
                readbackTransport='git', establishesFirstGitHubAvailability=False,
                verifiedAt=when, **source)


class ForwardPublicReadbackTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)/'project'
        self.root.mkdir()
        self.current = evidence('2026-12-09','1','new','2')
        self.earlier = evidence('2026-12-08','3','old','4')
        self.conflict = evidence('2026-12-09','5','conflict','6')
        self.records = {item['operation']:item for item in (self.current,self.earlier,self.conflict)}

    def save(self, source, when, *, verified=None):
        name = readback.receipt_path(source)
        create(self.root/name,verified or proof(source,when))
        return name

    def test_actual_boundary_and_later_readback_of_older_valuation(self):
        self.save(self.current,FIRST)
        self.save(self.earlier,'2026-12-09T16:26:03+00:00')
        t = instant(FIRST)
        with patch.object(readback,'account_evidence',side_effect=lambda _,op:self.records[op]):
            self.assertEqual(readback.status(self.root,t-timedelta(microseconds=1))['status'],'awaiting_readback')
            for clock in (t,t+timedelta(microseconds=1),t+timedelta(seconds=10)):
                self.assertEqual(readback.status(self.root,clock)['proof']['operation'],'new')

    def test_historical_evaluation_selects_from_both_clocks(self):
        self.earlier['hostReadyAt'] = '2026-12-08T09:10:15.281450+00:00'
        self.save(self.current,FIRST)
        old_readback = instant('2026-12-09T16:26:03+00:00')
        older = self.save(self.earlier,old_readback.isoformat())
        evaluated = instant('2026-12-08T20:45:00+08:00')
        with patch.object(readback,'account_evidence',side_effect=lambda _,op:self.records[op]):
            before = readback.status(self.root,old_readback-timedelta(microseconds=1),host_ready_through=evaluated)
            at = readback.status(self.root,old_readback,host_ready_through=evaluated)
            latest = readback.status(self.root,old_readback)
            self.assertEqual(before['status'],'awaiting_readback')
            self.assertEqual(at['receipt'],older)
            self.assertEqual(latest['proof']['operation'],'new')
            self.assertEqual(readback.status(self.root,old_readback,operation='old')['receipt'],older)

    def test_bad_binding_bad_clock_and_conflicting_valuation_hold(self):
        bad_clock = '2026-12-09T09:00:00+00:00'
        bad = self.save(self.current,bad_clock)
        older = self.save(self.earlier,FIRST)
        with patch.object(readback,'account_evidence',side_effect=lambda _,op:self.records[op]):
            query = readback.status(self.root,instant(FIRST))
            self.assertEqual(query['receipt'],older)
            self.assertEqual(query['invalidReceipts'],[bad])
            mismatched = dict(proof(self.current,FIRST),checkpointSha256='9'*64)
            with self.assertRaisesRegex(ValueError,'does not match'):
                readback.checked_receipt(self.root,bad,mismatched)
        (self.root/bad).unlink()
        self.save(self.current,FIRST)
        self.save(self.conflict,FIRST)
        with patch.object(readback,'account_evidence',side_effect=lambda _,op:self.records[op]):
            self.assertEqual(readback.status(self.root,instant(FIRST))['status'],'conflicting_evidence')

    def test_failed_remote_attempt_does_not_publish_and_retry_preserves_immutable_receipt(self):
        name = readback.receipt_path(self.current)
        with (patch.object(readback,'account_evidence',return_value=self.current),
              patch('observation_public_readback.verify_fetched_objects',side_effect=ValueError('remote unavailable'))):
            with self.assertRaisesRegex(ValueError,'remote unavailable'):
                readback.register(self.root,'new',COMMIT,'origin')
        self.assertFalse((self.root/name).exists())
        with (patch.object(readback,'account_evidence',return_value=self.current),
              patch('observation_public_readback.verify_fetched_objects',return_value=dict(
                  readbackTransport='git',readbackBranchTip=BRANCH)) as remote):
            self.assertEqual(readback.register(self.root,'new',COMMIT,'origin')['status'],'recorded')
            before = sha(self.root/name)
            self.assertEqual(readback.register(self.root,'new',COMMIT,'origin')['status'],'already_recorded')
            with self.assertRaisesRegex(ValueError,'different verified commit'):
                readback.register(self.root,'new','e'*40,'origin')
            self.assertEqual(sha(self.root/name),before)
            remote.assert_called_once()

    def test_existing_receipt_keeps_its_clock_and_explicit_recheck_is_read_only(self):
        name = self.save(self.current,FIRST)
        digest = sha(self.root/name)
        later = '2026-12-09T16:26:33.000000+00:00'
        events = []

        def fetch(*args, **kwargs):
            events.append('blobs')
            return dict(readbackTransport='git',readbackBranchTip=BRANCH)

        def sample(host):
            self.assertEqual(host,'ubuntu-server')
            events.append('clock')
            return dict(verifiedAt=later)

        with (patch.object(readback,'account_evidence',return_value=self.current),
              patch('observation_public_readback.verify_fetched_objects',side_effect=fetch),
              patch.object(readback,'readback_time',side_effect=sample)):
            old = readback.register(self.root,'new',COMMIT,'origin',clock_host='ubuntu-server')
            self.assertEqual(old['proof']['verifiedAt'],FIRST)
            self.assertEqual(events,[])
            refreshed = readback.register(self.root,'new',COMMIT,'origin',clock_host='ubuntu-server',recheck=True)
        self.assertEqual(events,['blobs','clock'])
        self.assertEqual(refreshed['status'],'verified_read_only')
        self.assertEqual(refreshed['proof']['verifiedAt'],later)
        self.assertEqual(sha(self.root/name),digest)

    def test_public_summary_exposes_only_read_back_account_fields(self):
        self.save(self.current,FIRST)
        t = instant(FIRST)
        with patch.object(readback,'account_evidence',return_value=self.current):
            before = readback.public_summary(self.root,t-timedelta(microseconds=1))
            at = readback.public_summary(self.root,t)
        self.assertEqual(before,dict(status='awaiting_readback',invalidReceipts=0))
        self.assertEqual(at['valuationThrough'],'2026-12-09')
        self.assertEqual(at['verifiedAt'],FIRST)
        self.assertEqual(at['hostReadyAt'],self.current['hostReadyAt'])
        self.assertNotIn('files',at)
        self.assertTrue(at['receiptUrl'].endswith(readback.receipt_path(self.current)))
        with patch.object(readback,'status',side_effect=OSError('read-back unavailable')):
            self.assertEqual(readback.public_summary(self.root,t),dict(status='unverified',invalidReceipts=1))


    def test_archive_includes_and_restores_the_canonical_receipt(self):
        name = self.save(self.current,FIRST)
        create(self.root/'config/archive_inventory.json',dict(files=['config/archive_inventory.json']))
        store = self.root.parent/'archive'
        snapshot = capture(self.root,store)
        output = self.root.parent/'restored'
        restore(store,snapshot['snapshot'],output)
        self.assertEqual(read(output/name),read(self.root/name))
        create((self.root/name).parent/'unreviewed.json',dict())
        with self.assertRaisesRegex(ValueError,'Unexpected forward read-back evidence path'):
            capture(self.root,store)


if __name__ == '__main__':
    unittest.main()
