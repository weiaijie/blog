"""Independently reconcile each frozen forward account against its published journal."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
from fractions import Fraction
import json

from forward_milestones import ROOT, WINDOWS, anniversary, prove_milestones, reconcile_milestone, report
from observation_price_inputs import admitted_operation, admitted_prices, published_account_bundle
from etf_research.accounting import money
from etf_research.baselines import RULES, SCENARIOS, SYMBOLS, fill_price
from etf_research.forward import START, prefix_digest
from etf_research.official_history import parse_dayk
from etf_research.policy_events import TZ, instant
from etf_research.publication import inside, read, sha


BENEFITS = ('carryPriceCny', 'tradePriceCny', 'dividendIncomeCny')
COSTS = ('commissionCny', 'sellTaxCny', 'slippageCny')
COST_METRICS = ('commissionsCny', 'taxCny', 'slippageCny')
FIELDS = (*BENEFITS, *COSTS, 'dividendPaidCny')
OPENING_CHECKPOINTS = (
    ('2026-11-05','reports/2026-11-05-long-history/forward_checkpoint.json'),
    ('2026-11-06','reports/2026-11-06-close/forward_checkpoint.json'),
)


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
                   zip(COSTS, COST_METRICS, strict=True))):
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


def audit_period_metrics(rows, found, subject, *, annualized=False):
    nav = [D(row['endingEquityCny']) for row in rows]
    duration = (date.fromisoformat(rows[-1]['day'])-date.fromisoformat(rows[0]['day'])).days
    gain = float((nav[-1]-nav[0])/nav[0])
    drawdown, recovery = anniversary_drawdown(rows,nav)
    rate = at_least4 = at_least5 = None
    if annualized:
        with localcontext() as context:
            context.prec = 40
            rate = float(((nav[-1]/nav[0]).ln()*D('365.25')/duration).exp()-1)
        # Integer powers preserve exact comparisons at the return thresholds.
        wealth = (Fraction(nav[-1])/Fraction(nav[0]))**1461
        at_least4 = wealth>=Fraction('1.04')**(4*duration)
        at_least5 = wealth>=Fraction('1.05')**(4*duration)
    expected = dict(netReturn=gain,maxCloseDrawdown=float(drawdown),netAnnualized=rate)
    if (D(found['initialCny'])!=nav[0] or D(found['endingCny'])!=nav[-1]
            or D(found['netPnlCny'])!=nav[-1]-nav[0]
            or any(not same_rate(found[key], value) for key,value in expected.items())
            or found['atLeast4Pct'] is not at_least4 or found['atLeast5Pct'] is not at_least5):
        raise ValueError(f'{subject} return, drawdown or threshold differs')
    if found['recovery'] != recovery:
        raise ValueError(f'{subject} drawdown recovery differs')
    trades = sum(row['trades'] for row in rows)
    fees = {metric:sum((D(symbol[field]) for row in rows for symbol in row['symbols'].values()),D(0))
            for field,metric in zip(COSTS,COST_METRICS,strict=True)}
    fees['totalCostCny'] = sum(fees.values())
    if trades != found['trades'] or any(value!=D(found[key]) for key,value in fees.items()):
        raise ValueError(f'{subject} trades or costs differ')
    return dict(**expected,calendarDays=duration,atLeast4Pct=at_least4,atLeast5Pct=at_least5,
                recovery=recovery,trades=trades,**{key:str(value) for key,value in fees.items()})


def audit_benchmarks(checked, metrics, subject):
    for name, row in checked.items():
        found = metrics[name]
        strategy, scenario = name.rsplit('_',1)
        if (found['strategy'],found['scenario']) != (strategy,scenario):
            raise ValueError(f'{subject} strategy or fee scenario differs for {name}')
        for key, comparator in (('netReturnVsBond','bond_hold_'),('netReturnVsCash','cash_')):
            difference = row['netReturn']-checked[comparator+scenario]['netReturn']
            if not same_rate(found[key],difference):
                raise ValueError(f'{subject} benchmark differs for {name}')
            row[key] = difference


def audit_progress(accounts, metrics):
    if set(metrics)!=set(accounts):
        raise ValueError('Progress accounts differ from the audited ledger')
    checked = {name:audit_period_metrics(account['days'],metrics[name],f'Progress for {name}')
               for name,account in accounts.items()}
    audit_benchmarks(checked,metrics,'Progress')
    return dict(checkedAccounts=len(checked),accounts=checked)


def audit_anniversaries(accounts, milestones):
    checks = []
    for milestone in milestones:
        months, state = milestone['months'], milestone['state']
        review = dict(months=months,anniversary=milestone['anniversary'],state=state,checkedAccounts=0)
        checks.append(review)
        if state!='complete':
            if milestone.get('accounts') is not None:
                raise ValueError(f'Incomplete anniversary exposes account results at {months} months')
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
            checked[name] = audit_period_metrics(rows,metrics[name],f'Anniversary for {name} at {months} months',
                                                 annualized=months>=12)
        audit_benchmarks(checked,metrics,'Anniversary')
        review.update(endSession=through,publication=milestone['publication'],
                      checkedAccounts=len(checked),accounts=checked)
    return checks


def anniversary_drawdown(rows, nav):
    peak = 0
    worst = D(0)
    worst_peak = trough = None
    for index,equity in enumerate(nav):
        if equity >= nav[peak]:
            peak = index
            continue
        depth = 1-equity/nav[peak]
        if depth > worst:
            worst = depth
            worst_peak, trough = peak,index
    if trough is None:
        return worst,None

    recovery = next((index for index in range(trough+1,len(nav)) if nav[index]>=nav[worst_peak]),None)
    elapsed = len(nav)-1 if recovery is None else recovery
    return worst,dict(peakOn=rows[worst_peak]['day'],troughOn=rows[trough]['day'],
                      recoveredOn=rows[recovery]['day'] if recovery is not None else None,
                      peakToTroughSessions=trough-worst_peak,
                      peakToRecoverySessions=recovery-worst_peak if recovery is not None else None,
                      troughToRecoverySessions=recovery-trough if recovery is not None else None,
                      underwaterCloses=elapsed-worst_peak-int(recovery is not None))


def same_rate(actual, expected):
    if actual is None or expected is None:
        return actual is expected
    return abs(actual-expected)<=1e-12


def audit_opening_history(root, state, data, observed):
    """Bind the audited account prefix to the original marks and earliest verified publication."""
    def check(snapshot, day):
        metrics = report(root,snapshot,observed)
        if (snapshot['as_of']!=day or not reconcile_milestone(state,snapshot)
                or snapshot['admitted_prefix_sha256']!=prefix_digest(data,date.fromisoformat(day))):
            raise ValueError(f'Opening ledger or input prefix differs for {day}')
        return metrics

    opening = []
    for day, name in OPENING_CHECKPOINTS:
        path = inside(root,name)
        original = read(path)
        metrics = check(original,day)
        observed_run = admitted_operation(root,date.fromisoformat(day),observed,first=True)
        early_receipt = None
        if observed_run is not None:
            record,folder = observed_run
            early_receipt = dict(operation=folder.relative_to(root).as_posix(),mode=record['mode'],
                                 completedAt=instant(record['finished_at_utc']).astimezone(TZ).isoformat(),
                                 resultSha256=sha(folder/'result.json'),
                                 hasAccountPointers=bool(record.get('account_before') and record.get('account_after')))
        opening.append(dict(session=day, checkpoint=name, fileSha256=sha(path),
                            checkpointSha256=original['checkpoint_sha256'], valuationSessions=metrics['valuationSessions'],
                            accounts=len(metrics['progress']), trades=sum(row['trades'] for row in metrics['progress'].values()),
                            initialBalancesCny=sorted({row['initialCny'] for row in metrics['progress'].values()}),
                            earliestOperation=early_receipt))

    selected = admitted_operation(root,None,observed,require_account_binding=True,first=True)
    if selected is None:
        raise ValueError('Earliest bound publication is unavailable')
    operation, folder = selected
    pointer, bundle, available, _ = published_account_bundle(root,operation,observed)
    first = read(bundle/'forward_checkpoint.json')
    check(first,pointer['as_of'])
    before = operation['account_before']
    prior_path = inside(root,before['checkpoint'])
    predecessor = read(prior_path)
    check(predecessor,before['as_of'])
    if (first['checkpoint_sha256']!=pointer['checkpoint_sha256']
            or predecessor['checkpoint_sha256']!=before['checkpoint_sha256']
            or before['as_of']>=pointer['as_of']):
        raise ValueError('Earliest bound publication checkpoints do not reconcile')
    return dict(checkpoints=opening, firstBoundPublication=dict(
        session=pointer['as_of'], availableAt=available.astimezone(TZ).isoformat(),
        operation=folder.relative_to(root).as_posix(), operationManifestSha256=sha(folder/'manifest.json'),
        checkpointSha256=first['checkpoint_sha256'], predecessor=before['checkpoint'],
        predecessorSession=before['as_of'], predecessorSha256=predecessor['checkpoint_sha256'],
        predecessorFileSha256=sha(prior_path)))


def audit_forward_accounts(root, observed, *, milestones=None, progress=None):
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
    if milestones is None:
        milestones = prove_milestones(root,state,observed,metrics)['milestones']
    expected_windows = [(months,anniversary(START,months).isoformat()) for months in WINDOWS]
    if [(row['months'],row['anniversary']) for row in milestones] != expected_windows:
        raise ValueError('Anniversary dates differ from the frozen forward account schedule')
    anniversaries = audit_anniversaries(accounts,milestones)
    progress_evidence = audit_progress(accounts,metrics['progress'] if progress is None else progress)
    opening = audit_opening_history(root,state,data,observed)
    return dict(schemaVersion=1, status='verified', asOf=observed.astimezone(TZ).isoformat(),
                through=state['as_of'], valuationSessions=len(days), returnIntervals=len(days)-1,
                verifiedValuations=len(days)*len(accounts), checkpointSha256=state['checkpoint_sha256'],
                simulatedTrades=sum(row['trades'] for row in metrics['progress'].values()),
                fillsOutsideDailyRange=sum(len(row['fillsOutsideDailyRange']) for row in accounts.values()),
                publicationAvailableAt=instant(prices['availableAt']).astimezone(TZ).isoformat(),
                operation=folder.relative_to(root).as_posix(), sourceEvidence=prices['evidence'], accounts=accounts,
                progressEvidence=progress_evidence, anniversaryEvidence=anniversaries, openingEvidence=opening)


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
