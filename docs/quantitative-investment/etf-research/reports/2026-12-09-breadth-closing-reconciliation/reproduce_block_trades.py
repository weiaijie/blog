"""Verify the 9 December SSE block disclosures against the breadth diagnostic."""

import argparse
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
from urllib.parse import urlencode

from etf_research.publication import read, sha, verify_bundle


DAY = '2026-12-09'
PAGE_SIZE = 25
SQL = 'COMMON_SSE_XXPL_JYXXPL_DZJYXX_L_1'
SOURCE = 'https://www.sse.com.cn/disclosure/diclosure/block/deal/dzjyxx/'
BOARD_BY_PREFIX = {
    '600': 'ashare', '601': 'ashare', '603': 'ashare', '605': 'ashare',
    '688': 'kshare', '689': 'kshare',
    '512': 'fund', '516': 'fund', '562': 'fund',
}


def page_url(page):
    params = {
        'isPagination': 'true',
        'pageHelp.pageSize': PAGE_SIZE,
        'pageHelp.pageNo': page,
        'pageHelp.beginPage': page,
        'pageHelp.cacheSize': 1,
        'pageHelp.endPage': page,
        'sqlId': SQL,
        'stockId': '',
        'startDate': DAY,
        'endDate': DAY,
    }
    return 'https://query.sse.com.cn/commonQuery.do?' + urlencode(params)


def checked_rows(folder, receipt, page, total, previous_clock, cutoff):
    name = f'block_trades_{page:02d}'
    body = folder/(name+'.body')
    requested = datetime.fromisoformat(receipt['requested_at_utc'])
    received = datetime.fromisoformat(receipt['receivedAt'])
    digest = sha(body)
    attempts = receipt['attempts']
    if (receipt['name'] != name or receipt['url'] != page_url(page)
            or receipt['url'] != receipt['final_url'] or receipt['status'] != 200
            or receipt['curl_exit'] or receipt.get('error')
            or receipt['certificate_verification_enabled'] is not True
            or receipt['metrics']['ssl_verify_result'] != 0
            or digest != receipt['sha256'] or body.stat().st_size != receipt['bytes']
            or not attempts or len(attempts) != receipt['actual_requests']
            or receipt['selected_attempt'] != attempts[-1]['name']
            or attempts[-1]['sha256'] != digest
            or sha(folder/(attempts[-1]['name']+'.body')) != digest
            or not previous_clock <= requested <= received <= cutoff):
        raise ValueError(f'Invalid SSE block disclosure receipt for page {page}')
    response = read(body)
    pagination = response['pageHelp']
    rows = response['result']
    if total is None:
        total = pagination['total']
    if (response['sqlId'] != SQL or any(response[key] for key in ('actionErrors', 'fieldErrors', 'actionMessages'))
            or pagination['pageNo'] != page or pagination['pageSize'] != PAGE_SIZE
            or pagination['pageCount'] != 2 or pagination['total'] != total
            or not PAGE_SIZE < total <= 2*PAGE_SIZE or pagination['data'] != rows
            or len(rows) != min(PAGE_SIZE, total-(page-1)*PAGE_SIZE)):
        raise ValueError(f'Incomplete SSE block disclosure page {page}')
    return rows, total, received


def reproduce(folder, breadth_path):
    verify_bundle(folder)
    run = read(folder/'run.json')
    breadth = read(breadth_path)
    cutoff = datetime.fromisoformat(breadth['asOf'])
    after_close = datetime.fromisoformat(breadth['current']['breadth']['exchangeSnapshotAt'])
    started = datetime.fromisoformat(run['startedAt'])
    if (run['day'] != DAY or run['sourcePage'] != SOURCE or run['forwardEligible'] is not False
            or breadth['current']['day'] != DAY or not after_close <= started <= cutoff):
        raise ValueError('Expected the dated, independently captured disclosure and matching breadth close')

    receipts = read(folder/'requests.json')
    if len(receipts) != 2:
        raise ValueError('Expected two disclosure receipts')
    clock, total = started, None
    seen = set()
    counts = dict.fromkeys(BOARD_BY_PREFIX.values(), 0)
    amounts = dict.fromkeys(BOARD_BY_PREFIX.values(), Decimal(0))
    for page, receipt in enumerate(receipts, 1):
        rows, total, clock = checked_rows(folder, receipt, page, total, clock, cutoff)
        for row in rows:
            code, number = row['stockid'], row['NUM']
            board = BOARD_BY_PREFIX.get(code[:3])
            amount = Decimal(row['tradeamount'])*10000
            if (row['tradedate'] != DAY or number in seen or board is None
                    or len(code) != 6 or not code.isascii() or not code.isdecimal()
                    or not amount.is_finite() or amount <= 0):
                raise ValueError(f'Unverified SSE block disclosure row for {code}')
            seen.add(number)
            counts[board] += 1
            amounts[board] += amount
    if len(seen) != total:
        raise ValueError('Incomplete SSE block disclosure inventory')

    diagnostic = breadth['marketTurnoverDiagnostic']
    differences = {board: Decimal(diagnostic['boardDifferences'][board]['officialMinusQuoteSumCny'])
                   for board in ('ashare', 'kshare')}
    if sum(differences.values()) != Decimal(diagnostic['officialMinusQuoteSumCny']):
        raise ValueError('Board differences do not reconcile to the breadth diagnostic')
    boards = {}
    for board, difference in differences.items():
        boards[board] = dict(trades=counts[board], blockCny=str(amounts[board]),
                             officialMinusQuoteSumCny=str(difference),
                             conditionalResidualCny=str(difference-amounts[board]))
    stock_total = sum(amounts[board] for board in differences)
    return dict(schemaVersion=1, day=DAY, sourcePage=SOURCE, forwardEligible=False, records=total,
                manifestSha256=sha(folder/'manifest.json'), breadthResultSha256=sha(breadth_path),
                receivedAt=[receipt['receivedAt'] for receipt in receipts], boards=boards,
                funds=dict(trades=counts['fund'], blockCny=str(amounts['fund'])),
                totalStockBlockCny=str(stock_total),
                conditionalResidualCny=str(sum(differences.values())-stock_total),
                attribution='unknown',
                residualAssumption='All disclosed stock block amounts are included only in official statistics.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--block-snapshot', type=Path, required=True)
    parser.add_argument('--breadth-result', type=Path, required=True)
    args = parser.parse_args()
    result = reproduce(args.block_snapshot, args.breadth_result)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
