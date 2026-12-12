"""Reprice this archived experiment independently from published candles and events."""
from bisect import bisect_left
from collections import Counter
from datetime import date
from decimal import Decimal as D, ROUND_CEILING, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path

import reproduce


HERE = Path(__file__).resolve().parent
CENT = D('.01')
CAPITAL = D('100000')
MODEL_INPUT_SHA = 'f8dc7e2fda3f94d9eaee581dc415f3adc893be472f825b84a1f90ce9e9732e64'


def rounded(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def expected_dates(days, start, monthly):
    index = days.index(start)
    if index + 1 == len(days):
        return [None] * (3 if monthly else 1)
    first = days[index + 1]
    if not monthly:
        return [first]
    period = first.year * 12 + first.month
    result = [first]
    for offset in (1, 2):
        result.append(next((d for d in days[index + 2:] if d.year * 12 + d.month == period + offset), None))
    return result


def independent_account(days, prices, events, start, last, method, result, daily):
    portions = [CAPITAL] if method == 'single' else [D('33333.33'), D('33333.33'), D('33333.34')]
    dates = expected_dates(days, start, method == 'monthly')
    orders = result['orders']
    if dates != [date.fromisoformat(o['day']) for o in orders] or len(dates) != len(portions):
        raise ValueError('Wrong order dates')
    for budget, order in zip(portions, orders):
        if budget != D(order['budgetCny']):
            raise ValueError('Wrong cash offered per order')
    cash, holding = CAPITAL, 0
    payouts = {}
    total_div = D(0)
    max_equity = CAPITAL
    max_dd = D(0)
    index = days.index(start)
    records = {date.fromisoformat(e['recordDate']): e for e in events}
    # All four sealed ex dates equal pay dates. Retain explicit cash availability on payment day.
    if any(e['exDate'] != e['payDate'] for e in events):
        raise ValueError('Independent reviewer needs a separate receivable path for a later payment')
    order_by_day = dict(zip(dates, zip(portions, orders)))
    checks = 0
    for day in days[index:days.index(last) + 1]:
        opening, high, low, close = prices[day]
        payment = payouts.get(day, D(0))
        cash += payment
        total_div += payment
        if day in order_by_day:
            budget, actual = order_by_day[day]
            prior = days[days.index(day) - 1]
            prev_close = prices[prior][3]
            fill = (opening * D('1.0005')).quantize(CENT, rounding=ROUND_CEILING)
            reason = 'modeled_buy'
            if any(e['exDate'] == str(day) and e['announcementDate'] < str(day) for e in events):
                reason = 'known_ex_dividend_day'
            elif max(abs(fill / prev_close - 1), abs(opening / prev_close - 1)) >= D('.09'):
                reason = 'conservative_9pct_buffer'
            elif high == low or not low <= fill <= high:
                reason = 'modeled_price_unconfirmed_in_daily_range'
            qty = 0
            if reason == 'modeled_buy':
                available = min(budget, cash - payment)
                for trial in range(100, int(available / fill) + 1, 100):
                    notional = trial * fill
                    total = notional + rounded(max(D(5), notional * D('.0003'))) + rounded(notional * D('.00001'))
                    if total > available:
                        break
                    qty = trial
                if not qty:
                    reason = 'cash_below_one_lot'
            notional = qty * fill
            commission = rounded(max(D(5), notional * D('.0003'))) if qty else D(0)
            transfer = rounded(notional * D('.00001'))
            debit = notional + commission + transfer
            cost = {'rawPrice': opening, 'fillPrice': fill, 'notionalCny': notional,
                    'commissionCny': commission, 'transferFeeCny': transfer,
                    'slippageCny': (fill - opening) * qty, 'totalDebitCny': debit}
            if (actual['reason'] != reason or actual['shares'] != qty or actual['signalDay'] != str(prior)
                    or any(D(actual[k]) != v for k, v in cost.items())):
                raise ValueError(f'Independent order differs: {start} {day} {method}')
            holding += qty
            cash -= debit
        if day in records:
            e = records[day]
            payouts[date.fromisoformat(e['payDate'])] = holding * D(e['perShare'])
        equity = cash + holding * close
        max_equity = max(equity, max_equity)
        max_dd = min(max_dd, equity / max_equity - 1)
        if daily[checks] != dict(date=day, equity=equity):
            raise ValueError(f'Daily equity mismatch: {day} {method} {start}')
        checks += 1
    drawdown_pct = (max_dd * 100).quantize(D('.0001'), rounding=ROUND_HALF_UP)
    if (equity != D(result['endingEquityCny']) or drawdown_pct != D(result['maxDrawdownPct'])
            or total_div != D(result['attribution']['dividendsCny'])):
        raise ValueError('Independent marks do not reconcile to terminal metrics')
    return checks


def main():
    data = (reproduce.stock.ROOT / 'site/stock-research.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != MODEL_INPUT_SHA:
        raise ValueError('Published independent market inputs have changed')
    study = json.loads(data, parse_float=D)
    prices = {date.fromisoformat(d): (o, h, l, c) for d, o, h, l, c in study['candles']}
    days = sorted(prices)
    market_days, bars, _, _ = reproduce.stock.verified_quotes()
    divs, _, _ = reproduce.stock.verified_dividends()
    summary = json.loads((HERE / 'summary.json').read_bytes())
    report = json.loads((HERE / 'windows.json').read_bytes())
    if tuple(days) != tuple(market_days) or len(report['plannedMonthlyAttempts']) != len(days):
        raise ValueError('Start calendars differ')
    for day in days:
        dates = expected_dates(days, day, True)
        if [str(d) if d else None for d in dates] != report['plannedMonthlyAttempts'][str(day)]:
            raise ValueError('Pending/mature start plan differs')
    if report['plannedMonthlyAttempts']['2025-01-27'] != ['2025-02-05', '2025-03-03', '2025-04-01']:
        raise ValueError('Month-end/Chinese New Year regression')
    counters = Counter()
    for yrs, rows in report['windows'].items():
        expected = {str(day): days[bisect_left(days, reproduce.anniversary(day, int(yrs)))]
                    for day in days if reproduce.anniversary(day, int(yrs)) <= days[-1]}
        if {row['start']: date.fromisoformat(row['end']) for row in rows} != expected or len(rows) != len(expected):
            raise ValueError('Mature start set or cutoff differs')
        for row in rows:
            start, end = date.fromisoformat(row['start']), date.fromisoformat(row['end'])
            ix, stop = days.index(start), days.index(end) + 1
            new_row, paths = reproduce.through_window(days[ix:stop], bars, divs)
            if new_row != row:
                raise ValueError('Stored window differs from its replay')
            for method in reproduce.METHODS:
                counters['accounts'] += 1
                counters['orders'] += len(row[method]['orders'])
                counters['marks'] += independent_account(days, prices, study['dividendEvents'], start, end,
                                                         method, row[method], paths[method])
        if not expected and summary['horizonYears'][yrs]['comparisons'] is not None:
            raise ValueError('Unmatured statistics must be null')
    print(f"Independent audit: {len(days)} start plans, {counters['accounts']} accounts, "
          f"{counters['orders']} orders and {counters['marks']} daily values")


if __name__ == '__main__':
    main()
