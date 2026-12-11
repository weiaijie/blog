"""Check the point-in-time SPX weight supplement and its source receipts."""
import argparse
from base64 import b32encode
from datetime import datetime
from decimal import Decimal
from gzip import decompress
from hashlib import sha1, sha256
from html import unescape
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
CHECKSUM = '8143c7fc67184fa1481fc82154befffb0d471bd8349d5e7642747f6a6e9f4202'
RECEIPTS_CHECKSUM = 'e8850e03eb45f1bd11b3698c90844b51891c178f005529db42963e1aa18badd8'


def checked(condition, reason):
    if not condition:
        raise ValueError(reason)


def clean_html(text):
    return ' '.join(unescape(re.sub(r'<[^>]*>', ' ', text)).split())


def archive_table(html, label):
    heading = rf'<h3>\s*{re.escape(label)}\s*<span[^>]*>as of Sep 30 2026</span>\s*</h3>'
    table, = re.findall(heading + r'.*?<table\b[^>]*>(.*?)</table>', html, re.S)
    rows = re.findall(r'<tr[^>]*>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>\s*</tr>', table, re.S)
    return [(clean_html(name), clean_html(weight).removesuffix('%')) for name, weight in rows]


def verify_originals(root, metadata, weights, evidence):
    originals = {}
    for row in metadata['sources']:
        filename = row.get('filename', row['name'] + '.body')
        body = (root / filename).read_bytes()
        checked(len(body) == row['bytes'] and sha256(body).hexdigest() == row['sha256'], filename)
        originals[row['name']] = body
    checked(all(originals[key].startswith(b'%PDF') for key in ('proshares_sds', 'proshares_spxu')),
            'ProShares PDFs are absent')
    raw = originals['state_street_archive_20261001']
    lookup = metadata['archiveCdx']
    cdx_raw = (root / (lookup['receipt']['name'] + '.body')).read_bytes()
    checked(sha256(cdx_raw).hexdigest() == lookup['receipt']['sha256'], 'State Street archive lookup differs')
    columns, values = json.loads(cdx_raw)
    cdx = dict(zip(columns, values, strict=True))
    checked(cdx == lookup['row'], 'State Street archive lookup selected a different capture')
    checked(b32encode(sha1(raw).digest()).decode() == cdx['digest'], 'State Street archival response differs')
    html = decompress(raw).decode('utf-8')
    checked('Benchmark S&P 500 Index' in clean_html(html), 'Underlying benchmark differs')
    rows = archive_table(html, 'Index Top Holdings')
    checked([Decimal(weight) for _, weight in rows] == weights, 'State Street security weights differ')
    names = ('NVIDIA', 'Apple', 'Microsoft', 'Amazon.com', 'Alphabet', 'Broadcom',
             'Alphabet', 'Meta Platforms', 'Micron Technology', 'Tesla')
    checked(all(row[0].startswith(name) for row, name in zip(rows, names, strict=True)),
            'State Street security ranking differs')
    checked('Class A' in rows[4][0] and 'Class C' in rows[6][0] and
            all(name.startswith('Alphabet') for name, _ in (rows[4], rows[6])),
            'Alphabet share classes differ')
    sectors = archive_table(html, 'Index Sector Breakdown')
    checked({name.lower().replace(' ', '_'): weight for name, weight in sectors} == evidence['sectorWeightPercent'],
            'State Street sector weights differ')


def verify(archive_root):
    raw = (ROOT / 'index-update.json').read_bytes()
    checked(sha256(raw).hexdigest() == CHECKSUM, 'Published data checksum differs')
    update = json.loads(raw)
    receipts = (ROOT / 'source-receipts.json').read_bytes()
    checked(sha256(receipts).hexdigest() == RECEIPTS_CHECKSUM, 'Published source receipt checksum differs')
    metadata = json.loads(receipts)
    evidence = update['evidence']
    rows = evidence['top10']
    weights = [Decimal(row['weightPercent']) for row in rows]
    checked((update['indexCode'], evidence['etf'], update['targetWeightDate'], evidence['weightDate'])
            == ('SPX', '513500', '2026-09-30', '2026-09-30'), 'Index, date or ETF differs')
    checked([row['rank'] for row in rows] == list(range(1, 11))
            and len({row['ticker'] for row in rows}) == 10
            and len({row['issuer'] for row in rows}) == evidence['topDistinctIssuerCount'] == 9
            and sum(weights) == Decimal(evidence['totalTop10WeightPercent']), 'Top-ten composition differs')
    alphabet = [row for row in rows if row['issuer'] == 'Alphabet']
    checked({row['ticker'] for row in alphabet} == {'GOOGL', 'GOOG'}
            and sum(Decimal(row['weightPercent']) for row in alphabet)
            == Decimal(evidence['alphabetCombinedWeightPercent']), 'Alphabet weights differ')
    ready = datetime.fromisoformat(update['evidenceReadyAt'])
    checked(ready == datetime.fromisoformat(metadata['checkedAt'])
            and {row['publisher'] for row in metadata['sources']} == {'ProShares', 'State Street'},
            'Review time or publishers differ')
    for original, source in zip(metadata['sources'], evidence['sources'], strict=True):
        checked(datetime.fromisoformat(original['requestedAt'])
                <= datetime.fromisoformat(original['readyAt']) <= ready
                and original['url'] == original['finalUrl'] == source['url']
                and original['sha256'] == source['sha256']
                and original['status'] == source['status'] == 200, 'Invalid source receipt')
    if archive_root is not None:
        verify_originals(archive_root, metadata, weights, evidence)
    return {'sha256': CHECKSUM, 'top10WeightPercent': str(sum(weights)), 'issuers': len({row['issuer'] for row in rows}),
            'verifiedOriginalResponses': archive_root is not None}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive-root', type=Path)
    options = parser.parse_args()
    print(json.dumps(verify(options.archive_root), ensure_ascii=False))
