"""Verify new 513100 source receipts without reopening the historical admission."""
import argparse
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
REPORTS = HERE.parent
CAPTURE = HERE / 'capture'
DAY = '2025-04-07'
CODE = '513100'
PRIOR = REPORTS / '2026-12-11-513100-official-turnover-proof' / 'verification.json'
PRIOR_SHA = '95dcfb318ba91637fda9db5098c2a57c9b7de38fb8a38252cf6910ce73e2b2e3'
BLOCK = REPORTS / '2026-12-12-513100-block-trade-control' / 'verification.json'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def time(value):
    return datetime.fromisoformat(value)


def receipts():
    rows = read(CAPTURE / 'requests.json')
    assert len({row['key'] for row in rows}) == len(rows)
    for row in rows:
        for key in ('url', 'effectiveUrl'):
            if key in row:
                url = urlsplit(row[key])
                assert url.scheme == 'https' and url.hostname and url.username is None
        if row.get('body'):
            file = CAPTURE / row['body']
            assert file.parent == CAPTURE and file.stat().st_size == row['bytes']
            assert digest(file) == row['sha256']
        if 'receivedAt' in row:
            assert time(row['receivedAt']) >= time(row['requestedAt'])
        else:
            assert row['error'] and time(row['errorAt']) >= time(row['requestedAt'])
    body_files = {row['body'] for row in rows if row.get('body')}
    assert body_files == {path.name for path in CAPTURE.glob('*.body')}
    return {row['key']: row for row in rows}


def target_tencent_row(receipt, code):
    assert receipt['status'] == 200
    text = (CAPTURE / receipt['body']).read_text(encoding='utf-8')
    payload = json.loads(text.removeprefix('kline_day='))
    assert payload['code'] == 0
    params = parse_qs(urlsplit(receipt['url']).query)
    assert params['param'][0].split(',') == ['sh'+code, 'day', '2025-04-03', '2025-04-09', '10', '']
    (row,) = (row for row in payload['data']['sh'+code]['day'] if row[0] == DAY)
    return row


def minutes(receipt, day, interval):
    assert receipt['status'] == 200
    params = parse_qs(urlsplit(receipt['url']).query)
    compact = day.replace('-', '')
    assert params['secid'] == ['1.513100'] and params['fqt'] == ['0']
    assert params['beg'] == params['end'] == [compact] and params['klt'] == [str(interval)]
    payload = read(CAPTURE / receipt['body'])
    assert payload['rc'] == 0 and payload['data']['code'] == CODE
    rows = [row.split(',') for row in payload['data']['klines']]
    assert all(row[0].startswith(day+' ') for row in rows)
    return rows


def build(checked_at):
    assert digest(PRIOR) == PRIOR_SHA
    prior = read(PRIOR)['inheritedDiscrepancy']
    expected_shares = prior['tradedShares']
    expected_price = Decimal(prior['closeCny'])
    assert prior['code'] == CODE and prior['day'] == DAY and prior['admission'] == 'blocked'
    assert prior['authoritativeFinePrecisionAmountCny'] is None
    assert prior['publicApiIntegerConversionRule'] is None
    assert Decimal(prior['ssePublicAmountCny']) - expected_price * expected_shares == Decimal('-0.40')
    block = read(BLOCK)
    assert block['marketDate'] == DAY and block['targetCode'] == CODE
    assert block['targetPublicBlockRows'] == 0 and block['authoritativeDayTurnoverCny'] is None

    found = receipts()
    sources = read(CAPTURE / 'source-conditions.json')
    assert not any(source['targetReceived'] for source in sources.values()
                   if isinstance(source, dict) and 'targetReceived' in source)
    reference = sources['tencentFieldReference']
    assert reference['unit'] == '10000 CNY' and reference['displayedDecimals'] == 2
    target = target_tencent_row(found['tencentNew'], CODE)
    old_format = target_tencent_row(found['tencentLegacy'], CODE)
    positive = target_tencent_row(found['tencentControl'], '513500')
    assert len(old_format) == 6
    assert all(Decimal(price) == expected_price for price in target[1:5] + old_format[1:5])
    volume_idx, amount_idx = reference['volumeFieldIndex'], reference['amountFieldIndex']
    shares = int(Decimal(target[volume_idx]) * reference['volumeMultiplier'])
    assert shares == expected_shares == Decimal(old_format[volume_idx]) * reference['volumeMultiplier']
    raw_amount = Decimal(target[amount_idx])
    assert raw_amount == Decimal('47427.63') and raw_amount.as_tuple().exponent == -2
    assert Decimal(positive[amount_idx]) > 0
    wan_cny = Decimal(10000)
    display_step = wan_cny.scaleb(-reference['displayedDecimals'])
    assert display_step == 100

    sina = found['sinaHist']
    assert sina['status'] == 200 and sina['body'] is None and len(sina['sha256']) == 64
    assert sina['retention'] == 'hash_and_target_row_only'
    excerpt = sina['observedRow']
    assert set(excerpt) == {'day', 'open', 'high', 'low', 'close', 'volume'}
    assert excerpt['day'] == DAY and int(excerpt['volume']) == shares
    assert all(Decimal(excerpt[field]) == expected_price for field in ('open', 'high', 'low', 'close'))
    assert found['neteaseDaily']['status'] == 502

    historical_minutes = {interval: len(minutes(found[f'eastmoneyM{interval}'], DAY, interval))
                          for interval in (5, 15, 60)}
    assert all(count == 0 for count in historical_minutes.values())
    control_day = '2026-12-10'
    control = minutes(found['eastmoneyM60Recent'], control_day, 60)
    assert [row[0] for row in control] == [control_day+' '+t for t in ('10:30', '11:30', '14:00', '15:00')]
    assert Decimal(control[-1][6]) > 0
    rejected = found['tencentM60']
    assert rejected['status'] == 200
    rejection = read(CAPTURE / rejected['body'])
    assert rejection['code'] == 1 and rejection['msg'] == 'bad params'
    failed = {key: found[key]['error'] for key in ('tencentMinuteDated', 'tencentMinuteRecent',
              'hfVendorTarget', 'hfVendorMetadata', 'hfAlphaMonth')}
    assert all(failed.values())
    return {
        'schemaVersion': 1, 'code': CODE, 'tradingDay': DAY, 'checkedAt': checked_at,
        'priorResultSha256': PRIOR_SHA, 'blockDisclosureSha256': digest(BLOCK),
        'requestsSha256': digest(CAPTURE / 'requests.json'),
        'sourceConditionsSha256': digest(CAPTURE / 'source-conditions.json'),
        'receipts': len(found), 'fullBodies': sum(bool(row.get('body')) for row in found.values()),
        'tencentDay': {'closeCny': str(Decimal(target[2])), 'shares': shares,
                       'rawTurnoverWanCny': str(raw_amount), 'displayTurnoverCny': str(raw_amount * wan_cny),
                       'amountDisplayStepCny': str(display_step), 'legacyProvidedAmount': False},
        'sinaDay': {'observedRow': excerpt, 'amountProvided': False, 'fullBodyPreservedHere': False},
        'neteaseDailyHttpStatus': found['neteaseDaily']['status'],
        'eastmoneyTargetMinuteRows': historical_minutes,
        'eastmoneyRecentControl': {'day': control_day, 'rows': len(control),
                                  'lastTime': control[-1][0], 'lastAmountCny': control[-1][6]},
        'tencentMinuteAttempt': {'status': rejected['status'], 'businessCode': rejection['code'],
                                 'message': rejection['msg']},
        'requestErrors': failed, 'publicBlockDisclosureRows': block['targetPublicBlockRows'],
        'quotedSseDayAmountCny': prior['ssePublicAmountCny'],
        'impliedDayAmountCny': prior['impliedAmountCny'],
        'absoluteDiscrepancyCny': '0.40', 'authoritativeFinePrecisionAmountCny': None,
        'publicApiIntegerConversionRule': None, 'dayPriceVolumeAdmission': 'blocked'
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    destination = HERE / 'verification.json'
    result = build(read(destination)['checkedAt'] if args.check else None)
    if not args.check:
        result['checkedAt'] = datetime.now(UTC).isoformat()
    payload = (json.dumps(result, indent=2, ensure_ascii=False) + '\n').encode()
    if args.check:
        assert payload == destination.read_bytes()
        print('PASS: public source receipts and unchanged target day admission')
    else:
        sys.stdout.buffer.write(payload)
