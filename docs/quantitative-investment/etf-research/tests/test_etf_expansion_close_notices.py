"""Validate catalog boundaries against the actual SSE and CNINFO close receipts."""

from datetime import date
import json
from pathlib import Path
import sys
import unittest
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from collect_etf_expansion import close_jobs
from etf_expansion_close_notices import catalog_check


SNAPSHOTS = ROOT / 'data/snapshots'
EMPTY = SNAPSHOTS / 'etf-expansion-2026-12-10-close-20261211T071426Z-f12085ca/primary'
CNINFO = SNAPSHOTS / '20261204T071301151630Z-cninfo-fund-scope-control/fund_catalog_159920.body'
SSE = (ROOT / 'reports/2026-12-11-etf-official-notices/captures'
       / '20261211T072747Z-candidate-official-catalog-and-register/catalog_518880_2025.body')


def close_job(code, start, end):
    exchange = 'sz' if code == '159920' else 'sh'
    return next(job for job in close_jobs([dict(code=code, exchange=exchange)], end, start)
                if job['name'] == 'catalog_' + code)


class ExpansionCloseNoticeTests(unittest.TestCase):
    def test_actual_close_receipts_establish_two_legitimate_empty_catalogs(self):
        day = date(2026, 12, 10)
        for code, provider in [('518880', 'sse'), ('159920', 'cninfo')]:
            with self.subTest(provider=provider):
                request = next(row for row in json.loads((EMPTY / 'requests.json').read_bytes())
                               if row['name'] == 'catalog_' + code)
                raw = (EMPTY / (request['name'] + '.body')).read_bytes()
                self.assertEqual(catalog_check(request, raw, code, day, day), {
                    'status': 'complete', 'provider': provider, 'code': code,
                    'fromDate': str(day), 'through': str(day), 'count': 0, 'rows': [],
                })

    def test_positive_sse_decodes_the_fund_dated_pdf_and_cninfo_uses_shanghai_date(self):
        start, end = date(2025, 1, 1), date(2025, 12, 31)
        proof = catalog_check(close_job('518880', start, end), SSE.read_bytes(), '518880', start, end)
        self.assertEqual(proof['count'], 24)
        self.assertEqual(proof['rows'][0]['date'], '2025-03-31')
        self.assertTrue(proof['rows'][0]['url'].endswith('/2025-03-31/518880_20250331_1BBG.pdf'))
        start, end = date(2026, 10, 26), date(2026, 12, 4)
        proof = catalog_check(close_job('159920', start, end), CNINFO.read_bytes(), '159920', start, end)
        self.assertEqual(proof['count'], 2)
        self.assertEqual(proof['rows'][0]['date'], '2026-11-02')
        self.assertEqual(proof['rows'][0]['url'], 'https://static.cninfo.com.cn/finalpage/2026-11-02/1225648399.PDF')
        self.assertIn('新增申购赎回', proof['rows'][0]['title'])

    def test_empty_response_cannot_hide_different_dates_or_duplicate_request_params(self):
        day = date(2026, 12, 10)
        sh = close_job('518880', day, day)
        endpoint = urlsplit(sh['url'])
        query = parse_qsl(endpoint.query, keep_blank_values=True)
        sh['url'] = urlunsplit(endpoint._replace(query=urlencode(query + [('END_DATE', str(day))])))
        with self.assertRaisesRegex(ValueError, 'scope'):
            catalog_check(sh, (EMPTY / 'catalog_518880.body').read_bytes(), '518880', day, day)
        sz = close_job('159920', date(2026, 12, 9), day)
        with self.assertRaisesRegex(ValueError, 'scope'):
            catalog_check(sz, (EMPTY / 'catalog_159920.body').read_bytes(), '159920', day, day)

    def test_sse_rejects_first_page_only_wrong_security_stale_date_and_wrong_document(self):
        start, end = date(2025, 1, 1), date(2025, 12, 31)
        job = close_job('518880', start, end)
        raw = SSE.read_bytes()
        for kind in ('page_count', 'fund', 'date', 'path', 'duplicate'):
            with self.subTest(kind=kind):
                body = json.loads(raw)
                rows = body['result']
                if kind == 'page_count':
                    body['pageHelp']['pageCount'] = 2
                if kind == 'fund':
                    rows[0]['SECURITY_CODE'] = '510300'
                if kind == 'date':
                    rows[0]['SSEDATE'] = '2024-03-31'
                if kind == 'path':
                    rows[0]['URL'] = rows[0]['URL'].replace('/2025-03-31/', '/2025-04-01/')
                if kind == 'duplicate':
                    rows[1] = rows[0]
                body['pageHelp']['data'] = rows
                with self.assertRaises(ValueError):
                    catalog_check(job, json.dumps(body).encode(), '518880', start, end)

    def test_cninfo_rejects_broken_empty_marker_more_pages_and_conflicting_rows(self):
        start, end = date(2026, 10, 26), date(2026, 12, 4)
        job = close_job('159920', start, end)
        for kind in ('empty_marker', 'more', 'totals', 'org', 'document_date', 'double'):
            with self.subTest(kind=kind):
                body = json.loads(CNINFO.read_bytes())
                if kind == 'empty_marker':
                    body['announcements'] = None
                if kind == 'more':
                    body['hasMore'] = True
                if kind == 'totals':
                    body['totalRecordNum'] += 1
                if kind == 'org':
                    body['announcements'][0]['orgId'] = 'jjjl0000032'
                if kind == 'document_date':
                    body['announcements'][0]['adjunctUrl'] = 'finalpage/2026-11-01/1225648399.PDF'
                if kind == 'double':
                    body['announcements'][1] = body['announcements'][0]
                with self.assertRaises(ValueError):
                    catalog_check(job, json.dumps(body).encode(), '159920', start, end)

    def test_response_transport_redirect_and_non_catalog_fail(self):
        day = date(2026, 12, 10)
        job = close_job('518880', day, day)
        with self.assertRaises(ValueError):
            catalog_check(job, b'<html>unavailable</html>', '518880', day, day)
        with self.assertRaises(ValueError):
            catalog_check(job, b'{"result":[]}', '518880', day, day)
        with self.assertRaisesRegex(ValueError, 'redirected'):
            catalog_check(dict(job, effective_url='https://www.sse.com.cn/'),
                          (EMPTY / 'catalog_518880.body').read_bytes(), '518880', day, day)


if __name__ == '__main__':
    unittest.main()

