"""Reproduce the 513100 official event checks before the separate April 2025 gap."""

import argparse
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from pypdf import PdfReader

REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from audit_etf_candidate_notices import (  # noqa: E402
    CATALOG, Capture, adjustments, checked_catalog, fee_summaries,
)
from audit_suspensions import validate as validate_register  # noqa: E402

CODE = '513100'
START, END = date(2023, 1, 3), date(2025, 4, 3)
SOURCE = 'reports/2026-12-11-nasdaq-pre-gap/events-sources/'
SEALS = {
    'initial': '950a819562ce147fc5cad2d5659f2e7e02342006f8521e522f566aff37f9f978',
    'windows-fallback': '499d387d7a2f1fde4965ed72d976ea825c7c42180c9b7347b2e0381464aa5c61',
    'q1-fallback': 'fb855c15645e04c205a2b84a4b0040b5682e1ccb6e8c0e9cbe6b4d2eb0b0ed9c',
    'official-documents': '3eb7c11eba7c6dea943cbea6c6948263cef67e629e7d4d584ee822eaa4731119',
    'supplemental': '5339d891550b663a517770dd63fdd947b2f12ab6f8691f688b72d336bd0c85a6',
}
SSE = 'https://www.sse.com.cn'
HALT_TITLE = re.compile('停牌|复牌|暂停交易|恢复交易')
CAPITAL_TITLE = re.compile('分红|收益分配|利润分配|权益分派|除息|折算|拆分|份额合并')


class CapturedZip:
    def __init__(self, batch):
        self.path = f'{SOURCE}{batch}.zip'
        blob = (ROOT / self.path).read_bytes()
        if sha256(blob).hexdigest() != SEALS[batch]:
            raise ValueError(f'Archive seal differs: {batch}')
        self.blob = blob
        self.by_name = {row['name']: row for row in json.loads(self.read('requests.json'))}

    def read(self, name):
        with ZipFile(BytesIO(self.blob)) as contents:
            return contents.read(name)

    def body(self, row):
        body = self.read(row['name'] + '.body')
        started = datetime.fromisoformat(row['requested_at_utc'])
        received = datetime.fromisoformat(row['received_at_utc'])
        if (row['status'] != 200 or row['exit_code'] or row['error'] or row['effective_url'] != row['url']
                or not body or len(body) != row['bytes'] or sha256(body).hexdigest() != row['sha256']
                or started.utcoffset() is None or received.utcoffset() is None or received < started
                or received.date() <= END):
            raise ValueError(f'Unqualified response: {row["name"]}')
        return body


def reference(row, archive):
    return dict(source=row['url'], sourceSha256=row['sha256'], archive=archive, member=row['name'] + '.body',
                requestedAtUtc=row['requested_at_utc'], receivedAtUtc=row.get('received_at_utc'))


def pdf_text(body):
    if not body.startswith(b'%PDF-'):
        raise ValueError('Disclosure is not a PDF')
    return re.sub(r'\s+', '', ''.join(page.extract_text() for page in PdfReader(BytesIO(body)).pages)
                  ).replace('：', ':').replace('％', '%')


class Documents:
    def __init__(self, archives):
        self.records = {row['url']: (archive, row) for archive in archives for row in archive.by_name.values()
                        if row['status'] == 200 and not row['exit_code']}
        self.by_url = {url: row for url, (_, row) in self.records.items()}

    def pdf_text(self, row):
        return pdf_text(self.records[row['url']][0].body(row))

    def reference(self, url):
        archive, row = self.records[url]
        return reference(row, archive.path)


def registry(archive, name, start, end, code):
    row = archive.by_name[name]
    params = parse_qs(urlsplit(row['url']).query, keep_blank_values=True)
    if [params[key][0] for key in ('secCode', 'startDate', 'endDate')] != [
            code, start.replace('-', ''), end.replace('-', '')]:
        raise ValueError(f'Register scope differs: {name}')
    records, total = validate_register(dict(row, final_url=row['effective_url']), archive.body(row))
    selected = [entry for entry in records if entry['secCode'] == CODE]
    return selected, dict(reference(row, archive.path), start=start, through=end,
                          returnedRows=total, targetRows=len(selected))


def audit():
    captures = {name: CapturedZip(name) for name in SEALS}
    initial, recovery, quarter = (captures[name] for name in ('initial', 'windows-fallback', 'q1-fallback'))
    docs = Documents([recovery, captures['official-documents'], captures['supplemental']])
    old = Capture(ROOT / 'reports/2026-12-11-etf-official-notices/captures' / CATALOG)
    catalog_sources, recorded = [], []
    for archive, name, start, end in (
        (recovery, 'catalog_gap', START, date(2023, 12, 10)),
        (old, 'catalog_513100_2023', date(2023, 12, 11), date(2023, 12, 31)),
        (initial, 'catalog_2024', date(2024, 1, 1), date(2024, 12, 31)),
        (initial, 'catalog_2025_early', date(2025, 1, 1), END),
    ):
        rows = checked_catalog(archive, name, CODE, start, end)
        row = archive.by_name[name]
        path = archive.directory.relative_to(ROOT).as_posix() if archive is old else archive.path
        catalog_sources.append(dict(reference(row, path), start=str(start), through=str(end), rows=len(rows)))
        recorded.extend(rows)
    if any(CAPITAL_TITLE.search(row['TITLE']) or HALT_TITLE.search(row['TITLE']) for row in recorded):
        raise ValueError('Unclassified distribution, conversion or halt in the dated catalog')

    target_scopes = (
        ('register_2023_full', '2023-01-03', '2023-12-10'),
        ('register_2023_old', '2023-12-11', '2023-12-31'),
        ('register_2024_full', '2024-01-01', '2024-12-31'),
        ('register_2025_early', '2025-01-01', '2025-04-03'),
    )
    target = [registry(recovery, n, a, b, CODE) for n, a, b in target_scopes]
    market = [registry(source, name, start, end, '') for source, name, start, end in (
        (quarter, 'q1_attempt_1', '2023-01-03', '2023-03-31'),
        (recovery, 'register_market_2023_q2', '2023-04-01', '2023-06-30'),
        (initial, 'register_market_2023_q3', '2023-07-01', '2023-09-30'),
        (recovery, 'register_market_2023_q4', '2023-10-01', '2023-12-10'),
        (recovery, 'register_market_2023_old', '2023-12-11', '2023-12-31'),
        (recovery, 'register_market_2024_q1', '2024-01-01', '2024-03-31'),
        (initial, 'register_market_2024_q2', '2024-04-01', '2024-06-30'),
        (recovery, 'register_market_2024_q3', '2024-07-01', '2024-09-30'),
        (recovery, 'register_market_2024_q4', '2024-10-01', '2024-12-31'),
        (initial, 'register_market_2025_q1', '2025-01-01', '2025-03-31'),
        (initial, 'register_market_2025_q2partial', '2025-04-01', '2025-04-03'),
    )]
    if any(records for records, _ in target + market):
        raise ValueError('Registry contains an unreviewed 513100 halt')

    annuals = []
    for year, name in ((2023, 'annual_2023'), (2024, 'annual_2024')):
        request = recovery.by_name[name]
        hits = [row for row in recorded if row['TITLE'].endswith(f'{year}年年度报告')]
        text = docs.pdf_text(request)
        if (len(hits) != 1 or SSE + hits[0]['URL'] != request['url'] or CODE not in text
                or f'{year}年年度报告' not in text or '本基金过去三年未进行利润分配' not in text):
            raise ValueError(f'Annual distribution control differs: {year}')
        annuals.append(dict(reference(request, recovery.path), year=year))
    previous = ROOT / 'reports/2026-12-11-nasdaq-post-gap/period-documents'
    interim = (previous / 'interim_2025.body').read_bytes()
    interim_hash = '078841ad7094c0ddab8c4c082e979ea5b568fe2e927fdd987a1917c1a796c874'
    receipt, = (row for row in json.loads((previous / 'requests.json').read_bytes())
                if row['name'] == 'interim_2025')
    text = pdf_text(interim)
    if (sha256(interim).hexdigest() != interim_hash or '2025年中期报告' not in text or CODE not in text
            or receipt['sha256'] != interim_hash or receipt['bytes'] != len(interim)
            or receipt['url'] != receipt['effective_url'] or receipt['status'] != 200
            or '6.4.11利润分配情况本基金本报告期内无利润分配' not in text):
        raise ValueError('2025 H1 distribution control differs')
    annuals.append(dict(reference(receipt, previous.relative_to(ROOT).as_posix()), year=2025, period='H1'))

    fee_reference = captures['supplemental'].by_name['pre_sample_fee']
    earlier = checked_catalog(initial, 'catalog_2022', CODE, date(2022, 1, 1), date(2022, 12, 31))
    historical = [row for row in earlier if SSE + row['URL'] == fee_reference['url']]
    if len(historical) != 1:
        raise ValueError('Missing pre-sample product fee document')
    fees = fee_summaries(docs, CODE, sorted(historical + recorded, key=lambda row: row['SSEDATE']))
    changes = adjustments(docs, CODE, recorded)
    for row in fees + changes:
        row.update(docs.reference(row['source']))
    if any((row['managementAnnualPct'], row['custodyAnnualPct']) != ('0.60', '0.20') for row in fees):
        raise ValueError('Unexpected management or custody rate')
    if [(row['type'], row['effectiveDate']) for row in changes] != [
        ('index_license_fee_paid_by_manager', '2025-03-21'),
    ]:
        raise ValueError('Unexpected contract adjustment')

    split_notice, split_result, cninfo = [recovery.by_name[name] for name in (
        'split_notice', 'split_result_sse', 'split_result_cninfo',
    )]
    if (any(row['url'] not in {SSE + entry['URL'] for entry in earlier}
            for row in (split_notice, split_result)) or recovery.body(split_result) != recovery.body(cninfo)):
        raise ValueError('Split is not bound to both official disclosure records')
    plan, result = docs.pdf_text(split_notice), docs.pdf_text(split_result)
    if (any(phrase not in plan for phrase in ('2022年1月12日', '2022年1月13日', '2022年1月14日', '1:5', '停牌'))
            or any(phrase not in result for phrase in ('2022年1月13日', '2022年1月14日', '713,622,120',
                                                        '3,568,110,600', '恢复交易'))):
        raise ValueError('Split dates, ratio or resumed trading differs')

    primary = [row for row in recorded if '暂停申购' in row['TITLE'] or '暂停赎回' in row['TITLE']]
    primary_reviewed = []
    for row in primary:
        url = SSE + row['URL']
        if row['SSEDATE'] > '2023-12-10':
            continue
        text = docs.pdf_text(docs.by_url[url])
        if '基金主代码513100' not in text or not re.search('暂停.{0,12}(申购|赎回)', text):
            raise ValueError('Early primary market notice lacks scope')
        primary_reviewed.append(dict(docs.reference(url), title=row['TITLE'], announced=row['SSEDATE']))
    return {
        'code': CODE, 'from': str(START), 'through': str(END), 'catalogRows': len(recorded),
        'matchesQuarterMarketRegister': True, 'targetRegisterRows': 0, 'secondaryHalts': [],
        'dividends': [], 'productFeeObservations': fees, 'contractAndFeeChanges': changes,
        'prelistingConversion': None, 'catalogEvidence': catalog_sources,
        'targetRegisterEvidence': [proof for _, proof in target],
        'marketRegisterEvidence': [proof for _, proof in market],
        'zeroDistributionControls': annuals,
        'priorShareSplit': dict(recordDay='2022-01-12', effectiveDay='2022-01-13', resumeDay='2022-01-14',
                                newSharesPerOldShare='5', source=[docs.reference(row['url']) for row in
                                                               (split_notice, split_result, cninfo)]),
        'primarySuspensionTitles': len(primary), 'fullTextPrimaryNoticesInGap': primary_reviewed,
        'independentIntradaySuspensionCensus': None,
        'percentageFeeScope': 'fund_level_observation_no_second_charge_to_trading_account',
        'sourcesSha256': SEALS,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=REPORT / 'event-proof.json')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    expected = (json.dumps(audit(), ensure_ascii=False, indent=2) + '\n').encode()
    if args.check:
        if args.output.read_bytes() != expected:
            raise ValueError('Sealed event proof does not match recomputed bytes')
    else:
        args.output.write_bytes(expected)
    print(sha256(expected).hexdigest())


if __name__ == '__main__':
    main()
