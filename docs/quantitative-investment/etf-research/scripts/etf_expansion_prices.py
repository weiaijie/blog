"""Capture and replay a research-only candidate price and liquidity check."""
import argparse
from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
from statistics import median
from urllib.parse import parse_qs, urlsplit

from pypdf import PdfReader

from collect_etf_expansion import ROOT, capture, fund_universe, request, sohu, successful
from etf_research.admission import completed_date, parse_prices, sessions_between
from etf_research.data import RawBar
from etf_research.exchange_calendar import BASE_SHA, calendar_at
from etf_research.official_history import parse_dayk
from etf_research.publication import create, read, sha, verify_bundle
from technical_factors import admit_volume

START = date(2023, 12, 11)
THROUGH = date(2026, 12, 10)
SEALS = {
    '20261211T072758Z-expansion-history-20261210':
        '00ee337dfe4c72ae404a8f364a07c1b5a1794f9cf732b611445aa49f24ad6048',
    '20261211T072824Z-expansion-history-retries':
        '886860a2ef8b80d15d28fa513c4a8539ce8040f642269e7e964f186681508787',
    '20261211T072844Z-expansion-history-segments':
        'e2b80342a9320629ee3cd21ecea032e6b532bdab37d1758298e415d698854b92',
    '20261211T073023Z-expansion-history-tencent-control':
        'd63b4acdbeafa0a7cb5a3a00446e9e3ad66a94d4f4cf0ca5a7e98285622ebf82',
}
LISTINGS = {
    '511130': (date(2024, 3, 28), '2024-08-20/511130_20240820_ME9D.pdf', '上海证券交易所2024-03-28'),
    '511160': (date(2025, 1, 6), '2025-01-06/511160_20250106_1QQ1.pdf', '于2025年1月6日开始在上海证券交易所上市交易'),
}
SINA = 'https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_data=/CN_MarketDataService.getKLineData'
TENCENT = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get'
PROVIDERS = ('official', 'sina', 'sohu', 'tencent')


def official_job(code, market):
    return request('official_' + code, f'https://yunhq.sse.com.cn:32042/v1/{market}1/dayk/{code}'
                   '?begin=0&end=-1&period=day')


def sina_job(code, market):
    return request('sina_' + code, f'{SINA}?symbol={market}{code}&scale=240&ma=no&datalen=1970')


def capture_primary(root, out, start, through):
    now = datetime.now(timezone.utc)
    if start > through or completed_date(now) < through:
        raise ValueError('Expected a completed Shanghai historical interval')
    calendar = calendar_at(root, now)
    if not sessions_between(calendar.ranges, through, through):
        raise ValueError('Quote horizon is not a trading session')
    funds = fund_universe(root)
    candidates = {row['code'] for row in read(root / 'config/etf_expansion.json')['candidates']}
    jobs = []
    for row in funds:
        code, market = row['code'], row['exchange']
        if code in candidates:
            jobs.extend((official_job(code, market), sina_job(code, market), sohu(code, start, through)))
    capture(jobs, out)


def snapshot_records(root, seals, through):
    records = defaultdict(list)
    timestamps = []
    for snapshot, seal in seals.items():
        folder = root / 'data/snapshots' / snapshot
        if folder.name != snapshot or sha(folder / 'manifest.json') != seal:
            raise ValueError('Price snapshot manifest identity mismatch')
        verify_bundle(folder)
        seen = set()
        for row in read(folder / 'requests.json'):
            name = row['name']
            if not re.fullmatch(r'(?:official|sina|sohu|tencent|listing)_[0-9]{6}(?:_[0-9]{8}_[0-9]{8})?', name) or name in seen:
                raise ValueError('Invalid or duplicated request name')
            seen.add(name)
            path = folder / (name + '.body')
            captured = datetime.fromisoformat(row['requested_at_utc'])
            if sha(path) != row['sha256'] or path.stat().st_size != row['bytes'] or completed_date(captured) < through:
                raise ValueError('Price response hash, size or close date changed')
            records[name.split('_')[1]].append((path, row))
            timestamps.append(captured)
    return records, max(timestamps)


def tencent_bars(body, market, code):
    payload = json.loads(body, parse_float=Decimal)
    key = market + code
    if payload['code'] != 0 or list(payload['data']) != [key]:
        raise ValueError('Unexpected Tencent response symbol')
    values = payload['data'][key]
    if {'qfqday', 'hfqday'} & values.keys():
        raise ValueError('Unexpected adjusted Tencent quote')
    bars = {}
    previous = date.min
    for row in values['day']:
        day = date.fromisoformat(row[0])
        open_, close, high, low = map(Decimal, row[1:5])
        prices = (open_, close, high, low)
        if (day <= previous or any(not x.is_finite() or x <= 0 or x % Decimal('.001') for x in prices)
                or not low <= min(open_, close) <= max(open_, close) <= high):
            raise ValueError('Invalid Tencent raw bar')
        bars[day] = RawBar(day, open_, high, low, close)
        previous = day
    if not bars:
        raise ValueError('Missing Tencent raw prices')
    return bars


def dated_scope(row, provider, code, market, through):
    url = urlsplit(row['url'])
    fields = parse_qs(url.query)
    if provider == 'sohu':
        if set(fields) != {'code', 'start', 'end', 'stat', 'order', 'period', 'rt'}:
            raise ValueError('Unexpected Sohu quote parameters')
        start, end = (datetime.strptime(fields[key][0], '%Y%m%d').date() for key in ('start', 'end'))
        expected = sohu(code, start, end)['url']
    else:
        key, frequency, first, last, size, adjustment = fields['param'][0].split(',')
        start, end = date.fromisoformat(first), date.fromisoformat(last)
        expected = f'{TENCENT}?param={market}{code},day,{start},{end},500,'
        if (key, frequency, size, adjustment) != (market + code, 'day', '500', ''):
            raise ValueError('Unexpected Tencent quote parameters')
    if row['url'] != expected or not start <= end <= through:
        raise ValueError('Wrong dated price interval')
    return start, end


def quotes_for(row, body, provider, code, market, through):
    if provider == 'official':
        if row['url'] != official_job(code, market)['url']:
            raise ValueError('Wrong official instrument endpoint')
        return {day: RawBar(day, **fields) for day, fields in parse_dayk(body.decode(), code).items() if day <= through}
    if provider == 'sina':
        if row['url'] != sina_job(code, market)['url']:
            raise ValueError('Wrong Sina instrument endpoint')
        return parse_prices(body, provider, through)
    start, end = dated_scope(row, provider, code, market, through)
    if provider == 'sohu':
        data = json.loads(body.decode('gb18030'))
        if len(data) != 1 or data[0]['code'] != 'cn_' + code:
            raise ValueError('Unexpected Sohu response symbol')
        bars = parse_prices(body, provider, through)
    else:
        bars = tencent_bars(body, market, code)
    if min(bars) < start or max(bars) > end:
        raise ValueError('Dated response returned a quote outside its request')
    return bars


def listing_start(code, records, start):
    if code not in LISTINGS:
        return start, None
    day, filename, expected = LISTINGS[code]
    path, row = next((p, meta) for p, meta in records if meta['name'] == 'listing_' + code)
    if row['url'] != 'https://www.sse.com.cn/disclosure/fund/announcement/c/new/' + filename or not successful(row):
        raise ValueError('Missing verified listing notice')
    page = ''.join(PdfReader(path).pages[0].extract_text().split())
    if code not in page or expected not in page:
        raise ValueError('Listing-date proof failed')
    return max(day, start), dict(day=str(day), url=row['url'], sha256=row['sha256'])


def merge_quotes(records, code, market, through):
    quotes = {source: {} for source in PROVIDERS}
    raw = {}
    changed = set()
    failed = []
    rejected = []
    for path, record in records:
        provider = record['name'].partition('_')[0]
        if provider == 'listing':
            continue
        if not successful(record):
            failed.append(dict(name=record['name'], snapshot=path.parent.name, status=record['status']))
            continue
        body = path.read_bytes()
        try:
            bars = quotes_for(record, body, provider, code, market, through)
        except (ValueError, TypeError, KeyError, IndexError, InvalidOperation) as error:
            rejected.append(dict(name=record['name'], snapshot=path.parent.name, reason=str(error)))
            continue
        earlier = quotes[provider]
        changed.update(day for day, bar in bars.items() if day in earlier and earlier[day] != bar)
        earlier.update(bars)
        if provider in ('official', 'sina'):
            if provider in raw:
                raise ValueError('Unexpected duplicate official or Sina series')
            raw[provider] = body
    return quotes, raw, changed, failed, rejected


def volume_evidence(code, days, official_bars, official, sina):
    """Find all bad days with the shared volume gate, keeping its exact comparisons."""
    if not days:
        return {}, {}
    try:
        volumes, _ = admit_volume(days, {code: official_bars}, {code: official}, {code: sina}, symbols=(code,))
        return volumes[code], {}
    except (ValueError, KeyError, ArithmeticError) as error:
        if len(days) == 1:
            return {}, {str(days[0]): str(error)}
        pivot = len(days) // 2
        left, left_errors = volume_evidence(code, days[:pivot], official_bars, official, sina)
        right, right_errors = volume_evidence(code, days[pivot:], official_bars, official, sina)
        return left | right, left_errors | right_errors


def assess_fund(fund, records, calendar, start, through, lookback, floor):
    code, market = fund['code'], fund['exchange']
    first, listing = listing_start(code, records, start)
    expected = sessions_between(calendar.ranges, first, through)
    if not expected or expected[-1] != through:
        raise ValueError('Quote interval does not end on an expected trading session')
    quotes, raw, changed, failed, rejected = merge_quotes(records, code, market, through)
    if listing and quotes['official'] and min(quotes['official']) != date.fromisoformat(listing['day']):
        raise ValueError('Official series does not begin on the documented listing date')
    extra = sorted({day for bars in quotes.values() for day in bars if first <= day <= through} - set(expected))
    missing = [day for day in expected if not (day in quotes['official'] and day in quotes['sina']
               and (day in quotes['sohu'] or day in quotes['tencent']))]
    conflicts = [day for day in expected if day in changed or
                 len({bars[day] for bars in quotes.values() if day in bars}) > 1]
    gaps = set(missing) | set(conflicts)
    qualified = tuple(day for day in expected if day not in gaps)
    vols, invalid, amounts = {}, {}, {}
    if qualified:
        official = json.loads(raw['official'], parse_float=Decimal)
        secondary = raw['sina'].decode()
        sina = json.loads(secondary[secondary.index('([') + 1:secondary.rindex(')')])
        vols, invalid = volume_evidence(code, qualified, quotes['official'], official, sina)
        amounts = {datetime.strptime(str(row[0]), '%Y%m%d').date(): Decimal(row[6]) for row in official['kline']}
    tail = expected[-lookback:]
    sample = {str(day): str(amounts[day]) for day in tail if day in vols}
    middle = median(map(Decimal, sample.values())) if len(sample) == lookback else None
    liquidity = middle >= floor if middle is not None else None
    ready = len(vols) == len(expected) and not extra and liquidity is True
    two_year_ago = through.replace(year=through.year - 2,
                                   day=min(through.day, monthrange(through.year - 2, through.month)[1]))
    return {day: quotes['official'][day] for day in vols}, vols, dict(
        code=code, index=fund['index'], listingEvidence=listing, firstExpected=str(first), through=str(through),
        expectedDays=len(expected), threeSourcePriceDays=len(qualified), verifiedPriceVolumeDays=len(vols),
        providerDays={provider: sum(day in bars for day in expected) for provider, bars in quotes.items()},
        tencentOnlyThirdSourceDays=sum(day in quotes['tencent'] and day not in quotes['sohu'] for day in qualified),
        missingPriceDates=list(map(str, missing)), conflictingPriceDates=list(map(str, conflicts)),
        unexpectedCalendarDates=list(map(str, extra)), volumeIssues=invalid,
        failedResponses=failed, rejectedResponses=rejected,
        liquidity=dict(first=str(tail[0]), last=str(tail[-1]), days=len(sample), lookback=lookback,
                       thresholdCny=str(floor), medianAmountCny=str(middle) if middle is not None else None,
                       passed=liquidity, verifiedDailyAmountCny=sample),
        hasTwoYearCalendarSpan=first <= two_year_ago,
        priceAndLiquidityPassed=ready, researchAdmission=False,
    )


def audit_prices(root=ROOT, *, start=START, through=THROUGH, seals=SEALS):
    """Return matched raw bars, volumes and candidate diagnostics for pinned evidence."""
    funds = fund_universe(root)
    config = read(root / 'config/etf_expansion.json')
    candidates = {row['code'] for row in config['candidates']}
    lookback = config['candidateLiquidityLookbackSessions']
    floor = Decimal(config['commonCapitalCny']) * config['candidateMedianAmountOrderMultiple']
    if lookback <= 0 or floor <= 0 or start > through:
        raise ValueError('Invalid price audit parameters')
    records, observed = snapshot_records(root, seals, through)
    if records.keys() != candidates:
        raise ValueError('Price evidence does not cover the exact candidate universe')
    calendar = calendar_at(root, observed, pinned=BASE_SHA)
    bars, volumes, checks = {}, {}, {}
    for fund in funds:
        code = fund['code']
        if code in candidates:
            bars[code], volumes[code], checks[code] = assess_fund(
                fund, records[code], calendar, start, through, lookback, floor,
            )
    report = dict(schemaVersion=1, requestedStart=str(start), through=str(through),
                  lastRequestStartedAtUtc=observed.isoformat(), calendarSha256=calendar.digest,
                  priceMode='unadjusted', snapshotSeals=dict(seals), funds=checks, researchAdmission=False)
    return bars, volumes, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--capture-to', type=Path)
    action.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.capture_to:
        capture_primary(ROOT, args.capture_to, START, THROUGH)
    else:
        _, _, report = audit_prices()
        create(args.output, report)
        print(f"Verified price/liquidity: {sum(r['priceAndLiquidityPassed'] for r in report['funds'].values())}")


if __name__ == '__main__':
    main()
