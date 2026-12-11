"""Verify the fixed public PDFs independently of the rolling index PDFs."""
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

from pypdf import PdfReader


ROOT = Path(__file__).resolve().parent
TARGET = '2026-09-30'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def page_text(document, page):
    return ' '.join(document.pages[page - 1].extract_text().split())


def verify():
    evidence = json.loads((ROOT / 'evidence.json').read_bytes())
    require(evidence['targetWeightDate'] == TARGET, 'Target weight date changed')
    require(evidence['indexTopTen'] == {'HSI': None, 'HSTECH': None}, 'Unsupported top-ten weights')
    timeline = []
    docs = {}
    for record in evidence['receipts']:
        path = ROOT / 'sources' / (record['key'] + '.pdf')
        body = path.read_bytes()
        require(record['status'] == 200 and record['source'] == record['url']
                and record['contentType'] == 'application/pdf' and body.startswith(b'%PDF'),
                f'Unexpected origin or response type: {path.name}')
        require(record['byteCount'] == len(body) and record['sha256'] == sha256(body).hexdigest(),
                f'Original PDF checksum differs: {path.name}')
        requested, ready = map(datetime.fromisoformat, (record['requestedAt'], record['readyAt']))
        require(requested <= ready, f'Receipt chronology differs: {path.name}')
        timeline.append(ready)
        docs[record['key']] = PdfReader(BytesIO(body))

    method = docs['hstech-method-2026-10-07']
    lowest = re.search(r'As at 30 September 2026, the lowest constituent weighting in HSTECH was (0\.06)%', page_text(method, 3))
    require(lowest is not None and evidence['partialEvidence']['lowestPercent'] == lowest.group(1)
            and evidence['partialEvidence']['security'] is None, 'Same-day lowest weight differs')
    require('Simulation based on 2Q26 review results and review data' in page_text(method, 4),
            'HSTECH simulation date differs')

    semiconductor = page_text(docs['semiconductor-2026-10-15'], 3)
    require('HSSII - top 10 constituents' in semiconductor and
            'Hang Seng SCHK Semiconductors Industry Index (HSIT) - top 10 constituents' in semiconductor
            and semiconductor.count('data as of 30 September 2026') == 2,
            'The alternate indexes or their date differ')

    november = docs['hstech-review-2026-11-23']
    require('quarter ended 30 September 2026' in page_text(november, 1),
            'November review period changed')
    report_table = page_text(november, 2)
    require('Exhibit 6: HSTECH’s Top 10 Constituents' in report_table
            and '72.1%' in report_table
            and 'Data as of 20 November 2026' in report_table,
            'November HSTECH top-ten weights or date differ')

    issuer = page_text(docs['hsi-issuer-2026-11-20'], 9)
    require('95 (as of 30 October 2026)' in issuer and 'their respective weightings' in issuer,
            'The HKEX notice reference or date differs')
    require(max(timeline) <= datetime.fromisoformat(evidence['verifiedAt']), 'Review predates receipt')
    print(f'{len(docs)} original PDFs verified. HSTECH lowest weight is {lowest.group(1)}%. Two target top-ten lists remain unknown.')


if __name__ == '__main__':
    verify()
