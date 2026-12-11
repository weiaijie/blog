"""Read sealed follow-up evidence for two cross-border ETF candidates."""
import argparse
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
import json
from pathlib import Path
import re
from xml.etree import ElementTree

from pypdf import PdfReader

from verify_expansion_cross_border import ROOT, TZ, manager_pcf, sources, verify_pdf
from etf_research.publication import create, read, sha, verify_bundle
from nav_fx_sources import tables

SEALS = {
    '20261211T080603Z-expansion-cross-border-precision':
        'cdc48c42560b1e850070941ee0f3b959401d67f39fe2444d7f27381c1a362939',
    '20261211T080718Z-expansion-cross-border-disclosure':
        '8198eda2502d00ae3224b0d2739eb5d6d6f7b86a075adb4b1608f48091a7de7b',
    '20261211T080847Z-expansion-cross-border-pcf':
        '8675569b635752f460bf31aec5999eb828a6bce24e8ad6ec0e2a3af83f5b110b',
    '20261211T080930Z-expansion-cross-border-minute':
        'daf31f1836d8ee1e00f1f6851799eb5d6c9138e69e0a42f81f7f24da22563eb6',
}
FILING = 'https://www.sse.com.cn/disclosure/fund/announcement/c/new/'
SYMBOLS = ('513100', '513180')
DAYS = (20261210, 20261211)


def observations(root):
    records = {}
    for name, digest in SEALS.items():
        folder = root / 'data/snapshots' / name
        if sha(folder / 'manifest.json') != digest:
            raise ValueError('Follow-up snapshot identity changed')
        verify_bundle(folder)
        for row in read(folder / 'requests.json'):
            key = row['name']
            if key in records or not re.fullmatch('[a-z0-9_]+', key):
                raise ValueError('Invalid follow-up request name')
            path = folder / (key + '.body')
            received = datetime.fromisoformat(row['requested_at_utc']).astimezone(TZ)
            if (sha(path) != row['sha256'] or path.stat().st_size != row['bytes']
                    or received.strftime('%Y%m%d') != '20261211' or received.hour < 16):
                raise ValueError('Follow-up response identity or collection time changed')
            records[key] = row, path.read_bytes()
    return records


def response(records, key):
    meta, body = records[key]
    if meta['exit_code'] or meta['status'] != 200 or meta['url'] != meta['effective_url'] or not body:
        raise ValueError('Unusable follow-up response: ' + key)
    return body


def payload(records, key):
    return json.loads(response(records, key), parse_float=Decimal)


def kline(records, key, code, width):
    reply = payload(records, key)
    if reply['code'] != code or not (len(reply['kline']) == reply['end'] - reply['begin']
                                     and reply['end'] == reply['total']):
        raise ValueError('Wrong instrument or incomplete exchange K-line history')
    days = [row[0] for row in reply['kline']]
    if days != sorted(set(days)) or any(len(row) != width for row in reply['kline']):
        raise ValueError('Invalid K-line series')
    return {row[0]: row[1:] for row in reply['kline']}


def amounts(records, root):
    spec = PdfReader(BytesIO(response(records, 'sse_history_spec_113')))
    snap = ''.join(spec.pages[4].extract_text().split())
    bars = ''.join(spec.pages[7].extract_text().split())
    if not all(item in snap for item in ('基金：份', '单位：元')) or not all(
        item in bars for item in ('Amount成交金额NUMBER(3)', '由2位精度调整为3位精度')
    ):
        raise ValueError('Historical CSV amount and volume definitions changed')
    code, day = '513100', 20250407
    series = kline(records, 'sse_dayk_amount', code, 8)
    original_snapshot = root / 'data/snapshots/20261211T072758Z-expansion-history-20261210'
    verify_bundle(original_snapshot)
    baseline = json.loads((original_snapshot / 'official_513100.body').read_bytes(), parse_float=Decimal)
    [original] = [row[1:] for row in baseline['kline'] if row[0] == day]
    amount, shares, opening, high, low, closing, _ = series[day]
    if (baseline['code'] != code or (opening, high, low, closing, shares, amount) !=
            tuple(original)
            or not opening == high == low == closing):
        raise ValueError('Unadjusted single-price day changed')

    east = payload(records, 'eastmoney_amount')['data']
    alternate = payload(records, 'eastmoney_amount_alternate')['data']
    em_day, em_open, em_close, em_high, em_low, em_lots, em_amount = next(
        row.split(',') for row in east['klines'] if row.startswith('2025-04-07,')
    )
    [sohu] = json.loads(response(records, 'sohu_amount').decode('gb18030'))
    sohu_row, = [row for row in sohu['hq'] if row[0] == em_day]
    if (east != alternate or east['code'] != code or east['market'] != 1 or sohu['code'] != 'cn_'+code
            or tuple(map(Decimal, (em_open, em_high, em_low, em_close))) != (opening, high, low, closing)
            or tuple(map(Decimal, (sohu_row[1], sohu_row[6], sohu_row[5], sohu_row[2])))
            != (opening, high, low, closing) or int(em_lots)*100 != shares or int(sohu_row[7])*100 != shares):
        raise ValueError('Public amount controls disagree on instrument, price or volume')
    expected = closing * shares
    if Decimal(em_amount) != amount or not expected > amount:
        raise ValueError('Strict amount comparison no longer reproduces the blocker')
    return dict(day=em_day, code=code, closeCny=str(closing), tradedShares=shares,
                impliedAmountCny=str(expected), ssePublicAmountCny=str(amount),
                ssePublicIntegerRows=sum(type(row[0]) is int for row in series.values()),
                ssePublicTotalRows=len(series), eastmoneyAmountCny=em_amount,
                sohuAmountRaw=sohu_row[8], sohuWanCnyConverted=str(Decimal(sohu_row[8])*10000),
                sseMinusImpliedCny=str(amount - expected), authoritativeFinePrecisionAmountCny=None,
                publicApiIntegerConversionRule=None, admission='blocked')


def iopv(records):
    results = {}
    for code in SYMBOLS:
        main = kline(records, 'dayk_iopv_'+code, code, 5)
        reordered = kline(records, 'dayk_iopv_control_'+code, code, 5)
        per_day = {}
        for day in DAYS:
            close, estimate, tick_time, previous = main[day]
            if reordered[day] != [estimate, close, previous, tick_time] or not estimate > 0 or tick_time is not None:
                raise ValueError('Daily IOPV field controls changed')
            per_day[str(day)] = dict(closeCny=str(close), exchangeDailyIopvCny=str(estimate),
                                     closeToDailyIopvPct=str((close/estimate-1)*100),
                                     preciseIopvBroadcastTimeShanghai=None)
        snap = payload(records, 'snap_'+code)
        instrument, day, stamp, close, _, estimate, *_ = snap['snap']
        if (instrument != code or day != DAYS[-1] or snap['code'] != code or snap['date'] != day
                or not 160000 <= stamp <= snap['time'] or [close, estimate] != main[day][:2]):
            raise ValueError('After-close IOPV snapshot differs from exchange daily values')
        results[code] = dict(daily=per_day, afterCloseSnapshotDay=day,
                             afterCloseSnapshotTimeShanghai=datetime.strptime(str(stamp), '%H%M%S').time().isoformat())
    return results


def eastmoney_minutes(records, code, day):
    day_prefix = datetime.strptime(str(day), '%Y%m%d').date().isoformat() + ' '
    instrument = payload(records, 'eastmoney_intraday_'+code)['data']
    if instrument['code'] != code or instrument['market'] != 1:
        raise ValueError('Wrong intraday instrument')
    entries = [row.split(',') for row in instrument['trends'] if row.startswith(day_prefix)]
    return {int(row[0][-5:].replace(':','')+'00'): (Decimal(row[2]), int(row[5])*100, Decimal(row[6]))
            for row in entries}


def minute_evidence(records):
    historical_fallbacks = ('sse_minute_20250407', 'sse_minute_prior_513100', 'sse_minute_prior_513180')
    for key in historical_fallbacks:
        if payload(records, key)['date'] != DAYS[-1]:
            raise ValueError('Historical minute endpoint date behavior changed')
    outcome = {}
    for code in SYMBOLS:
        raw = payload(records, 'sse_minute_'+code)
        if (raw['code'] != code or raw['date'] != DAYS[-1] or raw['begin'] != 0
                or len(raw['line']) != raw['end'] or raw['end'] != raw['total']):
            raise ValueError('Actual minute session incomplete')
        rows = {stamp: (price, volume, amount) for stamp, price, volume, amount, ind in raw['line'] if ind is None}
        if len(rows) != len(raw['line']):
            raise ValueError('Minute IOPV missingness changed')
        for day in DAYS:
            independent = eastmoney_minutes(records, code, day)
            morning = {stamp: row for stamp, row in independent.items() if 93000 <= stamp <= 103100}
            start = next(stamp for stamp, row in morning.items() if row[1] > 0)
            if len(morning) != 62 or start != (103100 if code == '513100' else 93000):
                raise ValueError('Unexpected opening minute coverage')
            differences = None
            if day == DAYS[-1]:
                if rows[start] != morning[start] or rows[150000] != independent[150000]:
                    raise ValueError('Official opening or closing minute differs from vendor')
                differences = [dict(time=stamp, officialShares=rows[stamp][1], vendorShares=row[1],
                                    priceAndAmountMatch=(rows[stamp][0], rows[stamp][2]) == (row[0], row[2]))
                               for stamp, row in morning.items() if rows[stamp] != row]
                if code == '513100' and differences:
                    raise ValueError('Halt-window minute rows differ from vendor')
            outcome.setdefault(code, {})[str(day)] = dict(
                firstPositiveMinuteLabelShanghai=datetime.strptime(str(start).zfill(6), '%H%M%S').time().isoformat(),
                firstPositiveMinuteShares=morning[start][1], officialOpenAndCloseRowsMatched=day == DAYS[-1],
                officialMinuteDifferencesThrough1031=differences, exactFirstExecutionTimeShanghai=None)
    return outcome, list(historical_fallbacks)


def nav_history(records, code):
    text = response(records, 'vendor_nav_'+code).decode('utf-8-sig')
    if not re.search(r'var fS_code\s*=\s*"'+code+'"', text):
        raise ValueError('Wrong vendor valuation series')
    values = json.loads(re.search(r'var Data_netWorthTrend\s*=\s*(\[.*?\]);', text)[1], parse_float=Decimal)
    return {datetime.fromtimestamp(row['x']/1000, TZ).strftime('%Y%m%d'): row['y'] for row in values}


def pcf(records, code, old):
    [web] = payload(records, 'sse_pcf_data_'+code)['result']
    xml = ElementTree.fromstring(response(records, 'sse_pcf_download_'+code))
    ref = '20261209' if code == '513100' else '20261210'
    nav = Decimal(xml.findtext('NAV'))
    creation_unit = Decimal(xml.findtext('CreationRedemptionUnit'))
    nav_per_unit = Decimal(xml.findtext('NAVperCU'))
    if (xml.tag != 'SSEPortfolioCompositionFile' or xml.findtext('FundInstrumentID') != code
            or xml.findtext('TradingDay') != str(DAYS[-1]) or xml.findtext('PreTradingDay') != ref
            or (web['TRADE_CODE'], web['TRADING_DAY'], web['PRE_TRADING_DAY']) != (code, str(DAYS[-1]), ref)
            or Decimal(web['CREATION_REDEMPTION_UNIT']) != creation_unit
            or Decimal(web['NAVPERCU'].lstrip('￥')) != nav_per_unit
            or nav != (nav_per_unit/creation_unit).quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)
            or Decimal(web['NAV'].lstrip('￥')) != nav or web['PUBLISH_IOPV'] != '是'
            or xml.findtext('PublishIOPVFlag') != '1'):
        raise ValueError('Exchange PCF index and XML disagree')
    vendor = nav_history(records, code)
    if vendor.get(ref) != nav or str(DAYS[-1]) in vendor:
        raise ValueError('Unexpected vendor daily NAV coverage')
    if code == '513100':
        manager = manager_pcf(old, datetime.strptime(str(DAYS[-1]), '%Y%m%d').date(),
                              datetime.strptime(ref, '%Y%m%d').date())
        if str(DAYS[0]) in vendor or web['CREATION_REDEMPTION'] != '仅允许赎回':
            raise ValueError('Unexpected US ETF valuation or creation status')
    else:
        text = response(records, 'camc_nav').decode('utf-8-sig')
        if not re.search(r'name="fundcode"\s+value="513180"', text):
            raise ValueError('Wrong ChinaAMC NAV series')
        same_day, = [row for row in tables(text) if row and row[0] == '2026-12-10']
        manager = Decimal(same_day[1])
        if any(row and row[0] == '2026-12-11' for row in tables(text)) or web['CREATION_REDEMPTION'] != '申购和赎回皆允许':
            raise ValueError('Unexpected Hong Kong ETF valuation or creation status')
    if manager != nav:
        raise ValueError('Manager NAV disagrees with exchange PCF')
    queried = datetime.fromisoformat(records['sse_pcf_download_'+code][0]['requested_at_utc'])
    return dict(effectiveDay=web['TRADING_DAY'], valuationDay=ref, unitNavCny=str(nav),
                creationRedemptionStatus=web['CREATION_REDEMPTION'],
                requestTimestampShanghai=queried.astimezone(TZ).isoformat(), responseCompletedTimestampShanghai=None,
                preciseFirstPublicTimestampShanghai=None, navKnownAtDomesticClose=None)


def verify_halts(records, old):
    prior = '2026-12-10/513100_20261210_1OBG.pdf'
    latest = '2026-12-11/513100_20261211_5ZIM.pdf'
    risk = '2026-12-11/513100_20261211_MYS9.pdf'
    verify_pdf(old, 'gt_halt', FILING+prior, [(1, '2026年12月10日开市起至当日10:30停牌')])
    verify_pdf(records, 'gt_halt_20261211', FILING+latest,
               [(1, '交易代码：513100'), (1, '2026年12月11日开市起至当日10:30停牌')])
    verify_pdf(records, 'gt_premium_20261211', FILING+risk, [(1, '交易价格明显高于基金份额参考净值')])
    catalog = payload(records, 'ssecatalog_513100')['result']
    if not {'/disclosure/fund/announcement/c/new/'+path for path in (prior, latest, risk)}.issubset(
        row['URL'] for row in catalog
    ) or payload(records, 'ssecatalog_513180')['result']:
        raise ValueError('Dated exchange notice catalog changed')
    return dict(openingHaltUntilShanghai='10:30', documents=[FILING+prior, FILING+latest], exactResumeTimeShanghai=None)


def audit(root=ROOT):
    records = observations(root)
    old, _ = sources(root)
    minutes, attempts = minute_evidence(records)
    return dict(amount=amounts(records, root), iopv=iopv(records), minutes=minutes,
                pcf={code: pcf(records, code, old) for code in SYMBOLS},
                openingHalt513100=verify_halts(records, old),
                historicalMinuteRequestsReturningCurrentSession=attempts,
                failedTransport=[dict(request=key, httpStatus=meta['status'], exitCode=meta['exit_code'])
                                 for key, (meta, _) in records.items() if meta['status'] != 200 or meta['exit_code']],
                snapshotSeals=SEALS, gatesChanged=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    arguments = parser.parse_args()
    create(arguments.output, audit())
