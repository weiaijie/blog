"""Rebuild the first historical index-weight audit from sealed public captures."""

import argparse
from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache, partial
from hashlib import sha256
import json
from pathlib import Path
import re

from pypdf import PdfReader

from etf_research.data import verify_manifest


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOTS = ROOT / 'data/snapshots'
TARGET = date(2026, 9, 30)
MAIN = '20261211T071110Z-index-weights-q3'
FOLLOWUP = '20261211T071152Z-index-weights-followup'
SEALS = {
    MAIN: 'e2cc1546c0d41ada333e877149489df2a2652c3e2f6375bec36f4b061f2e8744',
    FOLLOWUP: '87a43f2d914649eba02684b58406e4de9cbdcd542c9c49dc986c2f1748e9a4b8',
}
CSI = {
    '000300': ('510300', '沪深300', 'csi_300_month', 'csi_300_factsheet', 300),
    '000905': ('510500', '中证500', 'csi_500_month', 'csi_500_factsheet', 500),
    '000852': ('512100', '中证1000', 'csi_1000_month', 'csi_1000_factsheet', 1000),
    '000015': ('510880', '上证红利', 'sse_dividend_month', 'sse_dividend_factsheet', 50),
}


@lru_cache
def records(snapshot, snapshots_dir=SNAPSHOTS):
    path = snapshots_dir / snapshot
    manifest = verify_manifest(path)
    if sha256((path / 'manifest.json').read_bytes()).hexdigest() != SEALS[snapshot]:
        raise ValueError('Index snapshot differs from the reviewed manifest')
    requests = json.loads((path / 'requests.json').read_bytes())
    entries = {}
    for request in requests:
        name = request['name']
        body = path / (name + '.body')
        if (name in entries or request['sha256'] != manifest[body.name]
                or request['bytes'] != body.stat().st_size):
            raise ValueError('Index request does not match its preserved response')
        t = datetime.fromisoformat(request['requested_at_utc'])
        if t.utcoffset() is None or t.date() <= TARGET:
            raise ValueError('Unqualified index capture timestamp')
        entries[name] = (body, dict(request, snapshot=snapshot))
    if {'requests.json', *(p.name for p, _ in entries.values())} != set(manifest):
        raise ValueError('Unexpected set of captured index responses')
    return entries


def usable(snapshot, key, *, snapshots_dir=SNAPSHOTS):
    path, meta = records(snapshot, snapshots_dir)[key]
    if meta['status'] != 200 or meta['exit_code'] or meta['error'] or not meta['bytes']:
        raise ValueError('Expected usable official index response: ' + key)
    return path


def first_page(path):
    return PdfReader(path).pages[0].extract_text()


def nasdaq_weights(path, expected_date=TARGET):
    page = first_page(path)
    dates = re.findall(r'All Information as of (\d{2}/\d{2}/\d{4})\.', page)
    if (dates != [expected_date.strftime('%m/%d/%Y')]
            or not re.search(r'(?mi)^NASDAQ-100$', page)):
        raise ValueError('The Nasdaq factsheet is for a different index or weight date')
    table = page.split('TICKER NAME WEIGHT INDUSTRY WEIGHT SECURITIES\n')[1]
    table = table.split('All Information as of ', 1)[0]
    matches = re.findall(r'^([A-Z][A-Z0-9.]+) (.+?) (\d+\.\d+)% ', table, re.M)
    weights = [Decimal(pct) for _, _, pct in matches]
    if (len(matches) != 10 or len({ticker for ticker, _, _ in matches}) != 10
            or weights != sorted(weights, reverse=True)
            or any(weight <= 0 for weight in weights) or sum(weights) >= 100):
        raise ValueError('Invalid Nasdaq top-ten weight table')
    return [dict(rank=i, ticker=ticker, name=name, weightPercent=pct)
            for i, (ticker, name, pct) in enumerate(matches, 1)]


def csi_date(path, identifier, count):
    from xlrd import open_workbook

    sheet = open_workbook(file_contents=path.read_bytes()).sheet_by_index(0)
    if (sheet.nrows != count + 1 or not sheet.cell_value(0, 0).endswith('Date')
            or not sheet.cell_value(0, 9).endswith('weight')):
        raise ValueError('Unexpected CSI weight-table schema')
    dates = set(sheet.col_values(0, start_rowx=1))
    codes = set(sheet.col_values(4, start_rowx=1))
    if len(dates) != 1 or len(codes) != count or set(sheet.col_values(1, start_rowx=1)) != {identifier}:
        raise ValueError('Mixed period or index in the CSI workbook')
    return datetime.strptime(dates.pop(), '%Y%m%d').date()


def hang_seng_date(path, expected_name):
    page = first_page(path)
    if expected_name not in [line.strip() for line in page.splitlines()[:10]]:
        raise ValueError('Unexpected Hang Seng index title')
    label = re.search(r'All data as at (\d+ [A-Za-z]{3} \d{4})', page)
    if not label:
        raise ValueError('Missing Hang Seng factsheet date')
    return datetime.strptime(label[1], '%d %b %Y').date()


def cite(snapshot, key, *, snapshots_dir=SNAPSHOTS):
    _, meta = records(snapshot, snapshots_dir)[key]
    return {name: meta[name] for name in (
        'snapshot', 'name', 'url', 'effective_url', 'requested_at_utc', 'status',
        'exit_code', 'error', 'bytes', 'sha256',
    )}


def audit(snapshots_dir=SNAPSHOTS):
    response = partial(usable, snapshots_dir=snapshots_dir)
    receipt = partial(cite, snapshots_dir=snapshots_dir)
    prices = nasdaq_weights(response(FOLLOWUP, 'nasdaq_ndx_official'))
    returns = nasdaq_weights(response(FOLLOWUP, 'nasdaq_xndx_upper'))
    if prices != returns:
        raise ValueError('Nasdaq price-return and total-return factsheets disagree')
    out = {
        'NDX': {
            'etf': '513100',
            'index': '纳斯达克100',
            'status': 'verified',
            'weightDate': str(TARGET),
            'top10': prices,
            'totalTop10WeightPercent': str(sum(Decimal(r['weightPercent']) for r in prices)),
            'sources': [receipt(FOLLOWUP, k) for k in ('nasdaq_ndx_official', 'nasdaq_xndx_upper')],
        },
    }
    for identifier, (fund, title, table, factsheet, count) in CSI.items():
        period = csi_date(response(MAIN, table), identifier, count)
        if period == TARGET:
            raise ValueError('A same-date CSI file needs its own holdings extraction review')
        out[identifier] = {
            'etf': fund, 'index': title, 'status': 'wrong_weight_date', 'weightDate': str(period),
            'top10': None, 'officialRowsAtOtherDate': count,
            'sources': [receipt(MAIN, table), receipt(FOLLOWUP, factsheet)],
        }
    for key, fund, title, name, source in (
        ('HSI', '159920', '恒生指数', 'Hang Seng Index', 'hsi_factsheet'),
        ('HSTECH', '513180', '恒生科技', 'Hang Seng TECH Index', 'hstech_factsheet'),
    ):
        period = hang_seng_date(response(MAIN, source), name)
        if period == TARGET:
            raise ValueError('A same-date Hang Seng file needs its own holdings extraction review')
        out[key] = {
            'etf': fund, 'index': title, 'status': 'wrong_weight_date', 'weightDate': str(period),
            'top10': None, 'sources': [receipt(MAIN, source), receipt(MAIN, 'hsi_quarter_review')],
        }
    out['SPX'] = {
        'etf': '513500', 'index': '标普500', 'status': 'official_capture_blocked',
        'weightDate': None, 'top10': None,
        'sources': [receipt(MAIN, k) for k in ('spx_page', 'spx_factsheet')] + [receipt(FOLLOWUP, 'spx_static')],
    }
    return {
        'targetWeightDate': str(TARGET),
        'scope': 'index_constituents',
        'verifiedIndexes': sum(row['status'] == 'verified' for row in out.values()),
        'requestedIndexes': len(out),
        'indexes': out,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshots-dir', type=Path, default=SNAPSHOTS, help='Directory containing the preserved original snapshots')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.snapshots_dir.resolve())
    with args.output.open('x', encoding='utf-8', newline='\n') as out:
        out.write(json.dumps(report, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    main()
