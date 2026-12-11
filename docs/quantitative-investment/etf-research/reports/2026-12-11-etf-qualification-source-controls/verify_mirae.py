"""Recompute the holdings shown on page 72 of Mirae's October 2026 factsheet."""
import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re

from pypdf import PdfReader, PdfWriter


SOURCE = 'https://www.miraeassetmf.co.in/docs/default-source/fachsheet/passive-factsheet---october-2026.pdf'
DIGEST = 'e45ff4eb698c943517f0fd4997c113dfb59878419f0bf11a81b882c7d5a0ca9c'
RECEIVED_AT = '2026-12-11T14:37:18.204566+00:00'
PAGE = 72


def verify(pdf, excerpt=None):
    if sha256(pdf.read_bytes()).hexdigest() != DIGEST:
        raise ValueError('The supplied file differs from the observed issuer original')
    reader = PdfReader(pdf)
    page = reader.pages[PAGE - 1]
    text = page.extract_text()
    if ('MIRAE ASSET HANG SENG TECH ETF' not in text.upper()
            or 'Monthly Factsheet as on 30th September 2026' not in text
            or 'Hang Seng TECH Index (TRI) (INR)' not in text):
        raise ValueError('The fund, report date or separate benchmark name does not match')
    table = re.search(r'Top 10 Holdings\s+%age of net\s*assets\s*(.*?)Other Equities\s+([\d.]+)%\s*Total\s+([\d.]+)%',
                      text, re.DOTALL)
    if table is None:
        raise ValueError('Missing issuer portfolio net asset table')
    rows = re.findall(r'^\s*(\d+)\.\s+(.*?)\s+([\d.]+)%\s*$', table[1], re.MULTILINE)
    total = sum(Decimal(weight) for _, _, weight in rows)
    if ([int(rank) for rank, _, _ in rows] != list(range(1, 11))
            or total != Decimal('73.19') or total + Decimal(table[2]) != Decimal(table[3])
            or Decimal(table[3]) != Decimal('100.00')):
        raise ValueError('Top holdings fail to reconcile to disclosed net assets')
    result = {
        'originalUrl': SOURCE,
        'originalSha256': DIGEST,
        'originalBytes': pdf.stat().st_size,
        'availableByUtc': RECEIVED_AT,
        'firstPublicationAt': None,
        'page': PAGE,
        'documentAsOf': '2026-09-30',
        'title': 'Mirae Asset Hang Seng TECH ETF',
        'fundBenchmarkName': 'Hang Seng TECH Index (TRI) (INR)',
        'weightType': 'fund_holdings',
        'weightDenominator': 'fund_net_assets',
        'topTen': [{'rank': int(rank), 'security': company.strip(), 'fundNetAssetWeightPct': weight}
                   for rank, company, weight in rows],
        'sumTopTenPct': str(total),
        'otherEquitiesPct': table[2],
        'totalPct': table[3],
        'provesIndexConstituentWeights': False,
        'officialSameDateIndexTopTen': {'HSI': None, 'HSTECH': None},
    }
    if excerpt is not None:
        writer = PdfWriter()
        writer.add_page(page)
        with excerpt.open('xb') as target:
            writer.write(target)
        excerpt_pdf = PdfReader(excerpt)
        if len(excerpt_pdf.pages) != 1 or excerpt_pdf.pages[0].extract_text() != text:
            raise ValueError('Single-page extract does not match the original page')
        result['pageExcerpt'] = dict(name=excerpt.name, type='derived_one_page_pdf',
                                     sha256=sha256(excerpt.read_bytes()).hexdigest())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdf', required=True, type=Path)
    parser.add_argument('--extract-page', type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.pdf, args.extract_page), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
