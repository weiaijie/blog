"""Verify the four 12/11 notice bodies and compare a later official close catalog."""
import argparse
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

from pypdf import PdfReader

REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'src'))
from etf_expansion_close_notices import catalog_check, SHANGHAI
from etf_research.admission import sessions_between
from etf_research.exchange_calendar import calendar_at
from etf_research.forward_timer import confirmed_service_activation
from etf_research.publication import encoded, read, verify_bundle

DAY = date(2026, 12, 11)
PROJECTION = 'b802588a2409f7639880e4cf803560b461e531aab67cb2b6cbf7c3dbe8fd46b7'
CATALOGS = '513500', '513100'
SEALS = {
    REPORT / '20261211T085910Z-close-official-notice-bodies':
        '509417027d5362a4f153ad59d972a53fdd7a327d77dc089c93ad9417355187f3',
    REPORT / '20261211T085950Z-close-bosera-pcf-and-minute':
        'ca6bba34e129b21a0457a56f2c8c119aa6eb2bd261179bef22e662a689f07841',
    ROOT / 'data/snapshots/20261211T080718Z-expansion-cross-border-disclosure':
        '8198eda2502d00ae3224b0d2739eb5d6d6f7b86a075adb4b1608f48091a7de7b',
    ROOT / 'data/snapshots/20261211T080847Z-expansion-cross-border-pcf':
        '8675569b635752f460bf31aec5999eb828a6bce24e8ad6ec0e2a3af83f5b110b',
    ROOT / 'data/snapshots/20261211T080930Z-expansion-cross-border-minute':
        'daf31f1836d8ee1e00f1f6851799eb5d6c9138e69e0a42f81f7f24da22563eb6',
}
DOCUMENTS = {
    'bosera_premium': ('513500', '交易价格偏离基金份额参考净值的幅度较大', ()),
    'bosera_halt': ('513500', '交易价格明显偏离基金份额净值',
                    ('2026年12月11日开市起至当日10:30停牌', '2026年12月11日10:30复牌')),
    'gt_premium_20261211': ('513100', '交易价格明显高于基金份额参考净值', ()),
    'gt_halt_20261211': ('513100', '交易价格明显高于基金份额参考净值',
                        ('2026年12月11日开市起至当日10:30停牌',)),
}


def fingerprint(blob):
    return sha256(blob).hexdigest()


def checked_catalogs(rows, get, manifest):
    catalogs = {}
    for row in rows:
        name = row['name']
        if not re.fullmatch(r'catalog_\d{6}', name) or name[-6:] in catalogs:
            raise ValueError('Unexpected catalog request identity')
        blob = get(name + '.body')
        if row['status'] != 200 or row['exit_code'] or row['bytes'] != len(blob) or not (
            row['sha256'] == fingerprint(blob) == manifest['primary/'+name+'.body']
        ):
            raise ValueError('Unexpected catalog response integrity or transport')
        catalogs[name[-6:]] = catalog_check(row, blob, name[-6:], DAY, DAY)
    return catalogs


def just_before_close():
    bundle = REPORT / 'catalogs.zip'
    if fingerprint(bundle.read_bytes()) != PROJECTION:
        raise ValueError('Isolated catalog projection changed')
    with ZipFile(bundle) as evidence:
        manifest_bytes = evidence.read('source-run-manifest.json')
        receipt = json.loads(evidence.read('source-result-receipt.json'))
        if receipt['manual'] is not True or receipt['day'] != str(DAY) or receipt['researchAdmission']:
            raise ValueError('Expected isolated source collection provenance')
        if fingerprint(manifest_bytes) != receipt['sourceReceiptManifestSha256']:
            raise ValueError('Catalog root archive seal changed')
        actual = checked_catalogs(json.loads(evidence.read('requests.json')), evidence.read, json.loads(manifest_bytes))
    if actual != {code: value['catalog'] for code, value in receipt['checks'].items()}:
        raise ValueError('Recomputed catalog coverage differs from isolated capture')
    return receipt, actual


def docs():
    records = {}
    relevant = set(DOCUMENTS) | {'bosera_20261211_pcf_data','bosera_20261211_pcf_file',
                                'sse_pcf_data_513100','sse_pcf_download_513100',
                                'bosera_sse_minute','sse_minute_513100'}
    for folder, seal in SEALS.items():
        if fingerprint((folder / 'manifest.json').read_bytes()) != seal:
            raise ValueError('Document receipt seal differs')
        verify_bundle(folder)
        for row in read(folder / 'requests.json'):
            name = row['name']
            if name in relevant:
                path = folder / (name + '.body')
                body = path.read_bytes()
                if (name in records or row['status'] != 200 or row['exit_code'] or row['url'] != row['effective_url']
                        or len(body) != row['bytes'] or fingerprint(body) != row['sha256']):
                    raise ValueError('Duplicate or unqualified source body')
                records[name] = row, body, path.relative_to(ROOT).as_posix()
    return records


def notice(record, row, checks):
    meta, blob, path = record
    symbol, premium_text, periods = checks
    document = PdfReader(BytesIO(blob))
    raw = ''.join(''.join(page.extract_text().split()) for page in document.pages).replace('：', ':')
    if (meta['url'] != row['url'] or symbol not in raw or premium_text not in raw
            or not all(fragment in raw for fragment in periods)
            or bool(re.search(r'开市起至当日\d\d:\d\d停牌', raw)) != bool(periods)):
        raise ValueError('Full notice does not support the reviewed classification')
    if (re.search(r'权益登记日|红利发放日|基金份额折算|暂停申购起始日|暂停赎回起始日|2026年12月14日', raw)
            or not ('2026年12月11日' in raw or '二〇二六年十二月十一日' in raw)):
        raise ValueError('Additional lifecycle event or unknown effective day requires review')
    return dict(**row, code=symbol, pages=len(document.pages), requestTimeUtc=meta['requested_at_utc'],
                archivedBody=path, bodySha256=meta['sha256'], premiumRisk=True, newPrimaryRule=None,
                cashDividend=None, split=None,
                announcedSecondaryOpeningHalt=dict(day=str(DAY), start='opening', end='10:30',
                    explicitResumeAt='10:30' if '10:30复牌' in raw else None) if periods else None,
                futureEffectiveDate=None)


def market_controls(records, code):
    keys = ('bosera_20261211_pcf_data','bosera_20261211_pcf_file','bosera_sse_minute') if code=='513500' else (
        'sse_pcf_data_513100','sse_pcf_download_513100','sse_minute_513100'
    )
    web, xml, minute = [records[key] for key in keys]
    [row] = json.loads(web[1])['result']
    parsed = ElementTree.fromstring(xml[1])
    if ((row['TRADE_CODE'], row['TRADING_DAY'], row['CREATION_REDEMPTION']) != (code,'20261211','仅允许赎回')
            or (parsed.findtext('FundInstrumentID'), parsed.findtext('TradingDay'),
                parsed.findtext('CreationRedemptionSwitch')) != (code,'20261211','3')):
        raise ValueError('Exchange PCF is not the recorded same-day controls')
    stream = json.loads(minute[1],parse_float=Decimal)
    first = next(r for r in stream['line'] if 93000 <= r[0] <= 150000 and r[2] > 0)
    if (stream['code']!=code or stream['date']!=20261211 or stream['end']!=stream['total']
            or first[0] != (103000 if code=='513500' else 103100)):
        raise ValueError('Exchange minute open evidence changed')
    return dict(pcfEffectiveDay=str(DAY), pcfAsOfRequestUtc=xml[0]['requested_at_utc'],
                primaryMarketState=row['CREATION_REDEMPTION'],
                firstPositiveVolumeMinuteShanghai=datetime.strptime(str(first[0]).zfill(6), '%H%M%S').time().isoformat(),
                firstPositiveMinuteShares=first[2], exactFirstMatchTime=None,
                pcfDataBody=web[2], pcfXmlBody=xml[2], minuteBody=minute[2])


def compare(close, before):
    manifest = read(close / 'manifest.json')
    actual = {path.relative_to(close).as_posix(): fingerprint(path.read_bytes())
              for path in close.rglob('*') if path.is_file() and path != close / 'manifest.json'}
    if manifest != actual:
        raise ValueError('Scheduled close file set or checksum changed')
    status = read(close / 'result.json')
    start = read(close / 'started.json')
    timer = start.get('timerEvidence') or {}
    invocation = (timer.get('manager_clock') or {}).get('invocation_id')
    triggered = confirmed_service_activation(
        timer, invocation, start['startedAt'],
        timer='etf-research-expansion.timer', service='etf-research-expansion.service'
    )
    if (status['day'] != str(DAY) or status['phase'] != 'close' or status['manual'] is not False
            or triggered is None or triggered.astimezone(SHANGHAI).strftime('%Y-%m-%d %H:%M') != str(DAY) + ' 17:30'):
        raise ValueError('Expected the same-date real scheduled close, not an isolated replay')
    source = close / 'primary'
    rows = [row for row in read(source / 'requests.json') if row['name'].startswith('catalog_')]
    after = checked_catalogs(rows, lambda name: (source / name).read_bytes(), manifest)
    if set(after) != set(before):
        raise ValueError('Later catalog code scope differs')
    if after != {code: value['catalog'] for code,value in status['checks'].items()}:
        raise ValueError('Later recorded catalogs differ from reparse')
    changed = {}
    for code in before:
        origin = {entry['url']: entry for entry in before[code]['rows']}
        target = {entry['url']: entry for entry in after[code]['rows']}
        add = [target[key] for key in sorted(target.keys()-origin.keys())]
        remove = [origin[key] for key in sorted(origin.keys()-target.keys())]
        edit = [target[key] for key in sorted(target.keys() & origin.keys()) if target[key] != origin[key]]
        if add or remove or edit:
            changed[code] = dict(added=add, removed=remove, modified=edit)
    return dict(actualReadyAtUtc=status['readyAt'], actualTriggeredAtUtc=triggered.isoformat(), scheduledClose=True, perFund=changed,
                catalogCount=len(after), catalogRows=sum(row['count'] for row in after.values()),
                requiresNewBodyReview=bool(changed),
                actualRunManifestSha256=fingerprint((close/'manifest.json').read_bytes()))


def audit(actual_close=None):
    receipt,catalogs = just_before_close()
    notices = {r['url']:r for catalog in catalogs.values() for r in catalog['rows']}
    records = docs()
    if set(notices) != {records[key][0]['url'] for key in DOCUMENTS}:
        raise ValueError('Reviewed notices differ from the full individual catalog scope')
    reviews = [notice(records[key], notices[records[key][0]['url']], checks) for key,checks in DOCUMENTS.items()]
    observed = datetime.fromisoformat(receipt['readyAt'])
    sessions = sessions_between(calendar_at(ROOT, observed).ranges, DAY+timedelta(days=1), DAY+timedelta(days=7))
    if not sessions or sessions[0] != date(2026,12,14):
        raise ValueError('Next domestic trading session cannot be established')
    return dict(day=str(DAY), isolatedReceiptAtUtc=receipt['readyAt'], sourceReceiptManifestSha256=
                receipt['sourceReceiptManifestSha256'], catalogCounts={key:val['count'] for key,val in catalogs.items()},
                notices=reviews, separateMarketStatus={code:market_controls(records,code) for code in CATALOGS},
                nextTradingSession=str(sessions[0]), nextSessionOpeningStatus=None,
                actualScheduledComparison=compare(actual_close,catalogs) if actual_close else None,
                researchAdmission=False, registrationAcrossUtcDateVerified=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scheduled-close', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    value = audit(args.scheduled_close)
    with args.output.open('xb') as output:
        output.write(encoded(value))

