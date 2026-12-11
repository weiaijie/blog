"""Concurrent workbench requests share the audited quarterly disclosure read."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
import sys
from threading import Barrier, Event, Lock
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import etf_expansion_holdings as holdings


class ExpansionColdStartTests(unittest.TestCase):
    def setUp(self):
        holdings.verified_fund_data.cache_clear()
        self.addCleanup(holdings.verified_fund_data.cache_clear)

    def test_concurrent_allocations_share_one_cold_audit(self):
        count_lock = Lock()
        entered = Event()
        repeated = Event()
        release = Event()
        workers = 4
        start = Barrier(workers)
        reads = 0

        def audit(name):
            nonlocal reads
            if name == holdings.CATALOG:
                with count_lock:
                    reads += 1
                    if reads > 1:
                        repeated.set()
                entered.set()
                if not release.wait(timeout=3):
                    raise TimeoutError('Test did not release the first audited read')
            return {}

        def request(index):
            start.wait(timeout=3)
            return holdings.build(holdings.PUBLICATION + timedelta(days=1), {str(index): 1})

        government_funds = {code: {'positions': []} for code in holdings.GOVERNMENT}
        with (patch.object(holdings, 'checked_responses', side_effect=audit),
              patch.object(holdings, 'original_funds', return_value=government_funds),
              patch.object(holdings, 'candidate_fund', side_effect=lambda *args: {'positions': []}),
              patch.object(holdings, 'bond_identities', return_value=({}, {})),
              patch.object(holdings, 'portfolio_exposure', side_effect=lambda funds, weights, issues: weights),
              ThreadPoolExecutor(max_workers=workers) as pool):
            requests = [pool.submit(request, index) for index in range(workers)]
            try:
                self.assertTrue(entered.wait(timeout=3))
                self.assertFalse(repeated.wait(timeout=.2), 'Another request started a duplicate cold audit')
            finally:
                release.set()
            results = [pending.result(timeout=3) for pending in requests]

        self.assertEqual(reads, 1)
        self.assertEqual(holdings.verified_fund_data.cache_info().hits, workers - 1)
        self.assertEqual([item['portfolios']['requested'] for item in results],
                         [{str(index): 1} for index in range(workers)])

    def test_failed_cold_audit_is_retried(self):
        day = holdings.PUBLICATION + timedelta(days=1)
        with patch.object(holdings, 'checked_responses', side_effect=ValueError('invalid seal')) as verify:
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, 'invalid seal'):
                    holdings.build(day)
        self.assertEqual(verify.call_count, 2)
        self.assertEqual(holdings.verified_fund_data.cache_info().currsize, 0)
