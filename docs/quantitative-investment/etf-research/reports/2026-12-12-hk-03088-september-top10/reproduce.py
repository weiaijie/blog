"""Reproduce 03088 September disclosed positions within the existing sample portfolio."""

from argparse import ArgumentParser
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / '2026-12-11-hk-03088-september-holdings' / 'holdings-change.json'


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--english-filing', type=Path)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    source = json.loads((HERE / 'source.json').read_bytes())
    positions = source['companies']
    if args.english_filing:
        from pypdf import PdfReader

        filing = source['filings']['english']
        pdf_bytes = args.english_filing.read_bytes()
        if len(pdf_bytes) != filing['bytes'] or sha256(pdf_bytes).hexdigest() != filing['sha256']:
            raise ValueError('The PDF differs from the received issuer attachment')
        report = PdfReader(args.english_filing)
        pages = [page.extract_text() for page in report.pages]
        if len(pages) != 2 or any('As of 30 Sep 2026' not in ' '.join(page.split()) for page in pages):
            raise ValueError('Incorrect issuer report period')
        tab = pages[source['holdingsPage'] - 1].split('Top 10 Holdings', 1)[1].split('Important Note', 1)[0]
        actual_positions = re.findall(r'^(.+?)\s+(\d+\.\d{2})%\s*$', tab, flags=re.MULTILINE)
        if actual_positions != [(row['englishText'], row['weightPercent']) for row in positions]:
            raise ValueError('Printed holdings differ from the issuer attachment')

    parent = json.loads(PARENT.read_bytes())
    period = parent['statusByPeriod'][source['periodEnd']]
    wrapper_value = Decimal(period['nestedFairValueCny'])
    wrapper_fraction = wrapper_value / Decimal(period['navCny']) * Decimal('.25')
    direct = {row['code']: Decimal(row['septemberNavFraction']) * Decimal('.25')
              for row in parent['directlyHeldEquities']['securitiesListedInBoth']}
    codes = {row['parentCode'] for row in positions}
    if len(positions) != 10 or codes != direct.keys():
        raise ValueError('Expected the same ten company names as the parent top ten')
    top_ten_weight = sum(Decimal(row['weightPercent']) for row in positions)
    rows = []
    for row in positions:
        code = row['parentCode']
        weight = Decimal(row['weightPercent'])
        indirect = wrapper_fraction * weight / 100
        rows.append({'codeIn513180': code, 'company': row['name'], 'fundPercent': str(weight),
                     'directPortfolioPercent': str(direct[code] * 100),
                     'nestedPortfolioPercent': str(indirect * 100),
                     'sumPortfolioPercent': str((direct[code] + indirect) * 100)})
    results = {
        'periodEnd': source['periodEnd'],
        'sampleWeights': {'159920': '0.25', '513180': '0.25', '511010': '0.50'},
        'parentEvidenceSha256': sha256(PARENT.read_bytes()).hexdigest(),
        'wrapperPortfolioPercent': str(wrapper_fraction * 100),
        'reportedTopTenFundPercent': str(top_ten_weight),
        'reportedTopTenPortfolioPercent': str(wrapper_fraction * top_ten_weight),
        'unallocatedWrapperPortfolioPercent': str(wrapper_fraction * (100 - top_ten_weight)),
        'parentDirectTopTenPortfolioPercent': str(sum(direct.values()) * 100),
        'parentCombinedTopTenPortfolioPercent': str(sum(direct.values()) * 100 + wrapper_fraction * top_ten_weight),
        'commonCompanyCountWith513180DirectTopTen': len(rows),
        'printedSectorSumPercent': str(sum(Decimal(weight) for weight in source['sectorPercentAsPrinted'].values())),
        'fullHoldings': source['fullHoldings'],
        'independentIndexWeights': source['independentIndexWeights'],
        'companies': rows,
    }
    path = HERE / 'results.json'
    expected = (json.dumps(results, ensure_ascii=False, indent=2) + '\n').encode()
    if args.write:
        path.write_bytes(expected)
    elif path.read_bytes() != expected:
        raise ValueError('Combined exposure differs from the archived result')
    print('PASS: September filing scope, ten names, and parent exposure')


if __name__ == '__main__':
    main()
