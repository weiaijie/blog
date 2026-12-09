from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from collect_mof_policy_shadow import as_of, discovery, verify
from etf_research.policy_events import instant
from etf_research.publication import read


PROJECT = Path(__file__).resolve().parents[1]
FOLDER = PROJECT/'data/snapshots/20261209T110718Z-1d0c9c60-mof-shadow-policy'


class MofShadowCaptureTests(unittest.TestCase):
    def test_two_official_directories_bind_one_body_without_admission(self):
        saved = verify(FOLDER)
        first, second = saved['directories'].values()
        self.assertEqual((first['rows'], second['rows'], len(saved['listings'])), (10, 22, 22))
        order, = saved['candidates']
        self.assertEqual(len(order['listings']),2)
        self.assertEqual(order['listedOnPrecision'],'date')
        self.assertEqual(order['publishedAt'],'2026-12-07T16:59:00+08:00')
        self.assertEqual(order['status'],'pending_review')
        self.assertFalse(order['admittedToFrozenInput'])
        ready = instant(saved['checkedAt'])
        early = as_of(FOLDER,ready-timedelta(microseconds=1))
        self.assertEqual(early['status'],'snapshot_cutoff_in_future')
        self.assertEqual(early['candidates'],[])
        self.assertEqual(as_of(FOLDER,ready),saved)

    def changed_directory(self, mutate):
        rows = deepcopy(read(FOLDER/'requests.json')[:2])
        run = read(FOLDER/'run.json')
        result = read(FOLDER/'result.json')
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            for row in rows:
                body = (FOLDER/(row['name']+'.body')).read_bytes()
                if row['name'] == 'mof_main_index':
                    body = mutate(body,row)
                self.assertEqual(len(row['attempts']),1)
                attempt, = row['attempts']
                digest = sha256(body).hexdigest()
                row.update(sha256=digest,bytes=len(body))
                attempt.update(sha256=digest,bytes=len(body),status=row['status'])
                (folder/(row['name']+'.body')).write_bytes(body)
                (folder/(attempt['name']+'.body')).write_bytes(body)
            return discovery(folder,rows,instant(run['startedAt']),instant(result['checkedAt']))

    def test_title_disagreement_preserves_both_listings_and_blocks_body_planning(self):
        def change(body,_):
            title = '全国社会保障基金境内投资管理办法'.encode()
            return body.replace(title,title+'（修订）'.encode(),1)

        _,_,candidates,jobs = self.changed_directory(change)
        order, = candidates.values()
        self.assertEqual(order['status'],'conflicting_directory_entries')
        self.assertEqual(len(order['listings']),2)
        self.assertFalse(order['reviewEligible'])
        self.assertEqual(jobs,{})

    def test_one_unavailable_directory_keeps_single_source_candidate_trace(self):
        def change(_,row):
            row.update(status=503,error='HTTP 503')
            return b'Unavailable'

        expected,_,candidates,jobs = self.changed_directory(change)
        self.assertEqual(expected['mof_main_index']['status'],'source_unavailable')
        order, = candidates.values()
        self.assertEqual([row['directory'] for row in order['listings']],['mof_tfs_index'])
        self.assertEqual(list(jobs),['order_4006050'])
        self.assertFalse(order['admittedToFrozenInput'])


if __name__ == '__main__':
    unittest.main()
