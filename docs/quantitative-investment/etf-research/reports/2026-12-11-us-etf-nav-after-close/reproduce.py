"""Rebuild the two U.S. ETF NAV and currency observations from archived receipts."""

from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree
from zipfile import ZipFile
from zoneinfo import ZoneInfo

REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
TZ = ZoneInfo('Asia/Shanghai')
ARCHIVE_HASH = 'df64a053d27daf025119b90cb8f0d7e16e2aab80ad0e3c6bc8ac82485f846cb6'
DATES = ('2026-12-10', '2026-12-11')
CUTOFF = datetime.fromisoformat('2026-12-11T18:00:00+08:00')


def digest(body):
    return sha256(body).hexdigest()


def read_json(body):
    return json.loads(body, parse_float=Decimal)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def checked_zip(archive):
    for group in ('initial', 'followup', 'spot', 'matched'):
        manifest_file = group + '/manifest.json'
        entries = {name for name in archive.namelist() if name.startswith(group + '/')}
        expected = read_json(archive.read(manifest_file))
        require(entries == {manifest_file, *(group + '/' + name for name in expected)}, 'Archive files differ')
        for file, expected_hash in expected.items():
            require(digest(archive.read(group + '/' + file)) == expected_hash, 'Archive file hash differs: ' + file)


def source(archive, group, name, status=200):
    records = read_json(archive.read(group + '/requests.json'))
    receipt, = (row for row in records if row['name'] == name)
    body = archive.read(f'{group}/{name}.body')
    request_at = datetime.fromisoformat(receipt['requested_at_utc'])
    received = datetime.fromisoformat(receipt['receivedAt'])
    require(receipt['status'] == status and receipt['curl_exit'] == 0
            and receipt['url'] == receipt['final_url'] and len(body) == receipt['bytes']
            and digest(body) == receipt['sha256'] and CUTOFF <= request_at <= received,
            'Unexpected captured source: ' + name)
    return body, received.astimezone(TZ).isoformat()


def vendor_history(body, code):
    text = body.decode('utf-8')
    require(re.search(r'var fS_code\s*=\s*"' + code + '"', text), 'Unexpected vendor fund')
    rows = read_json(re.search(r'var Data_netWorthTrend\s*=\s*(\[.*?\]);', text)[1])
    return {datetime.fromtimestamp(row['x'] // 1000, TZ).date().isoformat(): Decimal(row['y']) for row in rows}


def manager_pcf(body, code):
    xml = ElementTree.fromstring(body)
    require(xml.tag == 'SSEPortfolioCompositionFile' and xml.findtext('FundInstrumentID') == code,
            'Unexpected PCF instrument or type')
    nav = Decimal(xml.findtext('NAV')).quantize(Decimal('0.0001'))
    minimum = Decimal(xml.findtext('CreationRedemptionUnit'))
    require((Decimal(xml.findtext('NAVperCU')) / minimum).quantize(Decimal('0.0001')) == nav,
            'PCF unit amounts do not reconcile')
    return dict(appliesOn=xml.findtext('TradingDay'), valuationDay=xml.findtext('PreTradingDay'), nav=format(nav, 'f'))


def official_close(code):
    folder = (PROJECT / 'data/snapshots/etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603/primary')
    name = 'official_' + code + '.body'
    body = (folder / name).read_bytes()
    require(digest(body) == read_json((folder / 'manifest.json').read_bytes())[name], 'Market source hash differs')
    payload = read_json(body)
    require(payload['code'] == code, 'Wrong official quote')
    raw = {str(row[0]): Decimal(row[4]) for row in payload['kline']}
    return {day: raw[day.replace('-', '')] for day in DATES}


def build(archive):
    checked_zip(archive)
    def read(group, name, status=200):
        return source(archive, group, name, status)

    bosera_body, ready = read('initial', 'bosera_nav')
    bosera = read_json(bosera_body)
    require(bosera['retCode'] == '0' and bosera['data']['title'] == '单位净值', 'Wrong Bosera series')
    official = {day: Decimal(value) for row in bosera['data']['resultList'] for day, value in row.items()}
    observed_pcf = {}
    quotes = {}
    for code, manager, prefix, suffix in (('513500', 'matched', 'bosera_pcf_', 'sp'),
                                         ('513100', 'initial', 'gt_pcf_', 'nasdaq')):
        vendor_body, vendor_ready = read('initial', 'eastmoney_' + suffix)
        vendor = vendor_history(vendor_body, code)
        captures = [manager_pcf(read(manager, prefix + day)[0], code) for day in ('1210', '1211')]
        sse_body, sse_ready = read('initial', 'sse_pcf_' + suffix)
        sse, = read_json(sse_body)['result']
        require(sse['TRADE_CODE'] == code and sse['CREATION_REDEMPTION'] == '仅允许赎回'
                and (sse['TRADING_DAY'], sse['PRE_TRADING_DAY'], sse['NAV'].removeprefix('￥'))
                == tuple(captures[-1][key] for key in ('appliesOn', 'valuationDay', 'nav')),
                'SSE PCF and manager PCF differ')
        for row in captures:
            stamp = datetime.strptime(row['valuationDay'], '%Y%m%d').date().isoformat()
            require(Decimal(row['nav']) == vendor[stamp], 'PCF and vendor date-specific NAV differ')
        observed_pcf[code] = dict(manager=captures, exchangeReadyAt=sse_ready, primaryMarket='redemption_only')
        close = official_close(code)
        values = {}
        for day in DATES:
            valuation = official.get(day.replace('-', '')) if code == '513500' else None
            require(vendor.get(day) == valuation, 'Vendor and official availability differ')
            values[day] = dict(closeCny=format(close[day], '.4f'),
                               valuationNavCny=None if valuation is None else format(valuation, 'f'),
                               matchedAvailableBy=None if valuation is None else max(ready, vendor_ready),
                               firstPublishedAt=None, knownAtDomesticClose=None,
                               retrospectivePremiumPercent=(None if valuation is None else
                                                            format(100 * (close[day] / valuation - 1), '.6f')))
        quotes[code] = values

    rate_body, rate_ready = read('matched', 'cfets_two_days')
    control_body, _ = read('spot', 'latest')
    rows = read_json(rate_body)['records']
    control = {row['dealDate']: row for row in read_json(control_body)['records'] if row['ccyPair'] == 'USD/CNY'}
    require({row['dealDate'] for row in rows} == set(DATES) and len(rows) == len(DATES),
            'CFETS returned wrong dates')
    rates = {}
    for row in rows:
        day = row['dealDate']
        require(row == control[day], 'CFETS exact range and broad control differ')
        group = 'initial' if day.endswith('11') else 'matched'
        fixing_name = 'cfets_central_' + day[5:].replace('-', '')
        fixing = read_json(read(group, fixing_name)[0])['data']['vo']
        require(fixing['showDateForCn'] == '2026年12月' + day[-2:] + '日', 'CFETS fixing date differs')
        central = re.search(r'1美元对人民币([0-9.]+)元', fixing['price'])[1]
        rates[day] = dict(centralParity0915=central, reference1500=row['rateOf15hour'],
                          reference1800=row['rateOf18hour'], referenceAvailableBy=rate_ready)
    safe_body, _ = read('followup', 'safe_central_1211')
    safe = re.search(r'<td[^>]*>\s*2026-12-11\s*</td>\s*<td[^>]*>\s*([0-9.]+)', safe_body.decode('utf-8'))[1]
    require(Decimal(safe) / 100 == Decimal(rates['2026-12-11']['centralParity0915']), 'SAFE fixing differs')
    read('initial', 'gt_nav_actual', 404)
    read('followup', 'gt_pcf_1214_control', 404)
    read('matched', 'bosera_pcf_1214', 301)
    return dict(quotes=quotes, creationRedemptionLists=observed_pcf, cnyPerUsd=rates,
                requestedAfter=CUTOFF.isoformat(), synchronizedRealtimePremium=None, researchAdmission=False)


if __name__ == '__main__':
    archive = REPORT / 'raw.zip'
    require(digest(archive.read_bytes()) == ARCHIVE_HASH, 'Archive hash differs')
    with ZipFile(archive) as evidence:
        report = json.dumps(build(evidence), ensure_ascii=True, indent=2, sort_keys=True) + '\n'
        sys.stdout.buffer.write(report.encode('utf-8'))
