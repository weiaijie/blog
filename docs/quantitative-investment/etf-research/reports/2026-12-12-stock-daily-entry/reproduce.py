"""Daily signal dates for a fully funded A-share plan; offline research version 2."""
import argparse
from bisect import bisect_left
from collections import Counter
from datetime import date
from decimal import Decimal as D, ROUND_DOWN
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'scripts'))
import a_share_research as stock
from compare_three_markets import anniversary, metrics


MONTHLY = stock.ROOT / 'reports/2026-12-12-etf-equity-research-sources/results.json'
MONTHLY_HASH = '019e19729da7f466c2bde5fba9f67b435022c2f0a95701ec39c748640ac25188'
METHODS = ('single', 'monthly')
CAPITAL = stock.CAPITAL


def plan(days, method):
    """Anchor the subsequent purchases to the first attempt, including rejected attempts."""
    first = days[1] if len(days) > 1 else None
    if method == 'single':
        return [(first, CAPITAL)]
    if method != 'monthly':
        raise ValueError('Unknown entry policy')
    later_months = [day for previous, day in zip(days[1:], days[2:])
                    if (previous.year, previous.month) != (day.year, day.month)]
    dates = [first, *later_months[:2]]
    dates.extend([None] * (3 - len(dates)))
    part = (CAPITAL / 3).quantize(stock.CENT, rounding=ROUND_DOWN)
    return list(zip(dates, (part, part, CAPITAL - part * 2)))


def replay(days, bars, events, method):
    # All accounts open with cash only and no entitlement to a prior record date.
    owned_events = [e for e in events if e.record_date >= days[0]]
    ledger = stock.Ledger(days, owned_events, cash=CAPITAL, holdings={}, costs=stock.COSTS,
                          lot_size=stock.LOT, instruments={stock.SYMBOL: stock.InstrumentRules(
                              stock.LOT, stock.CENT, False)})
    planned = plan(days, method)
    schedule = dict(planned)
    if (None in schedule or len(schedule) != len(planned)
            or sum(schedule.values()) != CAPITAL):
        raise ValueError('Mature window has a missing or duplicate instalment')
    daily, orders = [], []
    for i, day in enumerate(days):
        ledger.open_session(day)
        if day in schedule:
            orders.append(stock.execute_entry(ledger, bars[day], bars[days[i-1]], schedule[day]))
        ledger.close_session()
        daily.append(dict(date=day, equity=ledger.equity({stock.SYMBOL: bars[day].close})))
    risk = metrics(daily)
    paid = sum((row['amount'] for row in ledger.journal if row['kind'] == 'dividend_paid'), D(0))
    pending = sum(ledger.receivables.values(), D(0))
    fees = {key: sum(D(o[key]) for o in orders) for key in
            ('commissionCny', 'transferFeeCny', 'slippageCny')}
    spent_raw = sum(D(o['rawPrice']) * o['shares'] for o in orders)
    price_pnl = ledger.holdings.get(stock.SYMBOL, 0) * bars[days[-1]].close - spent_raw
    pnl = daily[-1]['equity'] - CAPITAL
    if price_pnl + paid + pending - sum(fees.values()) != pnl:
        raise ValueError('Account ledger and attribution differ')
    return dict(pnlCny=stock.cny(pnl), endingEquityCny=stock.cny(daily[-1]['equity']),
                maxDrawdownPct=stock.pct(risk['max_drawdown']), peak=str(risk['peak']),
                trough=str(risk['trough']), recovery=str(risk['recovery']) if risk['recovery'] else None,
                orders=orders, attribution=dict(pricePnlCny=stock.cny(price_pnl),
                    dividendsCny=stock.cny(paid), pendingDividendCny=stock.cny(pending),
                    commissionCny=stock.cny(fees['commissionCny']),
                    transferFeesCny=stock.cny(fees['transferFeeCny']),
                    slippageCny=stock.cny(fees['slippageCny'])),
                annualizedPct=str(risk['annualized_return'] * 100), profitable=pnl > 0,
                meets4=risk['annualized_return'] >= D('.04')), daily


def through_window(days, bars, events):
    pair = dict(start=str(days[0]), end=str(days[-1]), observations=len(days))
    paths = {}
    for method in METHODS:
        pair[method], daily = replay(days, bars, events, method)
        paths[method] = daily
    pair['monthlyMinusSingleCny'] = stock.cny(D(pair['monthly']['pnlCny']) - D(pair['single']['pnlCny']))
    return pair, paths


def counts(rows):
    if not rows:
        return None
    groups = {}
    for method in METHODS:
        worst = min(rows, key=lambda r: D(r[method]['pnlCny']))
        reasons = Counter(o['reason'] for r in rows for o in r[method]['orders'])
        groups[method] = dict(profitable=sum(r[method]['profitable'] for r in rows),
                              meets4=sum(r[method]['meets4'] for r in rows),
                              orderReasons=dict(reasons), worstStart=worst['start'],
                              worstEnd=worst['end'], worstPnlCny=worst[method]['pnlCny'])
    diffs = [D(r['monthlyMinusSingleCny']) for r in rows]
    extremes = {}
    for name, index in [('min', diffs.index(min(diffs))), ('max', diffs.index(max(diffs)))]:
        row = rows[index]
        extremes[name] = dict(start=row['start'], end=row['end'], monthlyMinusSingleCny=row['monthlyMinusSingleCny'])
    return dict(byMethod=groups, singleAhead=sum(n < 0 for n in diffs),
                monthlyAhead=sum(n > 0 for n in diffs), ties=diffs.count(0), extremes=extremes)


def latest_monthly_regression(rows):
    data = MONTHLY.read_bytes()
    if hashlib.sha256(data).hexdigest() != MONTHLY_HASH:
        raise ValueError('The independently sealed monthly-start results changed')
    controls = json.loads(data)['changjiangMonthlyStarts']['byYears']['1']['windows']
    by_start = {r['start']: r for r in rows}
    for control in controls:
        if by_start[control['start']] != control:
            raise ValueError(f'Monthly-start regression: {control["start"]}')
    return len(controls)


def first_attempt_groups(rows):
    groups = {}
    for label, filled in [('filled', True), ('blocked', False)]:
        matching = [r for r in rows if bool(r['single']['orders'][0]['shares']) == filled]
        if any(bool(r['monthly']['orders'][0]['shares']) != filled for r in matching):
            raise ValueError('The two policies disagree on first-attempt eligibility')
        groups[label] = dict(count=len(matching), comparisons=counts(matching))
    return groups


def build():
    days, bars, quote_ready, calendar = stock.verified_quotes()
    events, _, notices = stock.verified_dividends()
    windows, summary = {}, {}
    candidates = {}
    for i, day in enumerate(days):
        for method in METHODS:
            planned = plan(days[i:], method)
            dates = [d for d, _ in planned if d is not None]
            if dates != sorted(set(dates)) or sum(budget for _, budget in planned) != CAPITAL:
                raise ValueError(f'Incomplete budget or date collision: {day}')
        candidates[str(day)] = [str(d) if d else None for d, _ in plan(days[i:], 'monthly')]
    for years in (1, 2):
        rows = []
        disjoint = []
        for i, day in enumerate(days):
            end_i = bisect_left(days, anniversary(day, years))
            if end_i >= len(days):
                continue
            pair, _ = through_window(days[i:end_i + 1], bars, events)
            rows.append(pair)
            if not disjoint or pair['start'] > disjoint[-1]['end']:
                disjoint.append(pair)
        windows[str(years)] = rows
        summary[str(years)] = dict(eligible=len(days), matured=len(rows), notMatured=len(days)-len(rows),
                                   comparisons=counts(rows),
                                   byFirstExecution=first_attempt_groups(rows) if rows else None,
                                   disjointStarts=[r['start'] for r in disjoint],
                                   disjointComparisons=counts(disjoint))
    n_controls = latest_monthly_regression(windows['1'])
    return dict(version='600900-daily-entry-v2', initialCapitalCny=stock.cny(CAPITAL),
                monthlyBudgetsCny=[stock.cny(budget) for _, budget in plan(days, 'monthly')],
                through=str(days[-1]), first=str(days[0]), sessionCount=len(days),
                quoteReadyAt=quote_ready.isoformat(), dividendReadyAt=notices['checkedAt'],
                calendarSha256=calendar, quoteSeal=stock.PRICE_SEAL, dividendSeal=stock.NOTICE_SEAL,
                monthlyControlSha256=MONTHLY_HASH, identicalMonthlyStarts=n_controls,
                horizonYears=summary), dict(plannedMonthlyAttempts=candidates, windows=windows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--check', action='store_true')
    options.add_argument('--start', type=date.fromisoformat, help='inspect one start from the admitted sessions')
    parser.add_argument('--years', type=int, choices=(1, 2), default=1)
    parser.add_argument('--daily', action='store_true', help='include per-session closing equity for a selected start')
    args = parser.parse_args()
    if args.daily and not args.start:
        parser.error('--daily requires --start')
    if args.start:
        days, bars, _, _ = stock.verified_quotes()
        if args.start not in days:
            parser.error('signal date is not in the admitted trading calendar')
        i = days.index(args.start)
        end_i = bisect_left(days, anniversary(args.start, args.years))
        if end_i == len(days):
            answer = dict(start=str(args.start), years=args.years, status='not_matured', result=None)
        else:
            answer, paths = through_window(days[i:end_i + 1], bars, stock.verified_dividends()[0])
            if args.daily:
                answer['closingEquityCny'] = {m: [[str(r['date']), stock.cny(r['equity'])] for r in rows]
                                              for m, rows in paths.items()}
        print(json.dumps(answer, ensure_ascii=True))
        return
    summary, results = build()
    for name, content in [('summary.json', summary), ('windows.json', results)]:
        body = (json.dumps(content, ensure_ascii=False, indent=2) + '\n').encode()
        path = HERE / name
        if args.check:
            if path.read_bytes() != body:
                raise ValueError('Archived result differs: ' + name)
        else:
            with path.open('xb') as out:
                out.write(body)
    print('Verified all daily starts and monthly-start regression' if args.check else 'Saved daily-start results')


if __name__ == '__main__':
    main()
