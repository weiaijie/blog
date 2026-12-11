"""Verify official sample trades and the exchange's dated turnover responses."""
import argparse
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree
from zipfile import ZipFile

REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
TARGET = '2025-04-07'
FUND = '513100'
TURNOVER_HASH = '71637dc756d31769117944420c969d45aae1620a6b3bcaf291440e5b385a6e00'
PREVIOUS_SHA = '39a7d0987574ebf996f96427d30b2d565467d2a5a64d732a2ff6459d82f16375'


def digest(body):
    return sha256(body).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def workbook_rows(path):
    with ZipFile(path) as workbook:
        strings = []
        if 'xl/sharedStrings.xml' in workbook.namelist():
            shared = ElementTree.fromstring(workbook.read('xl/sharedStrings.xml'))
            strings = [''.join(part.text or '' for part in item.findall('.//{*}t')) for item in shared]
        sheet = ElementTree.fromstring(workbook.read('xl/worksheets/sheet1.xml'))
    rows = []
    for row in sheet.findall('.//{*}row'):
        values = {}
        for cell in row.findall('{*}c'):
            key = re.match('[A-Z]+', cell.attrib['r'])[0]
            value = cell.findtext('{*}v')
            values[key] = strings[int(value)] if cell.get('t') == 's' else value
        rows.append(values)
    return rows


def sample_results(root):
    receipts = json.loads((REPORT / 'ciis-receipts.json').read_bytes())
    files = {}
    for receipt in receipts:
        name = receipt['name']
        if not name.endswith('_workbook'):
            continue
        path = root / (name + '.body')
        body = path.read_bytes()
        require(receipt['url'] == receipt['finalUrl'] and receipt['status'] == 200
                and len(body) == receipt['bytes'] and digest(body) == receipt['sha256'],
                'Unverified workbook: ' + name)
        files[name] = workbook_rows(path)
    inventory = {}
    for name in ('day_workbook', 'minute_workbook', 'snapshot_workbook', 'tick_workbook'):
        rows = files[name]
        date, = {row['B'][:8] for row in rows}
        inventory[name] = dict(day=datetime.strptime(date, '%Y%m%d').date().isoformat(),
                               rows=len(rows), targetCodeRows=sum(row['A'] == FUND for row in rows))
    require(all(item['day'] != TARGET for item in inventory.values()), 'Unreviewed target date appeared')

    snapshot, = (row for row in files['snapshot_workbook'] if row['A'] == FUND)
    snap_time = datetime.strptime(snapshot['B'], '%Y%m%d%H%M%S').isoformat(sep='T') + '+08:00'
    reduced = dict(timestamp=snap_time, totalTradedShares=int(snapshot['H']), totalAmountCny=snapshot['I'])
    selected = [row for row in files['tick_workbook'] if row['A'] == FUND and row['C'] == 'T']
    trades = []
    for row in selected:
        price = Decimal(row['F']).quantize(Decimal('0.001'))
        quantity = int(row['G'])
        amount = price * quantity
        # XLSX stores binary doubles. Test the exact decoded doubles of the stated price grid and amount.
        require(float(row['F']) == float(price) and float(row['H']) == float(amount),
                'Official sample price and amount do not reconcile')
        time = row['B']
        stamp = datetime.strptime(time[:14], '%Y%m%d%H%M%S').isoformat() + '.' + time[14:] + '+08:00'
        trades.append(dict(timestamp=stamp, priceCny=format(price, 'f'), shares=quantity,
                           amountCny=format(amount, 'f'), rawXlsxPrice=row['F'], rawXlsxAmount=row['H'],
                           channel=int(row['K']), tradeSequence=int(row['J'])))
    return dict(workbooks=inventory, sameEtfIntradaySnapshot=reduced, sameEtfSampleTrades=trades,
                tradeRows=len(trades), sampleTradeShares=sum(row['shares'] for row in trades),
                sampleTradeAmountCny=format(sum(Decimal(row['amountCny']) for row in trades), 'f'))


def exchange_results():
    bundle = REPORT / 'sse-turnover-responses.zip'
    require(digest(bundle.read_bytes()) == TURNOVER_HASH, 'Exchange ZIP differs')
    checked = {}
    with ZipFile(bundle) as archive:
        for group in ('sse-get', 'sse-modes'):
            manifest = json.loads(archive.read(group + '/manifest.json'))
            for name, signature in manifest.items():
                require(digest(archive.read(f'{group}/{name}')) == signature, 'Exchange response hash differs')
            for entry in json.loads(archive.read(group + '/requests.json')):
                name = entry['name']
                body = archive.read(f'{group}/{name}.body')
                require(entry['status'] == 200 and entry['url'] == entry['final_url']
                        and digest(body) == entry['sha256'], 'Exchange request differs')
                query = parse_qs(entry.get('request_body') or urlsplit(entry['url']).query)
                search_date, = query['searchDate']
                expected_fund, = query['FUNDID']
                envelope = body.decode('utf-8')
                payload = json.loads(envelope[envelope.index('{'):envelope.rindex('}')+1], parse_float=Decimal)
                require(payload['FUNDID'] == expected_fund and payload['searchDate'] == search_date,
                        'Exchange response identity differs')
                rows = payload['result']
                dated = [row['closeTxDate'] for row in rows if row['closeTxDate'] is not None]
                blanks = sum(not row['id'] and row['closeTxDate'] is None and row['totalAmt'] == 0
                             and row['totalVol'] == 0 for row in rows)
                require(len(rows) == blanks + len(dated) and search_date not in dated,
                        'Unexpected eligible turnover rows')
                checked[name] = dict(code=expected_fund, requestedDate=search_date, replyDates=dated, blankRows=blanks,
                                     receivedAt=entry['receivedAt'], verifiedTargetDayAmount=None)
    return checked


def build(ciis_root):
    old = PROJECT / 'reports/2026-12-11-expansion-cross-border-followup/followup.json'
    require(digest(old.read_bytes()) == PREVIOUS_SHA, 'Previous discrepancy report differs')
    baseline = json.loads(old.read_bytes())['amount']
    return dict(code=FUND, targetDay=TARGET, inheritedDiscrepancy=baseline,
                officialSample=sample_results(ciis_root), exchangeTurnover=exchange_results(),
                exactTargetAmountCny=None, publicDailyRoundingRule=None, researchAdmission=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ciis-root', type=Path, required=True)
    args = parser.parse_args()
    report = json.dumps(build(args.ciis_root), indent=2, ensure_ascii=True) + '\n'
    sys.stdout.buffer.write(report.encode('utf-8'))
