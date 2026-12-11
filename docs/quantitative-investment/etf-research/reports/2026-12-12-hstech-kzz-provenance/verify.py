"""Recheck the HSTECH source boundary and published holding comparisons."""
from argparse import ArgumentParser
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re


REPORT = Path(__file__).resolve().parent


def raw_check(folder, evidence):
    from pypdf import PdfReader

    requests = evidence['requests']
    for name in ('kzz', 'hsi', 'mirae', 'lion', 'aminvest', 'arquivo'):
        raw = (folder / f'{name}.body').read_bytes()
        assert len(raw) == requests[name]['bytes']
        assert sha256(raw).hexdigest() == requests[name]['sha256']
    html = (folder / 'kzz.body').read_text(encoding='utf-8')
    assert f'href="{evidence["sources"]["kzz"]["officialLink"]}"' in html
    kzz_rows = re.findall(
        r'<small>([0-9]{5})\.HK</small></th><td>[^<]*</td><td class="iv-weight-cell">'
        r'<b>([0-9.]+)%</b>.*?</td><td>2026-09-30</td>', html, re.S,
    )
    assert kzz_rows == [(row['code'], row['kzz']) for row in evidence['positions']]
    hsi = PdfReader(folder / 'hsi.body')
    front, table = (p.extract_text() for p in hsi.pages)
    assert 'All data as at 30 Nov 2026' in front and 'ESG characteristics data as at 30 Sep 2026' in front
    assert 'Weighting (%)' in table and '9.50' in table
    page = PdfReader(folder / 'mirae.body').pages[71].extract_text()
    assert 'Monthly Factsheet as on 30th September 2026' in page and '%age of netassets' in page
    assert re.findall(r'^\d{1,2}\. (.+?) ([0-9.]+)%$', page, re.M) == [
        (row['miraePrintedCompany'], row['miraeFund']) for row in evidence['positions']
    ]
    lion = PdfReader(folder / 'lion.body').pages[2].extract_text()
    assert 'information available as of 31 October 2026' in lion
    assert json.loads((folder / 'arquivo.body').read_bytes())['response_items'] == []


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--raw-root', type=Path)
    args = parser.parse_args()
    evidence = json.loads((REPORT / 'evidence.json').read_bytes())
    china_amc = json.loads((REPORT.parent / '2026-12-12-hk-03088-september-top10/results.json').read_bytes())
    china_amc_rows = {row['codeIn513180']: row['fundPercent'] for row in china_amc['companies']}
    rows = evidence['positions']
    assert len({row['code'] for row in rows}) == len(china_amc_rows) == 10
    assert [row['rank'] for row in rows] == list(range(1, 11))
    for row in rows:
        assert row['kzz'] == row['miraeFund'] == row['lionIndexedFund']
        assert row['chinaAmc03088Fund'] == china_amc_rows[row['code']]
        assert Decimal(row['kzz']) - Decimal(row['chinaAmc03088Fund']) == Decimal(row['kzzMinus03088Pp']) > 0
    assert sum(Decimal(row['kzz']) for row in rows) == Decimal(evidence['summary']['kzzTopTenPct'])
    assert sum(Decimal(row['chinaAmc03088Fund']) for row in rows) == Decimal(china_amc['reportedTopTenFundPercent'])
    assert evidence['officialWeightStatus'] == 'unknown' and evidence['officialFirstPublishedAt'] is None
    assert evidence['sources']['hsi']['actualWeightDate'] != evidence['weightDate']
    assert evidence['sources']['mirae']['weightKind'] == 'fund_net_assets'
    assert evidence['sources']['lion']['indexedViewBodyArchived'] is False
    if args.raw_root:
        raw_check(args.raw_root, evidence)
    print('PASS: HSTECH source scope and 10 compared holdings')


if __name__ == '__main__':
    main()
