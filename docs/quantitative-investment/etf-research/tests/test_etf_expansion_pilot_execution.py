"""Verify the execution-evidence boundary for the four admitted pilot ETFs."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import etf_expansion_api as api
from interactive_backtest import InputError

ROUTE = 'pilot-execution'
REPORT = 'reports/2026-12-12-expansion-pilot-execution-controls/evidence.json'
READY = datetime.fromisoformat('2026-12-11T20:29:54.203863+00:00')
NOW = READY + timedelta(minutes=1)
PILOT = {
    '510500': ('中证500', 'csi_500', 485, 242),
    '512100': ('中证1000', 'csi_1000', 485, 242),
    '510880': ('上证红利', 'sse_dividend', 485, 242),
    '511160': ('中证1–3年国债', 'short_government', 226, 0),
}


def observation(moment):
    return urlencode(dict(observedAt=moment.isoformat()))


class PilotExecutionTests(unittest.TestCase):
    def test_microsecond_cutoff_hides_unavailable_data_without_reading_files(self):
        self.assertEqual(api.PATHS[api.PREFIX + ROUTE], ROUTE)
        before = READY - timedelta(microseconds=1)
        with TemporaryDirectory() as temp:
            root = Path(temp) / 'missing-project'
            result = api.answer(ROUTE, observation(before), root, NOW)
            self.assertFalse(root.exists())
        self.assertEqual(result['status'], 'not_yet_available')
        self.assertEqual(result['pilotSize'], 4)
        self.assertEqual(result['candidates'], [])
        self.assertIsNone(result['strictFullVerified'])
        self.assertNotIn('reportPath', result)

        at_cutoff = api.answer(ROUTE, observation(READY), ROOT, NOW)
        shanghai = timezone(timedelta(hours=8))
        local_clock = api.answer(ROUTE, observation(READY.astimezone(shanghai)), ROOT, NOW)
        self.assertEqual(datetime.fromisoformat(local_clock['observedAt']), READY)
        self.assertEqual(local_clock, dict(at_cutoff, observedAt=READY.astimezone(shanghai).isoformat()))
        self.assertEqual(at_cutoff['status'], 'verified')
        self.assertEqual(at_cutoff['pilotSize'], 4)
        self.assertEqual(at_cutoff['strictFullVerified'], 0)
        self.assertEqual(at_cutoff['reportPath'], REPORT)
        self.assertEqual(datetime.fromisoformat(at_cutoff['evidenceReadyAt']), READY)

    def test_windows_registration_quote_fields_and_unknown_execution_match_sealed_evidence(self):
        report = json.loads((ROOT / REPORT).read_bytes())
        result = api.answer(ROUTE, '', ROOT, NOW)
        candidates = result['candidates']
        self.assertEqual([item['code'] for item in candidates], list(PILOT))
        self.assertEqual(result['strictFullVerified'], 0)
        for item in candidates:
            code = item['code']
            with self.subTest(code=code):
                archived = report['funds'][code]
                name, pair, one_year, two_years = PILOT[code]
                self.assertEqual((item['name'], item['pairId'], item['historicalStatus']), (name, pair, 'admitted'))
                self.assertEqual(item['windowCounts'], {'1': one_year, '2': two_years})
                self.assertEqual(item['dailyVerified'], archived['dailyVerified'])
                self.assertEqual((item['from'], item['through']), (archived['from'], archived['through']))
                self.assertEqual(item['officialRegisterRows'], 0)
                self.assertIs(item['dailyTrackingVerified'], True)
                self.assertIs(item['independentIntradayVerified'], False)
                self.assertIs(item['actualExecutionVerified'], False)
                self.assertTrue(item['barriers'])
                self.assertTrue(all(isinstance(value, str) and value for value in item['barriers']))

                maker = archived['historicalMakerNotice']
                source = report['marketMaking']['sseMarketMakerNoticesAndCurrentRule'][maker['sourceFile']]
                self.assertEqual(item['marketMaker'], dict(
                    maker=maker['maker'], effectiveDate=maker['effectiveDate'],
                    availabilityAtSpecificTimesVerified=False, url=source['url'],
                ))
                sample = archived['l1Sample']
                if sample is None:
                    self.assertIsNone(item['quoteSample'])
                else:
                    self.assertEqual(item['quoteSample'], dict(
                        sample, sourceUrl=report['snapshot']['source']['url'], outsideResearchPeriod=True,
                    ))
                    self.assertLess(datetime.fromisoformat(sample['exchangeStamp']).date().isoformat(), archived['from'])
        self.assertEqual(candidates[0]['quoteSample']['bestBid'], {'price': '6.071', 'shares': 91500})
        self.assertEqual(candidates[1]['quoteSample']['bestAsk'], {'price': '2.621', 'shares': 2770000})
        self.assertEqual(candidates[2]['quoteSample']['fiveLevelAskShares'], 487000)

    def test_rejects_other_parameters_duplicate_or_invalid_observation_and_future_time(self):
        bad_queries = (
            'asOf=2026-12-12',
            'code=510500',
            observation(READY) + '&' + observation(READY),
            'observedAt=',
            'observedAt=2026-12-11T20:29:54.203863',
            observation(NOW + timedelta(microseconds=1)),
        )
        for query in bad_queries:
            with self.subTest(query=query), self.assertRaises(InputError):
                api.answer(ROUTE, query, ROOT, NOW)

    def test_changed_evidence_digest_fails_before_loading_qualification_data(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / REPORT
            path.parent.mkdir(parents=True)
            original = (ROOT / REPORT).read_bytes()
            changed = original + b'\n'
            self.assertEqual(json.loads(changed), json.loads(original))
            path.write_bytes(changed)
            with self.assertRaisesRegex(ValueError, 'checksum differs'):
                api.answer(ROUTE, observation(READY), root, NOW)

    def test_qualification_count_disagreement_does_not_publish_partial_evidence(self):
        ledger = api.answer('qualifications', '', ROOT, NOW)
        fund = next(row for row in ledger['rows'] if row['code'] == '510500')
        gate = next(row for row in fund['gates'] if row['label'] == '日线与量额')
        gate['evidence']['verifiedPriceVolumeDays'] += 1
        with patch.object(api, 'qualifications', return_value=ledger):
            with self.assertRaisesRegex(ValueError, 'disagrees with the qualification of 510500'):
                api.answer(ROUTE, observation(READY), ROOT, NOW)


if __name__ == '__main__':
    unittest.main()
