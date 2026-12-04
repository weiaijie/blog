"""Independently reconcile each frozen forward account against its published journal."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
from fractions import Fraction
import json

from forward_milestones import ROOT, prove_milestones, report
from observation_price_inputs import admitted_operation, admitted_prices, published_account_bundle
from etf_research.accounting import money
from etf_research.baselines import RULES, SCENARIOS, SYMBOLS, fill_price
from etf_research.forward import START, prefix_digest
from etf_research.official_history import parse_dayk
from etf_research.policy_events import TZ, instant
from etf_research.publication import read


BENEFITS = ('carryPriceCny', 'tradePriceCny', 'dividendIncomeCny')
COSTS = ('commissionCny', 'sellTaxCny', 'slippageCny')
FIELDS = (*BENEFITS, *COSTS, 'dividendPaidCny')


def dividend_expectations(data, days, holdings):
    """Derive entitlement and payment entries from the verified distribution events."""
    journal, locked = defaultdict(Counter), defaultdict(lambda: D(0))
    for event in data.dividends:
        if not days[0] <= event.record_date <= days[-1]:
            continue
        units = holdings[event.record_date][event.symbol]
        amount = units * event.per_share
        journal[event.record_date]['record_entitlement',event.symbol,units] += 1
        if event.ex_date <= days[-1]:
            if event.ex_date not in holdings:
                raise ValueError('Missing verified ex-date in account sessions')
            journal[event.ex_date]['dividend_receivable',event.symbol,amount] += 1
        pay = bisect_left(days, event.pay_date)
        if pay < len(days):
            journal[days[pay]]['dividend_paid',event.symbol,amount] += 1
            if days[pay] == event.pay_date:
                locked[days[pay]] += amount
    return journal, locked


def trade_cashflow(entry, day, bar, costs, out):
    symbol, side, units = entry['symbol'], entry['side'], entry['units']
    raw, fill, notional, commission, tax = (money(entry[key], positive=key in ('raw_price','fill_price'))
                                           for key in ('raw_price','fill_price','notional','commission','tax'))
    cent = D('.01')
    if (side not in ('buy','sell') or type(units) is not int or units <= 0 or units % RULES[symbol].lot_size
            or date.fromisoformat(entry['signal_date']) >= day or raw != bar.open
            or fill != fill_price(raw, side, costs)
            or notional != units * fill
            or commission != max(costs.minimum_commission, notional * costs.commission_rate).quantize(
                cent, rounding=ROUND_HALF_UP)
            or tax != ((notional * costs.sell_tax_rate).quantize(cent, rounding=ROUND_HALF_UP)
                       if side == 'sell' else D(0))):
        raise ValueError(f'Trade amount, price or fees do not reconcile for {symbol} on {day}')
    delta = units if side == 'buy' else -units
    out['tradePriceCny'] += delta * (bar.close - raw)
    out['commissionCny'] += commission
    out['sellTaxCny'] += tax
    out['slippageCny'] += delta * (fill - raw)
    outside = None
    if not bar.low <= fill <= bar.high:
        outside = dict(day=str(day), symbol=symbol, side=side, units=units, rawOpenCny=str(raw),
                       modeledFillCny=str(fill), dayLowCny=str(bar.low), dayHighCny=str(bar.high),
                       rangeExcessCny=str(units * max(bar.low-fill, fill-bar.high)))
    return delta, -(delta * fill + commission + tax), outside


def net(values):
    return sum(values[key] for key in BENEFITS) - sum(values[key] for key in COSTS)


def wire(values):
    return {**{key: str(values[key]) for key in FIELDS}, 'netPnlCny': str(net(values))}


def reconcile_account(data, days, portfolio, metrics):
    summary = portfolio['summary']
    costs = SCENARIOS[summary['scenario']]
    initial = money(summary['initial_cash'], positive=True)
    cash, prior_equity, receivable = initial, initial, D(0)
    holdings = dict.fromkeys(SYMBOLS, 0)
    previous_closes = {symbol: data.bars[symbol][days[0]].close for symbol in SYMBOLS}
    journal = defaultdict(list)
    for entry in portfolio['journal']:
        journal[date.fromisoformat(entry['day'])].append(entry)
    expected, locked = dividend_expectations(data, days,
        {day: {s: row['units_'+s] for s in SYMBOLS} for day, row in zip(days, portfolio['daily'], strict=True)})
    totals = {symbol: Counter() for symbol in SYMBOLS}
    rows, outside_range = [], []

    for day, row in zip(days, portfolio['daily'], strict=True):
        previous_holdings = holdings.copy()
        by_symbol = {symbol: Counter() for symbol in SYMBOLS}
        events = Counter()
        closes = {symbol: data.bars[symbol][day].close for symbol in SYMBOLS}
        for symbol in SYMBOLS:
            by_symbol[symbol]['carryPriceCny'] = holdings[symbol] * (closes[symbol] - previous_closes[symbol])
        trade_count = 0
        for entry in journal[day]:
            symbol, kind = entry['symbol'], entry['kind']
            item = by_symbol[symbol]
            if kind == 'trade':
                if day == days[0]:
                    raise ValueError('Forward account traded on the observation anchor')
                delta, cashflow, outside = trade_cashflow(entry, day, data.bars[symbol][day], costs, item)
                if outside is not None:
                    outside_range.append(outside)
                trade_count += 1
                holdings[symbol] += delta
                cash += cashflow
                if holdings[symbol] < 0 or cash < locked[day]:
                    raise ValueError('Trade used short holdings or unavailable cash')
            elif kind == 'record_entitlement':
                events[kind,symbol,entry['units']] += 1
            elif kind in ('dividend_receivable','dividend_paid'):
                dividend = money(entry['amount'])
                events[kind,symbol,dividend] += 1
                if kind == 'dividend_receivable':
                    receivable += dividend
                    item['dividendIncomeCny'] += dividend
                else:
                    receivable -= dividend
                    cash += dividend
                    item['dividendPaidCny'] += dividend
            else:
                raise ValueError(f'Unsupported forward journal entry: {kind}')
        if events != expected[day]:
            raise ValueError(f'Official dividend journal mismatch on {day}')
        equity = cash + receivable + sum(holdings[s] * closes[s] for s in SYMBOLS)
        daily_pnl = sum(net(item) for item in by_symbol.values())
        closing = dict(equity=equity, cash=cash, available_cash=cash-locked[day], receivables=receivable)
        if (any(row['units_'+s] != holdings[s] for s in SYMBOLS)
                or any(money(row[key]) != value for key, value in closing.items())
                or equity-prior_equity != daily_pnl):
            raise ValueError(f'Cash, positions or daily P/L do not reconcile on {day}')
        for symbol, item in by_symbol.items():
            totals[symbol].update(item)
        rows.append(dict(day=str(day), startingEquityCny=str(prior_equity), endingEquityCny=str(equity),
                         netPnlCny=str(daily_pnl), cumulativePnlCny=str(equity-initial), trades=trade_count,
                         cashCny=str(cash), availableCashCny=str(cash-locked[day]), receivablesCny=str(receivable),
                         symbols={s:dict(**wire(by_symbol[s]), closeCny=str(closes[s]),
                                         startingUnits=previous_holdings[s], endingUnits=holdings[s])
                                  for s in SYMBOLS}))
        previous_closes, prior_equity = closes, equity
    combined = Counter()
    for item in totals.values():
        combined.update(item)
    if (net(combined) != D(metrics['netPnlCny']) or sum(row['trades'] for row in rows) != metrics['trades']
            or any(combined[key] != D(metrics[expected_key]) for key, expected_key in
                   zip(COSTS, ('commissionsCny','taxCny','slippageCny'), strict=True))):
        raise ValueError('Forward P/L or fees do not reconcile with the published account totals')
    return dict(totals=wire(combined), symbols={s:wire(totals[s]) for s in SYMBOLS}, days=rows,
                fillsOutsideDailyRange=outside_range)


def published_forward_inputs(root, observed):
    selected = admitted_operation(root, None, observed, require_account_binding=True)
    if selected is None:
        return None
    operation, folder = selected
    pointer, bundle, available, _ = published_account_bundle(root, operation, observed)
    state = read(bundle/'forward_checkpoint.json')
    if state['checkpoint_sha256'] != pointer['checkpoint_sha256'] or state['as_of'] != pointer['as_of']:
        raise ValueError('Forward account publication and checkpoint differ')
    metrics = report(root, state, observed)
    last = date.fromisoformat(state['as_of'])
    prices = admitted_prices(root, last, available)
    if prices is None or instant(prices['availableAt']) != available:
        raise ValueError('Missing matched price publication for the forward checkpoint')
    data = prices['data']
    if prefix_digest(data, last) != state['admitted_prefix_sha256']:
        raise ValueError('Price and dividend prefix does not match the forward checkpoint')
    days = [day for day in data.sessions if START <= day <= last]
    if len(days) != metrics['valuationSessions']:
        raise ValueError('Forward journal and verified price dates differ')
    return state, metrics, prices, days, folder


def audit_anniversaries(accounts, milestones):
    checks = []
    for milestone in milestones:
        months, state = milestone['months'], milestone['state']
        review = dict(months=months,anniversary=milestone['anniversary'],state=state,checkedAccounts=0)
        checks.append(review)
        if state!='complete':
            continue
        through = milestone['endSession']
        metrics = milestone['accounts']
        if set(metrics)!=set(accounts):
            raise ValueError('Anniversary accounts differ from the audited ledger')
        checked = {}
        count = milestone['valuationSessions']
        for name, account in accounts.items():
            rows = account['days'][:count]
            if (len(rows)!=count or count<2 or rows[-1]['day']!=through or through<milestone['anniversary']
                    or rows[-2]['day']>=milestone['anniversary']):
                raise ValueError('Anniversary valuation does not end on the first eligible close')
            nav = [D(row['endingEquityCny']) for row in rows]
            duration = (date.fromisoformat(through)-date.fromisoformat(rows[0]['day'])).days
            gain = float((nav[-1]-nav[0])/nav[0])
            peak, drawdown = nav[0], D(0)
            for equity in nav:
                peak = max(peak,equity)
                drawdown = max(drawdown,(peak-equity)/peak)
            annualized = at_least4 = at_least5 = None
            if months>=12:
                with localcontext() as context:
                    context.prec = 40
                    annualized = float(((nav[-1]/nav[0]).ln()*D('365.25')/duration).exp()-1)
                # Raise both sides to integer powers to compare against the targets exactly.
                wealth = (Fraction(nav[-1])/Fraction(nav[0]))**1461
                at_least4 = wealth>=Fraction('1.04')**(4*duration)
                at_least5 = wealth>=Fraction('1.05')**(4*duration)
            found = metrics[name]
            expected = dict(netReturn=gain,maxCloseDrawdown=float(drawdown),netAnnualized=annualized)
            if (D(found['initialCny'])!=nav[0] or D(found['endingCny'])!=nav[-1]
                    or D(found['netPnlCny'])!=nav[-1]-nav[0]
                    or any(not same_rate(found[key],value) for key,value in expected.items())
                    or found['atLeast4Pct'] is not at_least4 or found['atLeast5Pct'] is not at_least5):
                raise ValueError(f'Anniversary return, drawdown or threshold differs for {name} at {months} months')
            checked[name] = dict(**expected,calendarDays=duration,atLeast4Pct=at_least4,atLeast5Pct=at_least5)
        for name, row in checked.items():
            found = metrics[name]
            scenario = found['scenario']
            for key, comparator in (('netReturnVsBond','bond_hold_'),('netReturnVsCash','cash_')):
                difference = row['netReturn']-checked[comparator+scenario]['netReturn']
                if not same_rate(found[key],difference):
                    raise ValueError(f'Anniversary benchmark differs for {name} at {months} months')
        review.update(endSession=through,publication=milestone['publication'],
                      checkedAccounts=len(checked),accounts=checked)
    return checks


def same_rate(actual, expected):
    if actual is None or expected is None:
        return actual is expected
    return abs(actual-expected)<=1e-12


def audit_forward_accounts(root, observed):
    selected = published_forward_inputs(root, observed)
    if selected is None:
        return dict(status='no_verified_publication', asOf=observed.astimezone(TZ).isoformat())
    state, metrics, prices, days, folder = selected
    data = prices['data']
    reported_trade_days = {symbol:set() for symbol in SYMBOLS}
    for portfolio in state['portfolios'].values():
        for trade in portfolio['journal']:
            if trade['kind'] == 'trade':
                reported_trade_days[trade['symbol']].add(date.fromisoformat(trade['day']))
    for symbol, trade_days in reported_trade_days.items():
        exchange = parse_dayk((prices['official']/f'sse_dayk_{symbol}.body').read_text(), symbol)
        for day in trade_days:
            market = data.bars[symbol][day]
            if exchange.get(day) != {key:getattr(market,key) for key in ('open','high','low','close')}:
                raise ValueError(f'Sealed trade OHLC differs from the exchange for {symbol} on {day}')
    accounts = {}
    for key, portfolio in state['portfolios'].items():
        try:
            accounts[key] = reconcile_account(data, days, portfolio, metrics['progress'][key])
        except ValueError as error:
            raise ValueError(f'{key}: {error}') from error
    milestones = prove_milestones(root,state,observed,metrics)['milestones']
    anniversaries = audit_anniversaries(accounts,milestones)
    return dict(schemaVersion=1, status='verified', asOf=observed.astimezone(TZ).isoformat(),
                through=state['as_of'], valuationSessions=len(days), returnIntervals=len(days)-1,
                verifiedValuations=len(days)*len(accounts), checkpointSha256=state['checkpoint_sha256'],
                simulatedTrades=sum(row['trades'] for row in metrics['progress'].values()),
                fillsOutsideDailyRange=sum(len(row['fillsOutsideDailyRange']) for row in accounts.values()),
                publicationAvailableAt=instant(prices['availableAt']).astimezone(TZ).isoformat(),
                operation=folder.relative_to(root).as_posix(), sourceEvidence=prices['evidence'], accounts=accounts,
                anniversaryEvidence=anniversaries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', type=instant)
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    if args.as_of and args.as_of > now:
        parser.error('Publication cutoff cannot be in the future')
    print(json.dumps(audit_forward_accounts(ROOT, args.as_of or now), ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
