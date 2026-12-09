"""Reconcile SSE statistics with quote, fixed-price and block-trade amounts."""

import argparse
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
from urllib.parse import urlencode

from etf_research.publication import read, sha, verify_bundle


DAY = '2026-12-09'
PAGE_SIZE = 250
SELECT = 'code,amount,last,fp_amount,fp_volume,fp_phase,cpxxsubtype'
BOARD_CODES = {'ashare': 'ASH', 'kshare': 'KSH'}
SOURCE_SCRIPT = 'https://www.sse.com.cn/xhtml/home/2021public/querySearch/search_stocksDepositoryReceipts_2021.js'
HUNDRED_MILLION_CNY = Decimal(100_000_000)
PUBLISHED_UNIT = Decimal('0.01')


def page_rows(folder, receipt, *, board, start, total, exchange_clock, previous_clock):
    name = f'amounts_{board}_{1+start//PAGE_SIZE:02d}'
    query = urlencode(dict(select=SELECT, order='code,ase', begin=start, end=start+PAGE_SIZE))
    url = f'https://yunhq.sse.com.cn:32042/v1/sh1/list/exchange/{board}?{query}'
    body = folder/(name+'.body')
    requested = datetime.fromisoformat(receipt['requested_at_utc'])
    received = datetime.fromisoformat(receipt['receivedAt'])
    digest = sha(body)
    attempts = receipt['attempts']
    if (receipt['name'] != name or receipt['url'] != url or receipt['final_url'] != url
            or receipt['status'] != 200 or receipt['curl_exit'] or receipt.get('error')
            or receipt['certificate_verification_enabled'] is not True
            or receipt['metrics']['ssl_verify_result'] != 0
            or receipt['bytes'] != body.stat().st_size or receipt['sha256'] != digest
            or not attempts or len(attempts) != receipt['actual_requests']
            or receipt['selected_attempt'] != attempts[-1]['name']
            or attempts[-1]['sha256'] != digest or sha(folder/(attempts[-1]['name']+'.body')) != digest
            or not previous_clock <= requested <= received):
        raise ValueError(f'Invalid closing quote receipt for {name}')
    response = json.loads(body.read_bytes(), parse_float=Decimal)
    end = min(total, start+PAGE_SIZE)
    rows = response['list']
    if (response['date'] != int(exchange_clock.strftime('%Y%m%d'))
            or response['time'] != int(exchange_clock.strftime('%H%M%S')) or response['total'] != total
            or response['begin'] != start or response['end'] != end or len(rows) != end-start):
        raise ValueError(f'Different exchange time or incomplete quote page: {name}')
    return rows, received


def board_totals(rows, board):
    previous = ''
    quote_sum, fixed_price_sum, fixed_price_count = Decimal(0), Decimal(0), 0
    for code, quote, close, fixed_price, volume, phase, subtype in rows:
        if (not isinstance(code, str) or len(code) != 6 or not code.isascii() or not code.isdecimal()
                or code <= previous or subtype != BOARD_CODES[board]
                or not isinstance(quote, (int, Decimal)) or not Decimal(quote).is_finite() or quote < 0
                or not isinstance(close, (int, Decimal)) or not Decimal(close).is_finite() or close < 0
                or not isinstance(fixed_price, (int, Decimal))
                or not Decimal(fixed_price).is_finite() or fixed_price < 0
                or type(volume) is not int or volume < 0 or phase.strip() not in ('D0', 'F0')
                or fixed_price != close*volume or (fixed_price > 0 and phase.strip() != 'D0')):
            raise ValueError(f'Invalid closing quote or fixed-price identity for {code}')
        previous = code
        quote_sum += quote
        fixed_price_sum += fixed_price
        fixed_price_count += fixed_price > 0
    return quote_sum, fixed_price_sum, fixed_price_count


def reconcile(folder, breadth_path, block_path):
    verify_bundle(folder)
    run = read(folder/'run.json')
    breadth = read(breadth_path)
    block = read(block_path)
    breadth_digest = sha(breadth_path)
    exchange_clock = datetime.fromisoformat(breadth['current']['breadth']['exchangeSnapshotAt'])
    started = datetime.fromisoformat(run['startedAt'])
    if (run['day'] != DAY or run['sourceScript'] != SOURCE_SCRIPT or run['forwardEligible'] is not False
            or breadth['current']['day'] != DAY or block['day'] != DAY or block['forwardEligible'] is not False
            or block['breadthResultSha256'] != breadth_digest
            or not exchange_clock <= started):
        raise ValueError('Expected same-day closing quote and block evidence tied to the breadth result')
    diagnostic = breadth['marketTurnoverDiagnostic']
    receipts = read(folder/'requests.json')
    expected_pages = sum((diagnostic['boardDifferences'][b]['securities']+PAGE_SIZE-1)//PAGE_SIZE
                         for b in BOARD_CODES)
    if len(receipts) != expected_pages:
        raise ValueError('Incomplete closing quote receipt inventory')
    receipt_iterator = iter(receipts)
    clock = started
    boards = {}
    official_total, reconstructed_total, block_total = Decimal(0), Decimal(0), Decimal(0)
    for board in BOARD_CODES:
        prior = diagnostic['boardDifferences'][board]
        size = prior['securities']
        day_rows = []
        for start in range(0, size, PAGE_SIZE):
            rows, clock = page_rows(folder, next(receipt_iterator), board=board, start=start, total=size,
                                    exchange_clock=exchange_clock, previous_clock=clock)
            day_rows.extend(rows)
        quote_sum, fixed_price, fixed_price_count = board_totals(day_rows, board)
        official = Decimal(prior['officialCny'])
        block_amount = Decimal(block['boards'][board]['blockCny'])
        if (quote_sum != Decimal(prior['quoteSumCny'])
                or Decimal(block['boards'][board]['officialMinusQuoteSumCny']) != official-quote_sum):
            raise ValueError(f'Closing quote total or block evidence differs from official comparison for {board}')
        reconstructed = quote_sum+fixed_price+block_amount
        in_published_units = (reconstructed/HUNDRED_MILLION_CNY).quantize(PUBLISHED_UNIT, rounding=ROUND_HALF_UP)
        if in_published_units*HUNDRED_MILLION_CNY != official:
            raise ValueError(f'Reconstructed turnover differs at published precision for {board}')
        official_total += official
        reconstructed_total += reconstructed
        block_total += block_amount
        boards[board] = dict(securities=size, amountCny=str(quote_sum),
                             securitiesWithFixedPriceTrades=fixed_price_count,
                             fixedPriceCny=str(fixed_price), blockCny=str(block_amount),
                             reconstructedCny=str(reconstructed),
                             matchedStatisticsHundredMillionCny=str(in_published_units),
                             officialCny=str(official), officialMinusReconstructedCny=str(official-reconstructed))
    if (official_total != Decimal(diagnostic['officialStatisticsCny'])
            or block_total != Decimal(block['totalStockBlockCny'])):
        raise ValueError('Published total or stock block total is inconsistent')
    return dict(schemaVersion=1, day=DAY, forwardEligible=False,
                status='reconciled_at_published_precision', exchangeSnapshotAt=exchange_clock.isoformat(),
                asOf=max(clock, datetime.fromisoformat(breadth['asOf'])).isoformat(),
                quoteReceivedAt=[receipt['receivedAt'] for receipt in receipts],
                quoteManifestSha256=sha(folder/'manifest.json'), breadthResultSha256=breadth_digest,
                blockResultSha256=sha(block_path), sourceScript=SOURCE_SCRIPT,
                rounding='Half up per board to 0.01 hundred million CNY',
                boards=boards, officialCny=str(official_total), reconstructedCny=str(reconstructed_total),
                officialMinusReconstructedCny=str(official_total-reconstructed_total))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--quote-snapshot', type=Path, required=True)
    parser.add_argument('--breadth-result', type=Path, required=True)
    parser.add_argument('--block-result', type=Path, required=True)
    arguments = parser.parse_args()
    result = reconcile(arguments.quote_snapshot, arguments.breadth_result, arguments.block_result)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
