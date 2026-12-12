"""A research cutoff and its actual public-readback instant are independent."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import etf_expansion_api as api
from interactive_backtest import InputError
from readback_clock import check_readback_clock

ROUTE = 'index-weight-evidence'
RECEIPT = json.loads((ROOT / api.INDEX_WEIGHT_READBACK).read_bytes())
READY = datetime.fromisoformat(RECEIPT['observedAt'])
NOW = READY + timedelta(minutes=1)


def query(day, observed=READY, root=ROOT):
    return api.answer(ROUTE, urlencode(dict(asOf=day, observedAt=observed.isoformat())), root, NOW)


class IndexWeightEvidenceTests(unittest.TestCase):
    def test_exact_observation_gate_and_invalid_queries(self):
        self.assertEqual(api.PATHS[api.PREFIX + ROUTE], ROUTE)
        check_readback_clock(RECEIPT)
        self.assertTrue(RECEIPT['verificationClock']['ntpSynchronized'])
        before = query('2026-12-12', READY - timedelta(microseconds=1))
        self.assertEqual((before['status'], before['publishedAt'], before['studies']),
                         ('not_yet_available', None, {}))
        early = query('2026-09-29')
        self.assertEqual((early['status'], early['studies']), ('not_yet_available', {}))
        for invalid in ('observedAt=2026-12-12', 'asOf=2026-12-13', 'weight=0.50', 'asOf=2026-9-30'):
            with self.subTest(query=invalid), self.assertRaises(InputError):
                api.answer(ROUTE, invalid, ROOT, NOW)

    def test_quarterly_scope_and_later_chart(self):
        studies = query('2026-09-30')['studies']
        self.assertEqual(set(studies), {'quarterFunds', 'spxAmd'})
        funds = studies['quarterFunds']['report']['funds']
        self.assertEqual(set(funds), {'510300', '513100', '513500'})
        self.assertEqual(funds['513100']['total']['fundNavWeightPct'], '42.31452547')
        self.assertEqual(funds['513100']['total']['normalizedStockWeightPct'], '46.86827594')
        amd = studies['spxAmd']['report']['conclusions']
        self.assertEqual(amd['amdReportedBenchmarkPercent'], '1.51')
        self.assertIsNone(amd['amdSeptemberCloseIssuerRank'])
        self.assertNotIn('octoberFirstDayChartPercent', amd)
        october = query('2026-10-01')['studies']['spxAmd']['report']['conclusions']
        self.assertEqual(october['octoberFirstDayChartPercent'], '41')

    def test_date_only_is_what_could_have_been_known_by_that_local_day(self):
        implicit = api.answer(ROUTE, 'asOf=2026-12-07', ROOT, NOW)
        self.assertEqual((implicit['observedAt'], implicit['studies']),
                         ('2026-12-07T15:59:59.999999+00:00', {}))
        self.assertIn('hkDaily', query('2026-12-07')['studies'])
        today = api.answer(ROUTE, 'asOf=2026-12-12', ROOT, NOW)
        self.assertEqual(today, api.answer(ROUTE, '', ROOT, NOW))
        self.assertEqual(today['observedAt'], NOW.isoformat())

    def test_daily_slices_and_full_sources(self):
        self.assertNotIn('hkDaily', query('2026-12-03')['studies'])
        for day, expected in [('2026-12-04', ['2026-12-04']),
                              ('2026-12-06', ['2026-12-04']),
                              ('2026-12-07', ['2026-12-04', '2026-12-07']),
                              ('2026-12-10', ['2026-12-04', '2026-12-07'])]:
            hk = query(day)['studies']['hkDaily']['report']
            for index in hk['indexes'].values():
                self.assertEqual(list(index['dates']), expected)
                self.assertEqual('december4To7' in index, len(expected) == 2)
            self.assertEqual(list(hk['portfolioOverlap']['dates']), expected)
        full = query('2026-12-11')
        self.assertEqual(full['publishedAt'], RECEIPT['verifiedAt'])
        self.assertEqual(full['status'], 'verified')
        self.assertEqual(len(full['studies']), 3)
        for study in full['studies'].values():
            path = study['sourcePath']
            self.assertEqual(study['report'], json.loads((ROOT / path).read_bytes()))
            self.assertEqual((study['sourceCommit'], study['sha256']), (RECEIPT['commit'], RECEIPT['files'][path]))
        overlap = full['studies']['hkDaily']['report']['portfolioOverlap']['dates']['2026-12-11']
        self.assertEqual((overlap['commonHongKongSecurityCodes'], overlap['combinedContributionPct']), (21, '29.1450'))

    def test_digest_gate_for_each_report_and_receipt(self):
        files = [api.INDEX_WEIGHT_READBACK, *RECEIPT['files']]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in files:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, root / name)
            for name in files:
                with self.subTest(name=name):
                    with (root / name).open('ab') as f:
                        f.write(b' ')
                    with self.assertRaisesRegex(ValueError, 'digest differs'):
                        query('2026-12-11', root=root)
                    shutil.copyfile(ROOT / name, root / name)
