"""Rebuild the H1 2026 518880 NAV tracking audit from official archived records."""

import argparse
import calendar
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
from statistics import mean, stdev
import sys
from urllib.parse import parse_qs, urlsplit

from pypdf import PdfReader

from etf_research.admission import sessions_between
from etf_research.exchange_calendar import BASE_SHA, calendar_at


CODE = '518880'
BENCHMARK = 'Au99.99'
PERIOD = (date(2025, 12, 31), date(2026, 6, 30))
DISCLOSURES = 'reports/2026-12-11-etf-tracking-disclosures'
NOTICE = 'reports/2026-12-11-expansion-518880/admission.json'
SGE_PATH = '/sjzx/quotation_daily_new'
NAV_PATH = '/fund/disclose/getPublicFundJZInfoMore.do'


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def pct(factor, places='0.000001'):
    return str((100 * factor).quantize(Decimal(places), rounding=ROUND_HALF_UP))


def parse_receipts(folder):
    out = {}
    for name in ('requests.json', 'monthly-requests.json', 'pagination-requests.json'):
        for row in read(folder / name):
            key = row['name']
            if key in out:
                raise ValueError('Duplicate request receipt: ' + key)
            out[key] = row
    return out


def checked(folder, row, domain, expected_path):
    path = folder / (row['name'] + '.body')
    url = urlsplit(row['url'])
    started, completed = (datetime.fromisoformat(row[key]) for key in ('requestedAtUtc', 'receivedAtUtc'))
    if (url.scheme != 'https' or url.netloc != domain or url.path != expected_path
            or row['effectiveURL'] != row['url'] or row['status'] != 200
            or path.stat().st_size != row['bytes'] or sha(path) != row['sha256']
            or started.utcoffset() is None or completed.utcoffset() is None or completed < started):
        raise ValueError('Invalid sealed official response: ' + row['name'])
    return path, parse_qs(url.query)


def sge_page(folder, row, start, end, page=1):
    source, query = checked(folder, row, 'www.sge.com.cn', SGE_PATH)
    expected = dict(start_date=[str(start)], end_date=[str(end)], inst_ids=[BENCHMARK])
    if page == 2:
        expected['p'] = ['2']
    if query != expected:
        raise ValueError('Unexpected SGE date or pagination scope: ' + row['name'])
    html = re.sub(r'<!--.*?-->', '', source.read_text(encoding='utf-8'), flags=re.DOTALL)
    market, = re.findall(r'<table class="daily_new_table">(.*?)</table>', html, re.DOTALL)
    text = lambda value: unescape(re.sub(r'<[^>]+>', '', value)).strip()
    columns = [text(cell) for cell in re.findall(r'<th[^>]*>(.*?)</th>', market, re.DOTALL)]
    if columns[:6] != ['日期', '合约', '开盘价', '最高价', '最低价', '收盘价']:
        raise ValueError('SGE closing-price table definition differs')
    values = {}
    for line in re.findall(r'<tr[^>]*>(.*?)</tr>', market, re.DOTALL):
        cells = [text(cell) for cell in re.findall(r'<td[^>]*>(.*?)</td>', line, re.DOTALL)]
        if not cells:
            continue
        if len(cells) != len(columns) or cells[1] != BENCHMARK:
            raise ValueError('Unexpected instrument or table row width')
        day = date.fromisoformat(cells[0])
        open_, high, low, close = [Decimal(cell.replace(',', '')) for cell in cells[2:6]]
        if (day in values or not start <= day <= end or not 0 < low <= min(open_, close)
                or not max(open_, close) <= high):
            raise ValueError('Invalid SGE date or price bounds: ' + str(day))
        values[day] = close
    if not values:
        raise ValueError('Empty benchmark response: ' + row['name'])
    return values


def nav_series(folder, receipt, days):
    source, query = checked(folder, receipt, 'eid.csrc.gov.cn', NAV_PATH)
    params = {item['name']: item['value'] for item in json.loads(query['aoData'][0])}
    data = read(source)
    if ((params['fundCode'], params['startDate'], params['endDate'], params['iDisplayStart'])
            != (CODE, *map(str, PERIOD), 0)
            or (data['iTotalRecords'], data['iTotalDisplayRecords'], len(data['aaData'])) != (len(days),)*3):
        raise ValueError('Wrong fund, date scope or truncated NAV page')
    units = {}
    for row in data['aaData']:
        day = date.fromisoformat(row['valuationDate'])
        value = Decimal(row['shareNetValue'])
        if row['code'] != CODE or day in units or not value.is_finite() or value <= 0:
            raise ValueError('Invalid official fund NAV row')
        units[day] = value
    return units


def pdf_page(path, page):
    return re.sub(r'\s+', '', PdfReader(path).pages[page - 1].extract_text())


def audit(root, folder):
    receipts = parse_receipts(folder)
    nav = receipts['csrc-nav']
    observed = datetime.fromisoformat(nav['receivedAtUtc'])
    calendar_record = calendar_at(root, observed, pinned=BASE_SHA)
    days = sessions_between(calendar_record.ranges, *PERIOD)
    units = nav_series(folder, nav, days)
    source_scopes = {'sge-start': (*([PERIOD[0]]*2), 1)}
    for month in range(1, 7):
        start = date(2026, month, 1)
        end = date(2026, month, calendar.monthrange(2026, month)[1])
        source_scopes[f'month-{month:02}'] = (start, end, 1)
        if month in (3, 4, 6):
            source_scopes[f'month-{month:02}-p2'] = (start, end, 2)
    gold = {}
    for key, (start, end, page) in source_scopes.items():
        new = sge_page(folder, receipts[key], start, end, page)
        if set(new) & set(gold):
            raise ValueError('Duplicate price date in the monthly collection')
        gold.update(new)
    if len(days) != 117 or set(gold) != set(units) or set(units) != set(days):
        raise ValueError('Different dates in SGE quotes, CSRC NAV and trusted calendar')
    for key in ('sge-end', 'check-2026-03-02', 'check-2026-03-03', 'check-2026-04-01', 'check-2026-06-01'):
        day = date.fromisoformat(key.removeprefix('check-')) if key.startswith('check-') else PERIOD[1]
        if sge_page(folder, receipts[key], day, day) != {day: gold[day]}:
            raise ValueError('Single-day and monthly SGE records differ')

    index_list, _ = checked(folder, receipts['sge-gold-etf-list'], 'www.sge.com.cn', '/cpfw/hjetf')
    for row in re.findall(r'<tr[^>]*>(.*?)</tr>', index_list.read_text(encoding='utf-8'), re.DOTALL):
        if CODE in row and BENCHMARK in row and '合约收盘价' in unescape(re.sub(r'<[^>]+>', '', row)):
            break
    else:
        raise ValueError('SGE does not identify the fund closing-price benchmark')
    prospectus, _ = checked(folder, receipts['huaan-prospectus-2026'], 'www.huaan.com.cn',
                           '/upload2010/2026/03/17/001306349_f08a4586-e0a9-3a0b-b434-4de5b5fdeb84.pdf')
    if '目前国内黄金现货价格收益率以Au99.99合约价格为基础进行计算' not in pdf_page(prospectus, 58):
        raise ValueError('Manager prospectus does not verify the gold contract benchmark')

    filing = read(root / DISCLOSURES / 'disclosures.json')['funds'][CODE]['interim2026']
    interim_path = root / DISCLOSURES / 'sources/518880_interim2026.body'
    if (sha(interim_path) != filing['sourceSha256'] or filing['periodEnd'] != str(PERIOD[1])
            or '过去六个月-10.12%2.46%-9.83%2.46%-0.29%' not in pdf_page(interim_path, 7)
            or '本报告期不进行收益分配' not in pdf_page(interim_path, 12)):
        raise ValueError('The filed interim return or distribution evidence differs')
    notices = read(root / NOTICE)
    if (notices['cashDistributions']['bookable']
            or notices['cashDistributions']['periodicControlThrough'] != str(PERIOD[1])
            or notices['launchConversion']['overlapsSample']):
        raise ValueError('Unmodeled cash distribution or unit conversion')

    active_returns = [units[day]/units[before] - gold[day]/gold[before]
                      for before, day in zip(days, days[1:])]
    fund_return = units[days[-1]] / units[days[0]] - 1
    benchmark_return = gold[days[-1]] / gold[days[0]] - 1
    if (pct(fund_return, '0.01'), pct(benchmark_return, '0.01')) != (
            filing['netValueReturnPct'], filing['benchmarkReturnPct']):
        raise ValueError('Recomputed values do not match the official interim disclosure')
    error = stdev(active_returns)
    index_sources = {key + '.body': receipts[key]['sha256'] for key in source_scopes}
    index_digest = sha256(encoded(index_sources)).hexdigest()
    row = dict(
        benchmarkCode=BENCHMARK, benchmark=filing['benchmark'], begin=str(days[1]), through=str(days[-1]),
        anchor=str(days[0]), marks=len(days), returns=len(active_returns), netValueReturnPct=pct(fund_return),
        benchmarkReturnPct=pct(benchmark_return), differencePp=pct(fund_return-benchmark_return),
        dailyTrackingErrorPct=pct(error), annualizedTrackingErrorPct=pct(error * Decimal(252).sqrt()),
        matchedInterimDisclosure=True, interimFundReturnPct=filing['netValueReturnPct'],
        interimBenchmarkReturnPct=filing['benchmarkReturnPct'], interimSha256=filing['sourceSha256'],
        returnsSource=dict(officialIndexSha256=index_digest, officialIndexSha256Scope='SGE quote file inventory',
                           officialIndexFiles=index_sources, officialNavSha256=nav['sha256'],
                           indexRequestedAt=max((receipts[key]['requestedAtUtc'] for key in source_scopes),
                                                key=datetime.fromisoformat),
                           navRequestedAt=nav['requestedAtUtc']), dividends=[],
        benchmarkQuoteField='SGE cash contract closing price, CNY per gram',
        benchmarkCloseAtLocal='15:30:00+08:00', firstOfficialPublicationAt=None,
        observedByUtc=max((item['receivedAtUtc'] for item in receipts.values() if item.get('status') == 200),
                          key=datetime.fromisoformat),
        navAnchor=str(units[days[0]]), navEnd=str(units[days[-1]]),
        benchmarkAnchor=str(gold[days[0]]), benchmarkEnd=str(gold[days[-1]]),
        dailyMeanAbsoluteDeviationPct=pct(mean(abs(value) for value in active_returns)),
    )
    return dict(schemaVersion=1, scope='retrospective_domestic_interim_nav_tracking',
                calendarSha256=BASE_SHA, annualizationSessions=252, activeReturnStdev='sample',
                funds={CODE: row})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path.cwd())
    parser.add_argument('--sources', type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    sys.stdout.buffer.write(encoded(audit(args.project, args.sources)))
