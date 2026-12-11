"""Reproduce the 513100 fine-precision cross-check without changing its gate."""
import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, ROUND_DOWN, ROUND_HALF_UP
from functools import reduce
from hashlib import sha256
import json
from math import gcd
from pathlib import Path
from urllib.parse import parse_qs, urlparse


REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parents[1]
CAPTURE = REPORT / 'capture'
OFFICIAL = ROOT / 'data/snapshots/etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603'
OFFICIAL_MANIFEST_SHA = '02434f694da922b5e76c3bd22b30a24ccda75f6e0e52f3ff32b8748c07315a09'
MARKET = timezone(timedelta(hours=8))
TARGET = '2025-04-07'


def checked(path, expected, size=None):
    body = path.read_bytes()
    if sha256(body).hexdigest() != expected or (size is not None and len(body) != size):
        raise ValueError(f'Invalid evidence digest or size for {path.name}')
    return body


def compare(code, rows, exchange):
    result = []
    for row in rows:
        opened = datetime.fromtimestamp(row['ts_millis_open'] // 1000, MARKET)
        close = datetime.fromtimestamp(row['ts_millis'] // 1000, MARKET)
        assert opened.date() == close.date()
        assert (opened.hour, opened.minute, close.hour, close.minute) == (9, 30, 15, 0)
        day = close.date().isoformat()
        _, *exchange_prices, volume, amount = exchange[int(day.replace('-', ''))]
        quotes = [D(row[key]) for key in ('open', 'high', 'low', 'close')]
        assert quotes == exchange_prices and volume == row['volume']
        _, high, low, _ = quotes
        fine = D(row['turnover'])
        assert low * volume <= fine <= high * volume
        result.append(dict(
            code=code, day=day, closeAt=close.isoformat(), volume=volume,
            open=row['open'], high=row['high'], low=row['low'], close=row['close'],
            ftAmountCny=row['turnover'], ssePublicAmountCny=str(amount), differenceCny=str(fine - D(amount)),
            nearestHalfUpMatches=fine.quantize(D(1), rounding=ROUND_HALF_UP) == amount,
            truncateMatches=fine.quantize(D(1), rounding=ROUND_DOWN) == amount,
        ))
    return result


def analyze(raw_root=None):
    receipts = json.loads((CAPTURE / 'requests.json').read_bytes())
    records = {row['name']: row for row in receipts['requests']}
    raw = {name: checked(CAPTURE / row['bodyFile'], row['sha256'], row['byteCount'])
           for name, row in records.items() if 'bodyFile' in row}
    for name in ('ths-etf-year', 'ths-etf-2026'):
        assert records[name]['httpStatus'] == 502
    for name in ('xq-etf-2025', 'xq-etf-2026', 'xq-control-2025'):
        assert records[name]['httpStatus'] == 400 and json.loads(raw[name])['error_code'] == '400016'
    assert records['sse-historical-v113']['httpStatus'] == 404
    ft_names = ('ft-old-etf', 'ft-new-etf', 'ft-old-batch')
    for name in ft_names:
        params = parse_qs(urlparse(records[name]['url']).query)
        assert params['adjust_kind'] == ['none'] and params['interval_unit'] == ['day']
        assert records[name]['httpStatus'] == 200 and json.loads(raw[name])['code'] == 200
    first, recent, batch = (json.loads(raw[name])['data'] for name in ft_names)
    batch = {row['symbol']: row['items'] for row in batch}
    assert len(first) == 4 and len(recent) == 5 and set(batch) == {'513100.SH', '510300.SH'}
    assert first == batch['513100.SH'] and len(batch['510300.SH']) == 4

    for name, summary in receipts['ths'].items():
        if raw_root is None:
            continue
        source = checked(raw_root / f'{name}.body', records[name]['sha256'], records[name]['byteCount'])
        text = source.decode('gb18030')
        rows = [line.split(',') for line in json.loads(text[text.index('(') + 1:text.rindex(')')])['data'].split(';')]
        amounts = [D(row[6]) for row in rows]
        in_2025 = [int(D(row[6])) for row in rows if row[0].startswith('2025')]
        assert len(rows) == summary['count'] and reduce(gcd, in_2025) == summary['amountIntegerGcdIn2025']
        assert len(in_2025) == summary['rows2025'] and rows[0][0] == summary['first'] and rows[-1][0] == summary['last']
        assert sum(amount != amount.to_integral_value() for amount in amounts) == summary['nonIntegralCount']
        assert sorted({-amount.as_tuple().exponent for amount in amounts}) == summary['displayedDecimalPlaces']
        selected = {r[0] for r in summary['selected']}
        assert [r for r in rows if r[0] in selected] == summary['selected']
    if raw_root is not None:
        row = records['ft-doc']
        doc = checked(raw_root / 'ft-doc.body', row['sha256'], row['byteCount']).decode()
        assert 'etf_candlesticks' in doc and '成交额，单位元' in doc

    manifest = json.loads(checked(OFFICIAL / 'manifest.json', OFFICIAL_MANIFEST_SHA))
    exchange = {}
    for code in ('513100', '510300'):
        filename = f'primary/official_{code}.body'
        record = json.loads(checked(OFFICIAL / filename, manifest[filename]), parse_float=D)
        assert record['code'] == code and record['total'] == len(record['kline'])
        index = {row[0]: row for row in record['kline']}
        assert len(index) == len(record['kline'])
        exchange[code] = index
    comparisons = compare('513100', first + recent, exchange['513100'])
    comparisons.extend(compare('510300', batch['510300.SH'], exchange['510300']))
    assert len({(row['code'], row['day']) for row in comparisons}) == len(comparisons) == 13
    sample = next(r for r in comparisons if r['code'] == '513100' and r['day'] == TARGET)
    ths = next(r for r in receipts['ths']['ths-etf-long']['selected'] if r[0] == '20250407')
    assert [D(x) for x in ths[1:5]] == [D(sample[k]) for k in ('open', 'high', 'low', 'close')]
    assert int(ths[5]) == sample['volume']
    low, high, volume = D(sample['low']), D(sample['high']), sample['volume']
    fine, quoted = D(sample['ftAmountCny']), D(sample['ssePublicAmountCny'])
    reduced = low * volume
    assert low == high and fine == reduced and quoted < fine
    return dict(
        schemaVersion=1, code='513100', targetDay=TARGET,
        sseOfficialManifestSha256=OFFICIAL_MANIFEST_SHA,
        distinctHighPrecisionProviders=1, source='FtShare',
        selection='All 13 distinct code/date pairs returned by the three fixed non-adjusted FtShare requests.',
        nearestWholeYuanMatches=sum(row['nearestHalfUpMatches'] for row in comparisons),
        truncationMatches=sum(row['truncateMatches'] for row in comparisons),
        bothPricesAndVolumeMatch=len(comparisons), observedHalfYuanTies=sum(
            D(r['ftAmountCny']) % 1 == D('0.5') for r in comparisons
        ), comparisons=comparisons, target={
            'ssePublicCny': str(quoted), 'ftFineCny': str(fine), 'ohlcImpliedCny': str(reduced),
            'samePriceExactRangeDifferenceCny': str(fine - quoted),
            'thsDisplayCny': ths[6], 'thsMinusSseCny': str(D(ths[6]) - quoted),
            'thsMinusFineCny': str(D(ths[6]) - fine), 'ssePointRangePasses': low <= quoted / volume <= high,
            'ftPointRangePassesMathematically': low <= fine / volume <= high,
        },
        authoritativeTargetDayFineAmountCny=None, officialIntegerConversion=None, frozenAdmission='blocked',
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--write', action='store_true')
    mode.add_argument('--check', action='store_true')
    parser.add_argument('--raw-root', type=Path)
    args = parser.parse_args()
    result = (json.dumps(analyze(args.raw_root), ensure_ascii=False, indent=2) + '\n').encode()
    if args.write:
        (REPORT / 'verification.json').write_bytes(result)
    elif args.check:
        assert (REPORT / 'verification.json').read_bytes() == result
        print('PASS: precision evidence, 13 pairs and frozen admission boundary')
    else:
        print(result.decode(), end='')


if __name__ == '__main__':
    main()
