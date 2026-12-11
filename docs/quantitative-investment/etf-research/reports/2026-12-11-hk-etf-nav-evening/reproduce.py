"""Verify the new manager NAV observation against original public responses."""
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from html import unescape
from io import BytesIO
import json
from pathlib import Path
import re
from runpy import run_path
from xml.etree import ElementTree
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
PRIOR = ROOT.parent / '2026-12-11-hk-etf-nav-public-chronology'


def checked(zip_path, receipts, suffix, size_key):
    rows = {row['name']: row for row in receipts}
    with ZipFile(zip_path) as archive:
        expected = {name + suffix for name in rows}
        if len(rows) != len(receipts) or set(archive.namelist()) != expected or len(archive.namelist()) != len(expected):
            raise ValueError('Archived response names differ from receipts.')
        bodies = {}
        for name, row in rows.items():
            body = archive.read(name + suffix)
            if row['status'] != 200 or sha256(body).hexdigest() != row['sha256'] or len(body) != row[size_key]:
                raise ValueError('Archived quote response differs from receipt: ' + name)
            bodies[name] = body
    return bodies


def plain_html(body):
    return ' '.join(unescape(re.sub(r'<[^>]+>', ' ', body.decode('utf-8-sig'))).split())


def verify_hours(bodies):
    hkex = plain_html(bodies['hkex_hours'])
    szse = plain_html(bodies['szse_hours'])
    with ZipFile(BytesIO(bodies['sse_rules_attachment'])) as attachment:
        root = ElementTree.fromstring(attachment.read('word/document.xml'))
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    sse = [''.join(node.text or '' for node in p.findall('.//w:t', ns)) for p in root.findall('.//w:p', ns)]
    if ('4:00 p.m. to a random closing between 4:08 p.m. and 4:10 p.m.' not in hkex
            or 'Closing call auction: 14:57-15:00' not in szse
            or not any('14:57至15:00为收盘集合竞价时间' in p for p in sse)):
        raise ValueError('Exchange closing-time evidence differs.')


def verify():
    camc_nav = run_path(str(PRIOR / 'reproduce.py'))['camc_nav']
    report = json.loads((ROOT / 'nav.json').read_bytes())
    day = report['tradingDay']
    verified_at = datetime.fromisoformat(report['availableBy'])
    receipts = json.loads((ROOT / 'receipts.json').read_bytes())
    lookup = {row['name']: row for row in receipts}
    bodies = checked(ROOT / 'raw.zip', receipts, '.body', 'bytes')
    prior_rows = [row for row in json.loads((PRIOR / 'receipts.json').read_bytes())
                  if row['name'].startswith('camc-') and row['name'].endswith('-11-11')]
    prior = {row['name']: row for row in prior_rows}
    old_quotes = json.loads((PRIOR / 'observations.json').read_bytes())['quotes']
    verify_hours(bodies)
    premiums = {}
    with ZipFile(PRIOR / 'raw.zip') as old:
        for code, record in report['funds'].items():
            exact = f'camc-{code}-11-11'
            wide = f'camc-{code}-08-11'
            vendor = f'check-vendor-{code}'
            old_body = old.read(exact + '.raw')
            if sha256(old_body).hexdigest() != prior[exact]['sha256'] or camc_nav(old_body, code):
                raise ValueError('The prior exact-date observation is not an empty response.')
            value = record['valueCny']
            vendor_row, = [row for row in json.loads(bodies[vendor])['Data']['LSJZList'] if row['FSRQ'] == day]
            if (camc_nav(bodies[exact], code) != {day: value} or camc_nav(bodies[wide], code).get(day) != value
                    or Decimal(vendor_row['DWJZ']) != Decimal(value) or record['independentMatch'] is not True):
                raise ValueError('Same-day unit NAVs differ.')
            if any(json.loads(bodies[key])['aaData'] for key in (f'eid-{code}-11-11', f'check-eid-{code}-11-11')):
                raise ValueError('The regulator exact-date response differs from the recorded missed observation.')
            if (datetime.fromisoformat(record['previousEmptyAt']) != datetime.fromisoformat(prior[exact]['receivedAt'])
                    or datetime.fromisoformat(record['observedAt'])
                    != min(datetime.fromisoformat(lookup[key]['receivedAt']) for key in (exact, wide))
                    or max(datetime.fromisoformat(lookup[key]['receivedAt']) for key in (exact, wide, vendor)) > verified_at):
                raise ValueError('The NAV observation chronology differs.')
            close = Decimal(old_quotes[code][day]['closeCny'])
            premiums[code] = format(100 * (close / Decimal(value) - 1), '.6f')
    return dict(tradingDay=day, retrospectivePremiumPct=premiums,
                firstPublicNavAt=None, knownNavAtDomesticClose=None)


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
