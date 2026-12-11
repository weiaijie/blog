"""Replay the candidate ETF historical event evidence from sealed SSE captures."""

import argparse
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlparse

from pypdf import PdfReader

from audit_suspensions import validate as validate_register

ROOT = Path(__file__).resolve().parents[1]
CATALOG = '20261211T072747Z-candidate-official-catalog-and-register'
DOCUMENTS = '20261211T072850Z-candidate-event-documents'
LAUNCH = '20261211T073040Z-candidate-launch-and-intraday'
CAPTURE_SEALS = {
    CATALOG: '78bc77b923be1e4836a1f6bf032b3cffff631b1112184dc5e563a6e3e73f370a',
    DOCUMENTS: '2ca76b9e9ba838f69cd46559b950d76120ddae017725b35793b2da3b13513238',
    LAUNCH: 'a3b38960e6c85079878b731b47f50d733277be7b6b926f3e03b6019beeefb647',
}
EARLIEST = date(2023, 12, 11)
THROUGH = date(2026, 12, 10)
STARTS = {
    '510500': EARLIEST, '512100': EARLIEST, '510880': EARLIEST, '513180': EARLIEST,
    '513100': EARLIEST, '511160': date(2025, 1, 6), '511130': date(2024, 3, 28), '518880': EARLIEST,
}
PILOT = ('510500', '512100', '510880', '511160')
LAUNCH_CATALOG_DATES = {
    '511130': (date(2024, 3, 1), date(2024, 3, 27)),
    '511160': (date(2024, 12, 1), date(2025, 1, 5)),
}
LEGAL_NAMES = {
    '510880': '上证红利交易型开放式指数证券投资基金',
    '513100': '纳斯达克100交易型开放式指数证券投资基金',
}
CHINESE_DAY = r'(20\d{2})年(\d{1,2})月(\d{1,2})日'
AMOUNT = r'本次分红方案[（(]单位:元/10份基金份额[）)]([0-9]+(?:\.[0-9]+)?)'


class Capture:
    def __init__(self, directory, supplemental=None):
        self.directory = directory
        self.supplemental = supplemental
        manifest = (directory / 'manifest.json').read_bytes()
        if hashlib.sha256(manifest).hexdigest() != CAPTURE_SEALS[directory.name]:
            raise ValueError('SSE capture manifest differs from reviewed bytes')
        self.manifest = json.loads(manifest)
        self.requests = json.loads(self.body_bytes('requests.json'))
        self.by_url = {request['url']: request for request in self.requests}
        self.by_name = {request['name']: request for request in self.requests}
        if len(self.by_name) != len(self.requests) or len(self.by_url) != len(self.requests):
            raise ValueError('Repeated request name or URL')
        if set(self.manifest) != {'requests.json', *(name + '.body' for name in self.by_name)}:
            raise ValueError('Unexpected manifest crawl scope')

    def body_bytes(self, filename):
        file = self.directory / filename
        if self.supplemental is not None and not file.exists() and filename.endswith('.body'):
            file = self.supplemental / filename
        content = file.read_bytes()
        if hashlib.sha256(content).hexdigest() != self.manifest[filename]:
            raise ValueError('Captured body hash differs: ' + filename)
        return content

    def body(self, request):
        name = request['name'] + '.body'
        time = datetime.fromisoformat(request['requested_at_utc'])
        if (time.utcoffset() is None or time.date() <= THROUGH
                or request['status'] != 200 or request['exit_code'] or request['error']
                or request['effective_url'] != request['url']
                or request['sha256'] != self.manifest[name]):
            raise ValueError('Unqualified capture: ' + name)
        content = self.body_bytes(name)
        if not content or len(content) != request['bytes']:
            raise ValueError('Invalid capture length: ' + name)
        return content

    def pdf_text(self, request):
        from io import BytesIO

        pdf = PdfReader(BytesIO(self.body(request)))
        pages = [page.extract_text() for page in pdf.pages]
        return re.sub(r'\s+', '', ''.join(pages)).replace('：', ':').replace('％', '%')


def checked_catalog(capture, name, code, start, through):
    request = capture.by_name[name]
    url = urlparse(request['url'])
    query = parse_qs(url.query, keep_blank_values=True)
    if (url.scheme, url.netloc, url.path) != ('https', 'query.sse.com.cn', '/commonQuery.do'):
        raise ValueError('Unqualified catalog endpoint')
    expected = dict(sqlId='COMMON_PL_JJXX_JJGG_NEW_L', SECURITY_CODE=code,
                    TITLE='', START_DATE=str(start), END_DATE=str(through))
    if not all(query.get(k) == [v] for k, v in expected.items()):
        raise ValueError('Catalog request scope differs')
    payload = json.loads(capture.body(request))
    page = payload['pageHelp']
    rows = payload['result']
    if (payload.get('actionErrors') or payload.get('fieldErrors')
            or payload['sqlId'] != expected['sqlId']
            or page['pageNo'] != 1 or page['pageCount'] != int(bool(rows))
            or page['total'] != len(rows) or page['data'] != rows):
        raise ValueError('Incomplete candidate catalog')
    if (len({row['URL'] for row in rows}) != len(rows)
            or any(row['SECURITY_CODE'] != code or not str(start) <= row['SSEDATE'] <= str(through)
                   or not row['URL'].startswith('/disclosure/fund/announcement/')
                   for row in rows)):
        raise ValueError('Catalog dates, fund identity or document links differ')
    return rows


def annual_catalog(capture, code):
    rows = []
    for year in range(2023, 2027):
        start = max(STARTS[code], date(year, 1, 1))
        end = min(THROUGH, date(year, 12, 31))
        if start <= end:
            rows.extend(checked_catalog(capture, f'catalog_{code}_{year}', code, start, end))
    return sorted(rows, key=lambda row: (row['SSEDATE'], row['URL']))


def register(capture, name, code, start, through):
    request = capture.by_name[name]
    params = parse_qs(urlparse(request['url']).query, keep_blank_values=True)
    dates = [start.strftime('%Y%m%d'), through.strftime('%Y%m%d')]
    if params.get('secCode') != [code] or [params[k][0] for k in ('startDate', 'endDate')] != dates:
        raise ValueError('Incorrect halt register scope')
    rows, _ = validate_register(dict(request, final_url=request['effective_url']), capture.body(request))
    return rows


def register_control(capture):
    rows = []
    quarters = (((1, 1), (3, 31)), ((4, 1), (6, 30)), ((7, 1), (9, 30)), ((10, 1), (12, 31)))
    for year in range(2023, 2027):
        for q, (begin, end) in enumerate(quarters, 1):
            start = max(EARLIEST, date(year, *begin))
            through = min(THROUGH, date(year, *end))
            if start <= through:
                rows.extend(register(capture, f'register_market_{year}_{q}', '', start, through))
    return rows


def date_match(text, label):
    target = re.search(label + CHINESE_DAY, text)
    if target is None:
        raise ValueError('Missing event date: ' + label)
    return date(*(int(n) for n in target.groups()))


def evidence(row, request):
    return {
        'announced': row['SSEDATE'],
        'title': row['TITLE'],
        'source': request['url'],
        'sourceSha256': request['sha256'],
        'receivedAtUtc': request['requested_at_utc'],
    }


def from_catalog(capture, row):
    return capture.by_url['https://www.sse.com.cn' + row['URL']]


def dividends(capture, code, rows):
    events = []
    for row in rows:
        if not re.search('分红|收益分配', row['TITLE']):
            continue
        req = from_catalog(capture, row)
        text = capture.pdf_text(req)
        amount = re.search(AMOUNT, text)
        if amount is None or '基金主代码' + code not in text:
            raise ValueError('Unreviewed distribution document: ' + req['url'])
        record = date_match(text, '权益登记日')
        ex = date_match(text, '除息日')
        pay = date_match(text, '现金红利发放日')
        if not date.fromisoformat(row['SSEDATE']) <= record < ex <= pay <= THROUGH:
            raise ValueError('Invalid cash distribution sequence')
        events.append({
            **evidence(row, req), 'recordDate': str(record), 'exDate': str(ex),
            'paymentDate': str(pay), 'amountPerShare': str((Decimal(amount[1]) / 10).normalize()),
        })
    if len({row['exDate'] for row in events}) != len(events):
        raise ValueError('Conflicting notices for the same dividend date')
    return events


def first_listing(catalogs, documents, code):
    start, end = LAUNCH_CATALOG_DATES[code]
    rows = checked_catalog(catalogs, 'launch_catalog_' + code, code, start, end)
    def find(token):
        found = [row for row in rows if row['TITLE'].endswith(token)]
        if len(found) != 1:
            raise ValueError('Ambiguous prelisting document: ' + token)
        req = from_catalog(documents, found[0])
        return documents.pdf_text(req), evidence(found[0], req)

    listing, listing_evidence = find('上市交易公告书')
    conversion, conversion_evidence = find('基金份额折算的公告')
    result, result_evidence = find('基金份额折算结果的公告')
    listed = date_match(listing, '上市时间:')
    converted = date_match(conversion, '决定')
    formula = '折算后基金份额持有人持有的基金份额=折算前基金份额持有人持有的基金份额/100'
    converted_day = f'{converted.year}年{converted.month}月{converted.day}日'
    if (listed != STARTS[code] or not start <= converted < listed
            or formula not in conversion or formula not in result or converted_day not in result
            or code not in listing or code not in result):
        raise ValueError('Prelisting fold differs from listing notice or settlement')
    return {
        'listingDate': str(listed), 'conversionDate': str(converted), 'newSharesPerOldShare': '0.01',
        'standingAtListing': 'post_conversion', 'listingNotice': listing_evidence,
        'conversionNotice': conversion_evidence, 'resultNotice': result_evidence,
    }


def zero_distribution_controls(capture, rows):
    controls = []
    for title in ('2025年年度报告', '2026年中期报告'):
        matches = [row for row in rows if row['TITLE'].endswith(title)]
        if len(matches) != 1:
            raise ValueError('Ambiguous annual or semiannual distribution record')
        req = from_catalog(capture, matches[0])
        if '本基金本报告期未进行利润分配' not in capture.pdf_text(req):
            raise ValueError('Periodic report does not confirm the no-distribution control')
        controls.append(evidence(matches[0], req))
    return controls


def fee_summaries(capture, code, rows):
    observations = []
    for row in rows:
        if '资料概要' not in row['TITLE']:
            continue
        req = from_catalog(capture, row)
        text = capture.pdf_text(req)
        if '基金代码' + code not in text and '基金主代码' + code not in text:
            raise ValueError('Fund name or code not bound to product summary')
        values = [re.search(label + r'(?:固定费率|固定比例|-)?([0-9]+(?:\.[0-9]+)?)%', text)
                  for label in ('管理费', '托管费')]
        if any(m is None for m in values):
            raise ValueError('Missing fees in product summary: ' + code)
        observations.append({**evidence(row, req), 'managementAnnualPct': values[0][1],
                             'custodyAnnualPct': values[1][1]})
    if not observations:
        raise ValueError('No matching product summary document')
    return observations


def adjustments(capture, code, rows):
    changes = []
    for row in rows:
        title = row['TITLE']
        if not re.search('调低旗下部分指数基金管理费率|指数使用费调整|调整释义|指数编制方案修订|计算精度', title):
            continue
        req = from_catalog(capture, row)
        text = capture.pdf_text(req)
        if code not in text and not (code in LEGAL_NAMES and LEGAL_NAMES[code] in text):
            raise ValueError('Adjustment does not specify ETF code')
        if '调低旗下部分指数基金管理费率' in title:
            day = date_match(text, '决定自')
            if '管理费率0.50%0.15%托管费率0.10%0.05%' not in text:
                raise ValueError('Unqualified management and custody fee amendment')
            detail = {'type': 'fund_fee_rates', 'managementAnnualPct': '0.15', 'custodyAnnualPct': '0.05',
                      'priorManagementAnnualPct': '0.50', 'priorCustodyAnnualPct': '0.10'}
        elif '指数使用费调整' in title:
            day = date_match(text, '自')
            if '指数使用费调整为基金管理人承担' not in text:
                raise ValueError('Unqualified index license fee amendment')
            detail = {'type': 'index_license_fee_paid_by_manager'}
        elif '指数编制方案修订' in title:
            day = date_match(text, '并将于')
            detail = {'type': 'index_methodology'}
        elif '调整释义' in title:
            day = date_match(text, '本次修订自')
            detail = {'type': 'fund_contract_definitions'}
        else:
            day = date_match(text, '决定自')
            detail = {'type': 'nav_calculation_precision'}
        changes.append({**evidence(row, req), **detail, 'effectiveDate': str(day)})
    return changes


def halts(capture, launch, code, rows, register_rows):
    by_interval = {(r['startStopDate'], r['startStopType'], r['stopTime']): r for r in register_rows}
    if len(by_interval) != len(register_rows):
        raise ValueError('Repeated halt opening or afternoon interval')
    intervals = []
    for row in rows:
        if '临时停牌' not in row['TITLE'] and '停复牌' not in row['TITLE']:
            continue
        req = from_catalog(capture, row)
        text = capture.pdf_text(req)
        if '交易代码:' + code not in text:
            raise ValueError('Missing securities code in halt notice')
        opening = re.search(r'将于' + CHINESE_DAY + r'开市起至当日10:30停牌', text)
        afternoon = re.search(r'将于' + CHINESE_DAY + '下午开市起停牌至当日收市', text)
        if bool(opening) == bool(afternoon):
            raise ValueError('Unknown halt wording: ' + req['url'])
        day = date(*(int(n) for n in (opening or afternoon).groups()))
        expected = ('LSTP', '915') if opening else ('', '13')
        dates = day.strftime('%Y%m%d')
        register_row = by_interval.pop((dates, *expected), None)
        if register_row is None or register_row['endStopDate'] != dates:
            raise ValueError('Exchange register and manager disclosure differ')
        interval = {**evidence(row, req), 'date': str(day), 'haltsOpening': bool(opening),
                    'start': 'opening' if opening else 'afternoon_opening',
                    'end': '10:30' if opening else 'close'}
        if afternoon:
            exchange = launch.by_name['intraday_' + dates]
            em = launch.body(exchange).decode('utf-8')
            if '盘中即时起至收市暂停' not in em or code not in em:
                raise ValueError('Afternoon halt is not supported by an exchange notice')
            interval.update(exchangeSource=exchange['url'], exchangeSourceSha256=exchange['sha256'])
        intervals.append(interval)
    if by_interval:
        raise ValueError('Unreviewed suspension register entries')
    return intervals


def audit(snapshots_dir, pilot, *, codes=None, supplemental_documents=None):
    selected = tuple(STARTS) if codes is None else tuple(codes)
    if not selected or len(selected) != len(set(selected)) or not set(selected) <= STARTS.keys():
        raise ValueError('Unknown or repeated ETF evidence code')
    catalog = Capture(snapshots_dir / CATALOG)
    documents = Capture(snapshots_dir / DOCUMENTS, supplemental_documents)
    launch = Capture(snapshots_dir / LAUNCH)
    market_events = register_control(catalog)
    securities = {}
    for code in selected:
        start = STARTS[code]
        rows = annual_catalog(catalog, code)
        direct = register(catalog, 'register_' + code, code, start, THROUGH)
        string_rows = lambda entries: {json.dumps(e, ensure_ascii=False, sort_keys=True) for e in entries}
        matched = string_rows(direct) == string_rows(e for e in market_events if e['secCode'] == code)
        if not matched:
            raise ValueError('SSE security register differs from quarter-by-quarter market control')
        doc_review = not pilot or code in PILOT
        primary = [row for row in rows if re.search('暂停|恢复', row['TITLE']) and '停牌' not in row['TITLE']]
        securities[code] = {
            'from': str(start), 'through': str(THROUGH), 'catalogRows': len(rows),
            'targetRegisterRows': len(direct), 'matchesQuarterMarketRegister': matched,
            'dividends': dividends(documents, code, rows) if doc_review else None,
            'productFeeObservations': fee_summaries(documents, code, rows) if doc_review else None,
            'contractAndFeeChanges': adjustments(documents, code, rows) if doc_review else None,
            'prelistingConversion': first_listing(documents, launch, code) if code in LAUNCH_CATALOG_DATES else None,
            'distributionPeriodControls': zero_distribution_controls(documents, rows) if code == '511160' else [],
            'secondaryHalts': halts(documents, launch, code, rows, direct) if doc_review else None,
            'primaryNoticeCandidates': [
                evidence(row, from_catalog(documents, row)) for row in primary
            ],
        }
    return {
        'through': str(THROUGH), 'marketControlRows': len(market_events),
        'catalogRequests': len(catalog.requests), 'capturedDocumentRequests': len(documents.requests),
        'capturedLaunchAndExchangeRequests': len(launch.requests), 'securityEvidence': securities,
        'limitations': {
            'independentHistoricalSuspensionsComplete': False,
            'commitDoesNotAuthorizeFills': True,
            'primarySuspensionIsSecondarySuspension': False,
            'catalogAbsenceAloneProvesNoEvent': False,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshots-dir', type=Path, default=ROOT / 'data/snapshots')
    parser.add_argument('--pilot-only', action='store_true', help='Verify candidate directories and four prioritized document sets')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.snapshots_dir, args.pilot_only)
    with args.output.open('x', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(result, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    main()
