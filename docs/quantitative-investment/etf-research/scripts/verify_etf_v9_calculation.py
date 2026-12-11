"""Exercise the isolated December 11 candidate and the published v8 control."""

import argparse
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

import interactive_backtest as work
import recent_backtest as api
from etf_research.policy_events import instant
from etf_research.publication import read
from prepare_etf_v9_provider import ROOT, clock, prepare_provider
from research_profile import DEC10


HALT_CONTROL = dict(start='2026-12-09', end='2026-12-10', capital='100000',
                    weights='0,1,0,1', rebalance='monthly', fees='base')
DIVIDEND_CONTROL = dict(HALT_CONTROL, start='2026-09-16', end='2026-09-24', weights='1,0,0,1')
ORDER_FIELDS = ('signal', 'symbol', 'side', 'requested', 'filled', 'target', 'fee', 'reason')
DEC10_COMPARISON = ROOT / 'reports/2026-12-11-dec10-version-change/comparison.json'


def checked_parameters(operation, raw):
    return api.parameters(operation, urlencode(raw))


def candidate_calculate(provider, operation, raw):
    """Run the production operation with a request-local provider and no production profile."""
    if operation not in ('account', 'replay'):
        raise ValueError('The isolated calculation covers account and chronological allocation replay')
    scope = 'isolated-2026-12-11'
    def isolated_provider(name):
        if name != scope:
            raise ValueError('Unexpected profile during isolated candidate calculation')
        return provider

    with patch.object(work, 'data_module', side_effect=isolated_provider):
        token = work.current.set(scope)
        try:
            return api.OPERATIONS[operation](checked_parameters(operation, raw))
        finally:
            work.current.reset(token)


def reconcile(account, replay, events):
    days = [entry['date'] for entry in account['daily']]
    frames = replay['frames']
    if (not days or days != [frame['date'] for frame in frames] or days != sorted(set(days))
            or replay['step'] != replay['totalSessions'] or replay['step'] != len(frames)):
        raise ValueError('Account dates differ from the chronological replay')
    params = account['parameters']
    cost = work.SCENARIOS[params['fees']]
    capital = Decimal(params['capital'])
    cash, fees, peak, prior = capital, Decimal(0), capital, capital
    holdings = {code: 0 for code in frames[0]['holdings']}
    intervals = [item for item in events if item.symbol in holdings and days[0] <= item.record_date <= days[-1]]
    orders = defaultdict(list)
    for order in account['orders']:
        orders[order['day']].append(order)
    if orders.keys() - set(days):
        raise ValueError('Account order appears outside the verified interval')
    entitlement, receivable = {}, {}
    payments, balances, reserved_days, unfilled, filled = [], [], 0, 0, 0

    for row, frame in zip(account['daily'], frames, strict=True):
        day = row['date']
        blocked = Decimal(0)
        for event in intervals:
            if event.ex_date == day:
                receivable[event.key] = entitlement[event.key] * event.per_share
            if event.pay_date <= day and event.key in receivable:
                paid = receivable.pop(event.key)
                cash += paid
                if day == event.pay_date:
                    blocked += paid
                if paid:
                    payments.append(dict(day=day, symbol=event.symbol, amount=paid))
        reserved_days += blocked > 0
        actual_orders = orders[day]
        expected_projection = [
            dict({key: order[key] for key in ORDER_FIELDS},
                 price=order['modeled_price'] if order['filled'] else None)
            for order in actual_orders
        ]
        if frame['orders'] != expected_projection:
            raise ValueError('Account and replay orders disagree')
        for order in actual_orders:
            symbol, side, count, fee = (order[key] for key in ('symbol', 'side', 'filled', 'fee'))
            if (order['signal'] >= day or order['signal'] not in days or order['open'] != frame['bars'][symbol]['open']
                    or side not in ('buy', 'sell') or count < 0 or count > order['requested'] or count % 100
                    or (order['reason'] == 'opening_halt' and count > 0)):
                raise ValueError('Order signal, price, lot, fill or opening restriction differs')
            if not count:
                if fee:
                    raise ValueError('An unfilled order incurred a commission')
                unfilled += 1
                continue
            filled += 1
            notional = order['modeled_price'] * count
            expected_fee = max(cost.minimum_commission, notional * cost.commission_rate).quantize(
                Decimal('0.01'), rounding=ROUND_HALF_UP)
            if fee != expected_fee:
                raise ValueError('Commission differs from the frozen fee scenario')
            if side == 'buy':
                if notional + fee > cash - blocked:
                    raise ValueError('The trade spends cash before it becomes available')
                cash -= notional + fee
                holdings[symbol] += count
            else:
                tax = (notional * cost.sell_tax_rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                cash += notional - fee - tax
                holdings[symbol] -= count
                if holdings[symbol] < 0:
                    raise ValueError('The trade sells more units than held')
            fees += fee
        due = sum(receivable.values(), Decimal(0))
        stock_value = sum((frame['bars'][code]['close'] * count for code, count in holdings.items()), Decimal(0))
        equity = cash + due + stock_value
        peak = max(peak, equity)
        if (frame['holdings'] != holdings or frame['cash'] != cash or frame['availableCash'] != cash - blocked
                or frame['receivables'] != due or frame['equity'] != equity or frame['dayPnl'] != equity - prior
                or frame['pnl'] != equity - capital or frame['drawdown'] != equity / peak - 1
                or row['equity'] != equity or row['drawdown'] != frame['drawdown']):
            raise ValueError('Daily account equity, holdings or cash do not reconcile')
        balances.append(dict(day=day, cash=cash, availableCash=cash-blocked, receivables=due,
                             marketValue=stock_value, equity=equity, holdings=holdings.copy()))
        prior = equity
        for event in intervals:
            if event.record_date == day:
                entitlement[event.key] = holdings[event.symbol]
    summary = account['summary']
    if (summary['ending_equity'] != prior or summary['pnl'] != prior - capital
            or summary['commissions'] != fees or summary['filled_orders'] != filled
            or summary['sessions'] != len(frames)):
        raise ValueError('Account totals do not reconcile to daily cash and orders')
    return dict(sessions=len(frames), filledOrders=filled, unfilledOrders=unfilled,
                commissions=fees, endingCash=cash, endingEquity=prior, netPnl=prior-capital,
                dividendPayments=payments, paymentDayCashHeld=reserved_days, dailyBalances=balances)


def verified_run(calculate, params, events):
    account = calculate('account', params)
    replay = calculate('replay', dict(params, model='allocation', step='all'))
    balances = reconcile(account, replay, events)
    for step in range(1, replay['totalSessions']):
        prefix = calculate('replay', dict(params, model='allocation', step=str(step)))
        if prefix['step'] != step or prefix['frames'] != replay['frames'][:step]:
            raise ValueError('A later market bar changes an earlier replay frame')
    return dict(parameters=params, **balances, prefixSteps=replay['totalSessions']-1,
                accountSha256=sha256(work.encode(account)).hexdigest(),
                replaySha256=sha256(work.encode(replay)).hexdigest()), account


def opening_control(account):
    blocked = [order for order in account['orders'] if order['symbol'] == '513500']
    bonds = [order for order in account['orders'] if order['symbol'] == '511010']
    if (len(blocked) != 1 or blocked[0]['reason'] != 'opening_halt' or blocked[0]['filled'] != 0
            or len(bonds) != 1 or bonds[0]['filled'] == 0):
        raise ValueError('Expected a blocked S&P 500 opening order and an executed Treasury order')
    return blocked[0], bonds[0]


def verify_v8_control():
    def calculate(operation, raw):
        return api.calculate(operation, checked_parameters(operation, raw), DEC10)

    options = api.options(DEC10)
    readback = read(ROOT / 'reports/2026-12-11-expansion-admission-ledger/live-v8.json')
    if sha256(work.encode(options)).hexdigest() != readback['bodySha256']:
        raise ValueError('The frozen v8 options differ from the production readback')
    inputs, _, _ = api.data_module(DEC10).admitted()
    events = inputs[0].dividends
    halt, account = verified_run(calculate, HALT_CONTROL, events)
    halted, filled = opening_control(account)
    comparison_raw = DEC10_COMPARISON.read_bytes()
    from dec10_change import REPORT_SHA

    if sha256(comparison_raw).hexdigest() != REPORT_SHA:
        raise ValueError('The published December 10 comparison changed')
    comparison = next(item for item in read(DEC10_COMPARISON)['controls'] if item['scenario'] == 'market-sp500')
    if json.loads(work.encode(account['orders'])) != comparison['actualOrders']:
        raise ValueError('The v8 orders differ from the published opening control')
    halt.update(haltedOrder=halted, filledTreasuryOrder=filled, archivedCase=comparison['case'])
    dividends, _ = verified_run(calculate, DIVIDEND_CONTROL, events)
    if not dividends['dividendPayments'] or not dividends['paymentDayCashHeld']:
        raise ValueError('The actual v8 dividend control did not exercise payment-day cash')
    defaults = {}
    for operation, key in (('method-windows', 'methodWindowsDefaults'),
                           ('technical-factors', 'technicalFactorsDefaults')):
        result = calculate(operation, options[key])
        filename, expected = api.DEC10_ARCHIVES[operation]
        if sha256(work.encode(result)).hexdigest() != expected:
            raise ValueError('The standard calculation differs from the sealed default: ' + filename)
        defaults[operation] = expected
    return dict(state='v8_control_verified', profile=DEC10, through=options['last'],
                optionsSha256=readback['bodySha256'], defaultArchiveSha256=defaults,
                controls=dict(openingHalt=halt, officialDividend=dividends))


def verify_candidate(candidate, observed):
    status, provider = prepare_provider(candidate, observed)
    if provider is None:
        return status
    opening = dict(HALT_CONTROL, start=HALT_CONTROL['end'], end=str(provider.THROUGH))
    events = provider.admitted()[0][0].dividends
    summary, account = verified_run(lambda operation, raw: candidate_calculate(provider, operation, raw), opening, events)
    halted, filled = opening_control(account)
    summary.update(haltedOrder=halted, filledTreasuryOrder=filled)
    return dict(status, state='isolated_candidate_calculation_verified', openingControl=summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--v8-control', action='store_true')
    modes.add_argument('--candidate', type=Path)
    parser.add_argument('--as-of', type=instant, default=clock())
    args = parser.parse_args()
    result = verify_v8_control() if args.v8_control else verify_candidate(args.candidate, args.as_of)
    print(work.encode(result).decode())


if __name__ == '__main__':
    main()
