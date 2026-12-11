"""Test whether the 511130 statutory volatility columns identify 950175 daily tracking error."""

from argparse import ArgumentParser
from decimal import Decimal as D, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
from statistics import pstdev, stdev
import sys

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ROUNDING = HERE.parent / '2026-12-12-950175-rounding-consistency'
PDF_TABLE = {
    'q1': ('2026-12-11-950175-public-precision/public-candidates/q1_fund_report.body',
           'q1_fund_report', 3, '过去三个月', '4bcc4d4332da02c1a0c2376874b7b26c9cbd2ac8e1fdf209b648b3b302914bbd'),
    'q2': ('2026-12-11-950175-public-precision/public-candidates/q2_fund_report.body',
           'q2_fund_report', 4, '过去三个月', '98280de62f5e3b6ecfc1c07e1156ed70034277a74191e5fd6e64e37cf2c1dfb6'),
    'h1': ('2026-12-11-etf-tracking-supplement/bonds/verified-documents/interim_511130.body',
           'interim_511130', 7, '过去六个月', '2f66a352d540385fd9fb39544e62803d8c0c285b597583a6264f7f731ddf9a78'),
}


def disclosure(item):
    relative, name, page, row_label, digest = item
    path = ROOT / 'reports' / relative
    request, = (row for row in json.loads((path.parent / 'requests.json').read_bytes()) if row['name'] == name)
    if request['status'] != 200 or sha256(path.read_bytes()).hexdigest() != digest or request['sha256'] != digest:
        raise ValueError(f'Report receipt or SHA256 mismatch for {name}')
    text = PdfReader(path).pages[page - 1].extract_text(extraction_mode='layout')
    line, = (line for line in text.splitlines() if line.strip().startswith(row_label))
    fund_gain, fund_std, index_gain, index_std, gap, std_gap = re.findall(r'-?\d+\.\d+%', line)
    return dict(report=path.relative_to(ROOT).as_posix(), sourceUrl=request['url'], sourceSha256=digest,
                requestedAt=request['requested_at_utc'], pdfPage=page, rowLabel=row_label,
                fundReturnPct=fund_gain[:-1], fundVolatilityPct=fund_std[:-1],
                benchmarkReturnPct=index_gain[:-1], benchmarkVolatilityPct=index_std[:-1],
                differencePp=gap[:-1], volatilityDifferencePp=std_gap[:-1])


def volatilities(returns, expected, nearest):
    values = {'samplePct': stdev(returns), 'populationPct': pstdev(returns)}
    if any(nearest(value) != D(expected) for value in values.values()):
        raise ValueError(f'Hypothetical volatility does not round to the reported value {expected}')
    return {name: f'{value:.9f}' for name, value in values.items()}


def run():
    old = json.loads((ROUNDING / 'results.json').read_bytes())
    code = run_path(str(ROUNDING / 'reproduce.py'))
    bonds = code['BONDS']
    bond_code = run_path(str(bonds / 'reproduce.py'))
    index_path, nav_path = bonds / 'data/index_950175.body', bonds / 'data/nav_511130.body'
    for path, field in ((index_path, 'officialIndexSha256'), (nav_path, 'officialNavSha256')):
        if sha256(path.read_bytes()).hexdigest() != old['inputs'][field]:
            raise ValueError(f'Feed SHA256 mismatch for {path.name}')
    rows = bond_code['read'](index_path)['data']
    nav_by_day = {row['valuationDate'].replace('-', ''): D(row['shareNetValue'])
                  for row in bond_code['read'](nav_path)['aaData']}
    days = [row['tradeDate'] for row in rows]
    calendar = sorted(day.strftime('%Y%m%d') for day in bond_code['expected_days'](ROOT))
    if days != sorted(nav_by_day) or days != calendar:
        raise ValueError('Index, fund NAV and verified calendar must cover the same dates')
    nav = [nav_by_day[day] for day in days]
    reports = {name: disclosure(item) for name, item in PDF_TABLE.items()}
    published_gains = {name: int(D(row['benchmarkReturnPct']) * 100) for name, row in reports.items()}
    choices, transitions = code['daily_transitions'](rows)
    middle = days.index('20260331')
    spans = {'q1': slice(None, middle), 'q2': slice(middle, None), 'h1': slice(None)}
    nearest = code['nearest']
    fund_returns = [(end / start - 1) * 100 for start, end in zip(nav[:-1], nav[1:], strict=True)]
    checks = {name: dict(dailyReturns=len(fund_returns[span]), fundVolatility=volatilities(
        fund_returns[span], reports[name]['fundVolatilityPct'], nearest)) for name, span in spans.items()}
    examples = []
    for reverse in (False, True):
        levels = code['example'](choices, transitions, middle, published_gains, reverse)
        example = code['check_example'](rows, nav, levels, middle, published_gains)
        if example != old['compatibleExamplesSummaries'][int(reverse)]:
            raise ValueError('Hypothetical path no longer matches the previous reproducible witness')
        returns = [(D(end) / start - 1) * 100 for start, end in zip(levels[:-1], levels[1:], strict=True)]
        example['benchmarkVolatility'] = {name: volatilities(
            returns[span], reports[name]['benchmarkVolatilityPct'], nearest) for name, span in spans.items()}
        examples.append(example)
    if examples[0]['annualizedTrackingErrorPct'] == examples[1]['annualizedTrackingErrorPct']:
        raise ValueError('Tracking-error non-uniqueness did not reproduce')
    return dict(fundCode='511130', benchmarkCode='950175', through='2026-06-30',
                gate='blocked', annualizedTrackingErrorPct=None, actualHigherPrecisionSeries=None,
                marks=len(rows), dailyReturns=len(fund_returns), reports=reports,
                periodChecks=checks, hypotheticalWitnesses=examples, feedEvidence=old['inputs'])


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    arguments = parser.parse_args()
    with localcontext() as context:
        context.prec = 48
        output = (json.dumps(run(), ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    if arguments.check:
        if output != (HERE / 'results.json').read_bytes():
            raise ValueError('Volatility control evidence differs from the archived result')
        print('PASS 117 marks, 116 daily returns, three report tables, and two compatible distinct tracking errors')
    else:
        sys.stdout.buffer.write(output)
