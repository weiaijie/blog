"""Recheck the isolated Shanghai/Shenzhen close-source matrix from its raw archive."""
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from collect_etf_expansion import ROOT, successful
from etf_expansion_prices import quotes_for
from etf_research.publication import encoded, read, verify_bundle
from technical_factors import admit_volume

DAY = date(2026, 12, 11)
SYMBOLS = ('510300', '511010', '513500', '159920', '513180', '511130', '518880', '513100')
BATCHES = ('20261211T085043Z-expansion-close-source-controls', '20261211T085123Z-expansion-close-source-controls-retries')
REPORT = ROOT / 'reports/2026-12-11-expansion-close-source-controls'
CAPTURE_SHA256 = '823a887ec3c82114853eb2b6b791ecacf1fc18cfa9ae18ab512dddbd7b61e3cd'
AFTERNOON = ROOT / 'reports/2026-12-11-forward-afternoon-retries/source-timing.json'


def fingerprint(body):
    return sha256(body).hexdigest()


def archived_records(report):
    raw = report / 'captures.zip'
    if fingerprint(raw.read_bytes()) != CAPTURE_SHA256:
        raise ValueError('Price-control archive bytes changed')
    with ZipFile(raw) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or {name.split('/')[0] for name in names} != set(BATCHES):
            raise ValueError('Unexpected archive files')
        for batch in BATCHES:
            manifest = json.loads(archive.read(batch + '/manifest.json'))
            if {name for name in names if name.startswith(batch + '/')} != {
                batch + '/' + key for key in {*manifest, 'manifest.json'}
            }:
                raise ValueError('Unexpected capture manifest files')
            for name, expected in manifest.items():
                if fingerprint(archive.read(batch + '/' + name)) != expected:
                    raise ValueError('Capture manifest differs: ' + name)
            for row in json.loads(archive.read(batch + '/requests.json')):
                body = archive.read(batch + '/' + row['name'] + '.body')
                if (row['sha256'] != fingerprint(body) or row['bytes'] != len(body)
                        or datetime.fromisoformat(row['requested_at_utc']).date() != DAY):
                    raise ValueError('Invalid capture request metadata')
                yield batch, row, body


def existing_daily_rows(root):
    source = read(root / AFTERNOON.relative_to(ROOT))
    entries = source['operations']
    checked = []
    for entry in entries:
        for code in SYMBOLS[:2]:
            row = entry['sources'][code]['sohu']
            path = root / row['body']['path']
            verify_bundle(path.parent)
            body = path.read_bytes()
            effective = dict(url=row['url'])
            seen = quotes_for(effective, body, 'sohu', code, 'sh', DAY)
            if (fingerprint(body) != row['body']['sha256'] or row['httpStatus'] != 200 or DAY in seen
                    or str(max(seen)) != row['lastDay']):
                raise ValueError('Accepted prior failure evidence differs')
            checked.append(dict(code=code, requestTime=row['requestedAtUtc'], url=row['url'],
                                httpStatus=row['httpStatus'], lastDay=str(max(seen)), source=row['body']))
    return checked


def quote_summary(results, roots):
    for code, instruments in results.items():
        official, sse_body = roots[(code, 'official')]
        sina, sina_body = roots[(code, 'sina')]
        if official[DAY] != sina[DAY]:
            raise ValueError('Independent execution prices disagree')
        sse = json.loads(sse_body, parse_float=Decimal)
        quote = sina_body.decode('utf8')
        sin = json.loads(quote[quote.index('([')+1:quote.rindex(')')])
        admitted, _ = admit_volume([DAY], {code: official}, {code: sse}, {code: sin}, symbols=(code,))
        volume = admitted[code][DAY]
        amount, = [Decimal(row[6]) for row in sse['kline'] if row[0] == 20261211]
        official_bar = official[DAY]
        instruments.update(tradedShares=volume, officialAmountCny=str(amount),
                           officialAmountPerShare=str(amount/volume),
                           officialOhlc=[str(val) for val in (official_bar.open,official_bar.high,
                                                              official_bar.low,official_bar.close)])
        for source in [*instruments['sohuWindows'], *instruments['tencentControls']]:
            if 'targetBar' in source:
                exact = source.pop('targetBar') == official_bar
                source['matchOfficialAndSina'] = exact
                if not exact:
                    source['state'] = 'ohlc_conflict'
    return results


def audit(root=ROOT):
    report = root / REPORT.relative_to(ROOT)
    captured = list(archived_records(report))
    providers = {}
    fund_results = {code: dict(sohuWindows=[], tencentControls=[]) for code in SYMBOLS}
    for batch, row, body in captured:
        kind, code = row['name'].split('_')[:2]
        market = 'sz' if code == '159920' else 'sh'
        if kind in ('official', 'sina'):
            if not successful(row) or (code, kind) in providers:
                raise ValueError('Unexpected official or Sina price response')
            providers[(code,kind)] = quotes_for(row,body,kind,code,market,DAY), body
            continue
        item = dict(name=row['name'], archivePath=batch+'/'+row['name']+'.body', url=row['url'],
                    httpStatus=row['status'], responseSha256=row['sha256'], requestTime=row['requested_at_utc'])
        if kind == 'sohu':
            query = parse_qs(urlsplit(row['url']).query)
            item['requestedStart'] = datetime.strptime(query['start'][0], '%Y%m%d').date().isoformat()
            item['requestedEnd'] = datetime.strptime(query['end'][0], '%Y%m%d').date().isoformat()
            if item['requestedEnd'] != str(DAY) or query['code'] != ['cn_'+code]:
                raise ValueError('Unexpected Sohu control query')
        if successful(row):
            bars = quotes_for(row,body,kind,code,market,DAY)
            item.update(firstDataDay=str(min(bars)), lastDataDay=str(max(bars)),
                        state='target_date_present' if DAY in bars else 'target_date_absent')
            if DAY in bars:
                item['targetBar'] = bars[DAY]
                if kind == 'sohu':
                    data = json.loads(body.decode('gb18030'))
                    target, = [record for record in data[0]['hq'] if record[0] == str(DAY)]
                    item.update(sohuRawVolume=target[7], sohuRawAmount=target[8])
        else:
            item.update(firstDataDay=None, lastDataDay=None, state='transport_failed')
        fund_results[code]['sohuWindows' if kind == 'sohu' else 'tencentControls'].append(item)
    funds = quote_summary(fund_results, providers)
    sources = Counter(item['state'] for fund in funds.values() for item in fund['sohuWindows'])
    if sources != {'transport_failed':51,'target_date_present':7,'target_date_absent':1}:
        raise ValueError('Isolated control matrix no longer matches sealed evidence')
    earlier = existing_daily_rows(root)
    if len(earlier) != 12:
        raise ValueError('Original daily failure cohort changed')
    return dict(day=str(DAY), priorSohuStaleResponses=earlier, funds=funds, sohuStates=dict(sorted(sources.items())),
                officialAndSinaVolumePassed=len(funds), sohuThreeSourceFunds=sum(
                    any(item.get('matchOfficialAndSina') for item in fund['sohuWindows']) for fund in funds.values()
                ), tencentCandidateControls=sum(len(fund['tencentControls']) for fund in funds.values()),
                sourcePriorityChanged=False, researchAdmission=False, captureArchiveSha256=CAPTURE_SHA256)


if __name__ == '__main__':
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with args.output.open('xb') as output:
        output.write(encoded(audit(args.root)))

