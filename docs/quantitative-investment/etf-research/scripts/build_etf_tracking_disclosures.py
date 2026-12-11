"""Reproduce candidate ETF tracking disclosures from official annual and interim PDFs."""
import argparse
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import re

from pypdf import PdfReader

from audit_etf_candidate_notices import CATALOG, STARTS, Capture, annual_catalog
from build_etf_expansion_replay import DEFAULT_CAPTURES, ROOT
from capture_market_sources import capture
from etf_research.publication import create, read, sha, verify_bundle

REPORT = ROOT / 'reports/2026-12-11-etf-tracking-disclosures'
PERIODS = {
    'annual2025': (r'(?:2025|二[〇○零]二五)年(?:度|年度)?报告$', '2025-01-01', '2025-12-31', '过去一年'),
    'interim2026': (r'(?:2026|二[〇○零]二六)年(?:中期|半年度)报告$', '2026-01-01', '2026-06-30', '过去六个月'),
}
BENCHMARKS = {
    '510500': ('中证500指数', '本基金标的指数为中证500指数'),
    '512100': ('中证1000指数收益率', '业绩比较基准中证1000指数收益率'),
    '510880': ('上证红利指数', '业绩比较基准上证红利指数'),
    '513180': ('恒生科技指数收益率（使用估值汇率折算）', '业绩比较基准恒生科技指数收益率'),
    '513100': ('纳斯达克100总收益指数（经汇率调整）', '经汇率调整后的总收益指数收益率'),
    '511160': ('中证1-3年国债指数收益率', '业绩比较基准中证1-3年国债指数收益率'),
    '511130': ('上证30年期国债指数收益率', '业绩比较基准上证30年期国债指数收益率'),
    '518880': ('国内黄金现货价格收益率', '业绩比较基准国内黄金现货价格收益率'),
}
PCT = r'([−-]?[0-9]+\.[0-9]+)%'
REPORTED_DAILY = re.compile(r'日均绝对跟踪偏离度为' + PCT + '，期间日跟踪误差为' + PCT)
REPORTED_ANNUALIZED = re.compile(r'(?:年化|年)跟踪误差(?:为|是)' + PCT)


def jobs():
    catalog = Capture(DEFAULT_CAPTURES / CATALOG)
    selected = []
    for code in STARTS:
        rows = annual_catalog(catalog, code)
        for period, (pattern, *_dates) in PERIODS.items():
            documents = [row for row in rows if re.search(pattern, re.sub(r'\s+', '', row['TITLE']))]
            if len(documents) != 1:
                raise ValueError('The official period catalog is ambiguous: ' + code + '/' + period)
            row = documents[0]
            selected.append(dict(name=code + '_' + period, url='https://www.sse.com.cn' + row['URL'],
                                 code=code, period=period, publishedDate=row['SSEDATE'],
                                 catalogTitle=row['TITLE']))
    return selected


def normalized(value):
    return re.sub(r'\s+', '', value).replace('％', '%').replace('−', '-').replace('：', ':')


def report_row(folder, request):
    name, code, period = (request[key] for key in ('name', 'code', 'period'))
    _, period_start, period_end, label = PERIODS[period]
    path = folder / (name + '.body')
    requested = datetime.fromisoformat(request['requested_at_utc'])
    if (requested.utcoffset() is None or not period_end < request['publishedDate'] <= str(requested.date())
            or request['status'] != 200 or request['exit_code'] or request['error']
            or request['effective_url'] != request['url'] or path.stat().st_size != request['bytes']
            or sha(path) != request['sha256']):
        raise ValueError('The official report receipt is unqualified: ' + name)
    pages = [normalized(page.extract_text()) for page in PdfReader(path).pages[:24]]
    last_day = datetime.strptime(period_end, '%Y-%m-%d')
    date_strings = {f'{last_day.year}年{last_day.month}月{last_day.day}日',
                    f'{last_day.year}年{last_day.month:02d}月{last_day.day:02d}日'}
    if (not any(day in ''.join(pages[:2]) for day in date_strings)
            or re.search(r'基金(?:主)?代码' + code, ''.join(pages[2:7])) is None):
        raise ValueError('The report period or fund code could not be confirmed: ' + name)
    benchmark, marker = BENCHMARKS[code]
    if marker not in ''.join(pages[2:7]):
        raise ValueError('The formal benchmark differs: ' + name)
    pattern = re.compile(label + PCT * 6)
    matches = [(i, match) for i, page in enumerate(pages[:10], 1) for match in pattern.finditer(page)]
    if len(matches) != 1 or '3.2.1' not in ''.join(pages[4:matches[0][0]]):
        raise ValueError('The comparative return row is missing or ambiguous: ' + name)
    page, match = matches[0]
    fund, fund_sd, reference, reference_sd, difference, sd_difference = map(Decimal, match.groups())
    if fund - reference != difference or fund_sd - reference_sd != sd_difference:
        raise ValueError('Official comparative table does not reconcile: ' + name)
    manager_pages = pages[page:24]
    daily = [(i, match) for i, text in enumerate(manager_pages, page + 1) for match in REPORTED_DAILY.finditer(text)]
    annualized = [(i, match) for i, text in enumerate(manager_pages, page + 1)
                  for match in REPORTED_ANNUALIZED.finditer(text)]
    if len(daily) > 1 or len(annualized) > 1:
        raise ValueError('Ambiguous period tracking error disclosure: ' + name)
    daily_error = dict(page=daily[0][0], meanAbsoluteDeviationPct=daily[0][1][1],
                       trackingErrorPct=daily[0][1][2]) if daily else None
    annual_error = dict(page=annualized[0][0], trackingErrorPct=annualized[0][1][1]) if annualized else None
    return dict(periodStart=period_start, periodEnd=period_end, periodLabel=label, reportPage=page,
                benchmark=benchmark, netValueReturnPct=str(fund), benchmarkReturnPct=str(reference),
                differencePp=str(difference), reportedDailyError=daily_error, reportedAnnualizedError=annual_error,
                publishedDate=request['publishedDate'], requestStartedAtUtc=request['requested_at_utc'],
                sourceUrl=request['url'], sourceSha256=request['sha256'])


def build(folder):
    verify_bundle(folder)
    records = read(folder / 'requests.json')
    expected = jobs()
    if [{key: row[key] for key in job} for row, job in zip(records, expected, strict=True)] != expected:
        raise ValueError('Period request scope differs from the originally reviewed catalog')
    funds = {code: {} for code in STARTS}
    for request in records:
        funds[request['code']][request['period']] = report_row(folder, request)
    all_periods = [period for fund in funds.values() for period in fund.values()]
    return dict(schemaVersion=1, sourceManifestSha256=sha(folder / 'manifest.json'),
                catalogManifestSha256=sha(DEFAULT_CAPTURES / CATALOG / 'manifest.json'),
                verifiedComparativeRows=len(all_periods),
                rowsWithReportedDailyError=sum(row['reportedDailyError'] is not None for row in all_periods),
                rowsWithReportedAnnualizedError=sum(row['reportedAnnualizedError'] is not None for row in all_periods),
                independentlyRecomputedAnnualizedError=False, funds=funds)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture-dir', type=Path, default=REPORT / 'sources')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    if args.capture:
        capture(jobs(), args.capture_dir)
    create(args.output, build(args.capture_dir))
