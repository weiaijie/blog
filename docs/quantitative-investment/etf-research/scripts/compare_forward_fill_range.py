"""Use Backtrader to stress the frozen forward accounts with a post-close fill bound."""
import argparse
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal as D
import json

import backtrader as bt

from audit_forward_ledger import published_forward_inputs
from forward_milestones import ROOT
from etf_research.backtrader_adapter import replay_targets
from etf_research.baselines import SCENARIOS, STRATEGIES, SYMBOLS, trend_weights
from etf_research.forward import encode
from etf_research.official_history import parse_dayk
from etf_research.policy_events import TZ, instant


MONEY_TOLERANCE = D('0.0000001')
NUMERIC_JOURNAL = {'raw_price', 'fill_price', 'commission', 'tax', 'notional', 'amount'}


def scheduled_weights(full_data, days, strategy):
    weights, monthly = STRATEGIES[strategy]
    schedule = {}
    for index, (previous, day) in enumerate(zip(days, days[1:])):
        if index == 0 or monthly and previous.month != day.month:
            chosen = trend_weights(full_data, day) if strategy == 'trend_120' else weights
            if chosen is None:
                raise ValueError('Missing verified trend warmup before the order')
            schedule[day] = previous, chosen
    return schedule


def verify_frozen(portfolio, executed):
    """Use exact orders and fills, and tolerate native floating cash representation."""
    normalized = json.loads(encode(executed))
    if normalized['decisions'] != portfolio['decisions']:
        raise ValueError('Independently sized baseline targets differ from the frozen orders')
    old_journal, new_journal = portfolio['journal'], normalized['journal']
    max_delta = D(0)
    for old, new in zip(old_journal, new_journal, strict=True):
        if old.keys() != new.keys() or any(
                (D(old[key]) != D(new[key]) if key in NUMERIC_JOURNAL else old[key] != new[key]) for key in old):
            raise ValueError('Native baseline fill or journal differs from the frozen account')
    for old, new in zip(portfolio['daily'], normalized['daily'], strict=True):
        if old.keys() != new.keys() or any(new[key] != old[key] for key in ('date', 'units_510300', 'units_511010')):
            raise ValueError('Native baseline dates or positions differ from the frozen account')
        delta = max(abs(D(new[key]) - D(old[key])) for key in ('equity','cash','available_cash','receivables'))
        if delta > MONEY_TOLERANCE:
            raise ValueError('Native baseline cash or equity differs from the frozen account')
        max_delta = max(max_delta,delta)
    return max_delta


def summarize(book):
    money = [D(row['equity']).quantize(D('.00000001')) for row in book['daily']]
    peak, drawdown = money[0], D(0)
    for equity in money:
        peak = max(equity, peak)
        drawdown = max(drawdown, 1-equity/peak)
    trades = [trade for trade in book['journal'] if trade['kind']=='trade']
    cost = sum((D(row['commission'])+D(row['tax'])+abs(D(row['fill_price'])-D(row['raw_price']))*row['units']
                for row in trades), D(0))
    return dict(endingEquityCny=str(money[-1]), netPnlCny=str(money[-1]-money[0]),
                drawdown=str(drawdown), tradeCount=len(trades), costsCny=str(cost),
                endingUnits={s:book['daily'][-1]['units_'+s] for s in SYMBOLS})


def account_comparison(data, portfolio, schedule):
    costs = SCENARIOS[portfolio['summary']['scenario']]
    parameters = dict(target_weights=schedule, initial=D(portfolio['summary']['initial_cash']),
                      rate=costs.commission_rate, minimum=costs.minimum_commission, bps=costs.slippage_bps,
                      sell_tax=costs.sell_tax_rate)
    comparable = replay_targets(data, {}, **parameters)
    max_delta = verify_frozen(portfolio, comparable)
    restricted = replay_targets(data, {}, reject_outside_daily_range=True, **parameters)
    old_stats, revised = summarize(portfolio), summarize(restricted)
    paired = []
    for old, new in zip(portfolio['daily'], restricted['daily'], strict=True):
        if old['date'] != str(new['date']):
            raise ValueError('Range sensitivity dates differ from the frozen account')
        start, changed = D(old['equity']), new['equity'].quantize(D('.00000001'))
        paired.append(dict(day=old['date'], frozenEquityCny=str(start), rangeCheckedEquityCny=str(changed),
                           differenceCny=str(changed-start), frozenCashCny=old['cash'],
                           rangeCheckedCashCny=str(new['cash'].quantize(D('.00000001'))),
                           frozenUnits={s:old['units_'+s] for s in SYMBOLS},
                           rangeCheckedUnits={s:new['units_'+s] for s in SYMBOLS}))
    blocked = [item for item in restricted['decisions'] if item['reason']=='modeled_fill_outside_daily_range']
    return dict(baselineMaxMoneyDeltaCny=str(max_delta), frozen=old_stats, rejectedOutOfRange=revised,
                endingEquityDifferenceCny=paired[-1]['differenceCny'], blockedOrders=blocked,
                frozenDecisions=portfolio['decisions'], rangeCheckedDecisions=restricted['decisions'], days=paired)


def compare(root, observed):
    published = published_forward_inputs(root, observed)
    if published is None:
        return dict(status='no_verified_publication', asOf=observed.astimezone(TZ).isoformat())
    state, _, admitted, days, _ = published
    full = admitted['data']
    for symbol in SYMBOLS:
        exchange = parse_dayk((admitted['official']/f'sse_dayk_{symbol}.body').read_text(),symbol)
        for day in days:
            if exchange.get(day) != {key:getattr(full.bars[symbol][day],key) for key in ('open','high','low','close')}:
                raise ValueError(f'Unverified exchange price range for {symbol} on {day}')
    data = replace(full, sessions=tuple(days),
                   dividends=tuple(event for event in full.dividends if days[0]<=event.record_date<=days[-1]))
    schedules = {strategy:scheduled_weights(full, days, strategy) for strategy in STRATEGIES}
    accounts = {}
    for account, portfolio in state['portfolios'].items():
        try:
            accounts[account] = account_comparison(data, portfolio, schedules[portfolio['summary']['strategy']])
        except ValueError as error:
            raise ValueError(f'{account}: {error}') from error
    return dict(schemaVersion=1, status='verified_post_close_sensitivity', asOf=observed.astimezone(TZ).isoformat(),
                through=state['as_of'], anchorOn=str(days[0]), valuationSessions=len(days),
                checkpointSha256=state['checkpoint_sha256'], backtraderVersion=bt.__version__,
                parityToleranceCny=str(MONEY_TOLERANCE), quoteSource=admitted['evidence'],
                blockedOrders=sum(len(account['blockedOrders']) for account in accounts.values()), accounts=accounts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', type=instant)
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    if args.as_of and args.as_of > now:
        parser.error('Publication cutoff cannot be in the future')
    print(encode(compare(ROOT,args.as_of or now)))


if __name__ == '__main__':
    main()
