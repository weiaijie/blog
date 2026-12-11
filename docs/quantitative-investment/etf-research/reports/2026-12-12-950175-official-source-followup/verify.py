"""Read back public source availability and reproduce the 950175 precision diagnostic."""
import argparse
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from statistics import stdev
from urllib.parse import urlsplit
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / '2026-12-11-950175-public-precision/assessment.json'
DAILY = HERE.parent / '2026-12-11-etf-tracking-supplement/bonds/data'
REPORTS = {
    'h1': ('中期报告', '2026-08-31', 23597597, '1.82', '2.66', 'FB020010'),
    'q1': ('第一季度报告', '2026-04-22', 22304551, '-0.08', '0.29', 'FB030010'),
    'q2': ('第二季度报告', '2026-07-21', 23169177, '1.90', '2.37', 'FB030020'),
}
PUBLIC = {'ccdc_official_index_tree', 'bosera_fund_detail_js', 'csrc_511130_h1_with_columns',
          'csrc_511130_q1_with_columns', 'csrc_511130_q2_with_columns'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_bytes(blob, receipt):
    require(len(blob) == receipt['byteCount'] and sha256(blob).hexdigest() == receipt['sha256'],
            'Response bytes differ for ' + receipt['name'])
    return blob


class Disclosure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []
        self.words = []

    def handle_starttag(self, tag, attributes):
        if tag == 'img':
            self.images.append(dict(attributes).get('src', ''))

    def handle_data(self, text):
        self.words.append(text.strip())


def check_instance(body, fund_return, benchmark_return, report_type):
    page = Disclosure()
    page.feed(body.decode('utf-8'))
    text = ' '.join(word for word in page.words if word)
    detail = f'本基金基金份额净值增长率为{fund_return}%，同期业绩基准增长率{benchmark_return}%'
    graphs = [name for name in page.images if f'_511130_{report_type}_' in name]
    require(detail in text and len(graphs) == 1 and graphs[0].endswith('.jpg') and '950175' not in text,
            'The official instance table or graph source differs')


def check_lookups(receipts):
    with ZipFile(HERE / 'public-lookups.zip') as archive:
        expected = {name + '.body' for name in PUBLIC}
        require(set(archive.namelist()) == expected and len(archive.namelist()) == len(expected),
                'Unexpected original artifacts')
        original = {name: verify_bytes(archive.read(name + '.body'), receipts[name]) for name in PUBLIC}
    tree = json.loads(original['ccdc_official_index_tree'])
    names = {row['name'] for row in tree}
    require(len(tree) == 519 and {'中债-30年期国债指数', '中债-30年期国债活跃券指数'} <= names
            and all('950175' not in str(row) and '上证30年期国债' not in row['name'] for row in tree),
            'ChinaBond catalog scope differs')
    script = original['bosera_fund_detail_js'].decode('utf-8')
    require('fundNetValueChart' in script and 'series[0].data' in script and 'series[1].data' not in script,
            'The fund-detail chart source differs')
    prior_reports = json.loads(PRIOR.read_bytes())
    for term, (title, date, identity, fund, benchmark, _) in REPORTS.items():
        missing, corrected = (receipts[f'csrc_511130_{term}_{suffix}'] for suffix in ('index', 'with_columns'))
        document = receipts[f'csrc_511130_xbrl_{term}']
        require(missing['status'] == 500 and corrected['status'] == document['status'] == 200,
                'Expected the initial and recovered CSRC response codes')
        require(datetime.fromisoformat(missing['requestedAtUtc']) < datetime.fromisoformat(corrected['requestedAtUtc']),
                'CSRC retry chronology differs')
        require(urlsplit(document['url']).query == f'instanceid={identity}', 'Wrong official instance URL')
        result = json.loads(original[corrected['name']])
        require(result['iTotalRecords'] == 1, 'The target fund filing is ambiguous')
        (row,) = result['aaData']
        require((row['fundCode'], row['reportYear'], row['reportDesp'], row['reportSendDate'], row['uploadInfoId'])
                == ('511130', '2026', title, date, identity), 'Wrong regulator filing metadata')
        period = prior_reports[term]['disclosure']
        require((period['fundReturnPct'], period['benchmarkReturnPct']) == (fund, benchmark),
                'The regulatory and exchange-disclosed report figures differ')


def precision_diagnostic():
    prior = json.loads(PRIOR.read_bytes())
    blockers = json.loads((DAILY.parent / 'blockers.json').read_bytes())['511130']
    sources = blockers['returnsSource']
    index, nav = ((DAILY / name).read_bytes() for name in ('index_950175.body', 'nav_511130.body'))
    require(sha256(index).hexdigest() == sources['officialIndexSha256']
            and sha256(nav).hexdigest() == sources['officialNavSha256'], 'The admitted original inputs differ')
    marks = sorted(json.loads(index, parse_float=D)['data'], key=lambda row: row['tradeDate'])
    units = sorted(json.loads(nav, parse_float=D)['aaData'], key=lambda row: row['valuationDate'])
    require(len(marks) == len(units) == 117 and
            [row['tradeDate'] for row in marks] == [row['valuationDate'].replace('-', '') for row in units],
            'The common dates differ')
    levels, funds = [r['close'] for r in marks], [D(r['shareNetValue']) for r in units]
    half_unit = D('0.005')
    close_deviations, change_deviations, radii = [], [], []
    for previous, current, fund_before, fund_after, row in zip(levels, levels[1:], funds, funds[1:], marks[1:]):
        benchmark_ratio = current / previous
        fund_ratio = fund_after / fund_before
        close_deviations.append((fund_ratio - benchmark_ratio) * 100)
        change_deviations.append((fund_ratio - 1) * 100 - row['changePct'])
        minimum = (current - half_unit) / (previous + half_unit)
        maximum = (current + half_unit) / (previous - half_unit)
        radii.append(max(benchmark_ratio - minimum, maximum - benchmark_ratio) * 100)
    annualization = D(252).sqrt()
    close_estimate = stdev(close_deviations) * annualization
    change_estimate = stdev(change_deviations) * annualization
    radius = (sum(value * value for value in radii) / (len(radii) - 1)).sqrt() * annualization
    require(prior['actualHigherPrecisionSeries'] is None and blockers['annualizedTrackingErrorPct'] is None,
            'Preserved approval boundary differs')
    fmt = lambda value: str(value.quantize(D('0.000001')))
    return dict(closeDiagnosticPct=fmt(close_estimate), changeDiagnosticPct=fmt(change_estimate),
                roundingBoundPp=fmt(radius),
                conditionalBoundsPct=[fmt(close_estimate - radius), fmt(close_estimate + radius)],
                officialHigherPrecisionSeries=None, annualizedTrackingErrorPct=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--raw-root', type=Path, help='Original retrieval directory for full-byte verification')
    args = parser.parse_args()
    entries = json.loads((HERE / 'requests.json').read_bytes())
    receipts = {row['name']: row for row in entries}
    require(len(receipts) == len(entries), 'Duplicate request')
    for row in entries:
        start = datetime.fromisoformat(row['requestedAtUtc'])
        done = datetime.fromisoformat(row['receivedOrFailedAtUtc'])
        require(start.utcoffset() == done.utcoffset() == timedelta(0) and start <= done
                and urlsplit(row['url']).scheme == 'https' and '/' not in row['name'],
                'Invalid request evidence')
    check_lookups(receipts)
    if args.raw_root:
        for name, row in receipts.items():
            verify_bytes((args.raw_root / (name + '.body')).read_bytes(), row)
        for term, (_, _, _, fund, benchmark, kind) in REPORTS.items():
            check_instance((args.raw_root / f'csrc_511130_xbrl_{term}.body').read_bytes(), fund, benchmark, kind)
    result = precision_diagnostic()
    if args.check:
        expected = json.loads((HERE / 'diagnostics.json').read_bytes())
        require(result == expected, 'The rounding diagnostic changed')
        print('PASS: regulator listings and the 950175 display-precision diagnostic')
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
