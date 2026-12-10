"""Verify the fixed entry/hold experiment against admitted data, legacy replays and cash restarts."""
import argparse
from bisect import bisect_left
from calendar import monthrange
from collections import defaultdict
from dataclasses import replace
from datetime import date
from decimal import Decimal as D
import hashlib
import json
from math import isclose
from pathlib import Path
from statistics import variance
from unittest.mock import patch

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

import entry_hold_engine as engine
from model_replay import replay
import nov27_market_data
from overlay_attribution import cumulative_ledger
from research_profile import NOV27, using

STOCK, BOND = '510300', '511010'
PARAMS = dict(start='2022-03-30', end='2026-11-27', capital='100000', fees='base')
LEGACY = {'bonds': 'allocation', 'balanced': 'allocation', 'base': 'multifactor_v1',
          'volume_daily': 'multifactor_volume_v1', 'kdj_daily': 'multifactor_kdj_v1'}
ENTRY = ('volume_entry', 'rise_entry', 'both_entry', 'kdj_entry')
MODELS = (*LEGACY, *ENTRY)


def check(condition, label):
    if not condition:
        raise ValueError(label)


def independent_signals(ctx, base, bars, volumes):
    """Rebuild total returns and K/D recursively without the strategy's indicator functions."""
    dividend = defaultdict(D)
    for event in base.dividends:
        if event.announcement_date <= event.ex_date:
            dividend[event.symbol, event.ex_date] += event.per_share
    stock, bond, lows, highs, returns, sizes = [], [], [], [], [], []
    k = d = D(50)
    output = {}
    for i, day in enumerate(base.sessions):
        for symbol, levels in ((STOCK, stock), (BOND, bond)):
            bar = bars[symbol][day]
            growth = (bar.close + dividend[symbol, day]) / bars[symbol][base.sessions[i-1]].close if i else D(1)
            levels.append(levels[-1] * growth if i else D(1))
            if symbol == STOCK:
                returns.append(growth - 1)
                lows.append(bar.low * stock[-1] / bar.close)
                highs.append(bar.high * stock[-1] / bar.close)
        sizes.append(volumes[STOCK][day])
        if i >= 8:
            low, high = min(lows[-9:]), max(highs[-9:])
            rsv = 100 * (stock[-1] - low) / (high - low) if high > low else D(50)
            k = (2*k + rsv) / 3
            d = (2*d + k) / 3
        if day < ctx.days[0]:
            continue
        trend = 120 * stock[-1] / sum(stock[-120:]) - 1
        relative = stock[-1] / stock[-61] - bond[-1] / bond[-61]
        volatility = (variance(returns[-20:]) * 252).sqrt()
        ratio = D(sizes[-1] * 20) / sum(sizes[-21:-1])
        votes = sum((trend > 0, relative > 0, volatility < D('0.25')))
        values = {'trend120': trend, 'relative60': relative, 'vol20': volatility,
                  'volumeRatio': ratio, 'return': returns[-1], 'k': k, 'd': d}
        for key, expected in values.items():
            check(isclose(ctx.signals[day][key], expected, rel_tol=0, abs_tol=1e-10),
                  f'{day} {key} differs from independent calculation')
        check(ctx.signals[day]['votes'] == votes, f'{day} vote count')
        up = returns[-1] > 0
        output[day] = (votes, {'volume_entry': ratio > 1, 'rise_entry': up,
                              'volume_daily': ratio > 1 and up, 'both_entry': ratio > 1 and up,
                              'kdj_daily': k > d, 'kdj_entry': k > d})
    check(tuple(output) == ctx.days, 'Incomplete session calendar')
    return output


def verify_account(model, days, signals, bars, events, book):
    daily, orders, decisions = book
    first = daily[0]
    check(tuple(row['date'] for row in daily) == days and set(decisions) == set(days),
          f'{model} account dates')
    check(first['available_cash'] == first['cash'] == first['equity'] == D(PARAMS['capital'])
          and not (first['receivables'] or first['units_'+STOCK] or first['units_'+BOND]),
          f'{model} carried positions into {days[0]}')
    cumulative_ledger(daily, orders, bars, events)
    expected_orders = []
    previous = None
    for i, row in enumerate(daily):
        day = row['date']
        votes, gates = signals[day]
        holding = row['units_'+STOCK] > 0
        gate = gates.get(model)
        qualified = votes >= 2 and (gate is None or gate or (model in ENTRY and holding))
        balanced = {'bonds': False, 'balanced': True}.get(model, qualified)
        transition = 'initial' if previous is None else 'switch' if previous != balanced else 'hold'
        choice = decisions[day]
        check((choice['regime'], choice['holding'], choice['passed'], choice['transition']) ==
              ('balanced' if balanced else 'bonds', holding, gate, transition), f'{model} {day} decision')
        previous = balanced
        if transition == 'hold' or i == len(days) - 1:
            continue
        weights = (D('.5'), D('.5')) if balanced else (0, 1)
        requests = []
        for symbol, weight in zip((STOCK, BOND), weights):
            units = int(row['equity'] * weight // (100 * bars[symbol][day].close)) * 100
            delta = units - row['units_'+symbol]
            if delta:
                requests.append((day, days[i+1], symbol, 'buy' if delta > 0 else 'sell', units, abs(delta)))
        expected_orders.extend(sorted(requests, key=lambda order: order[3] == 'buy'))
    actual = [(o['signal'], o['day'], o['symbol'], o['side'], o['target'], o['requested']) for o in orders]
    check(actual == expected_orders, f'{model} {days[0]} next-open order mismatch')


def verify_legacy(model, book, params):
    daily, orders, _ = book
    settings = dict(params, weights='0,0,0,1' if model == 'bonds' else '1,0,0,1',
                    model=LEGACY[model], step='all',
                    rebalance='hold' if model in ('bonds', 'balanced') else 'signal')
    with using(NOV27):
        frames = replay(settings)['frames']
    for row, frame in zip(daily, frames, strict=True):
        check((row['date'], row['equity'], row['cash'], row['available_cash'], row['receivables'],
               row['units_'+STOCK], row['units_'+BOND]) ==
              (frame['date'], frame['equity'], frame['cash'], frame['availableCash'], frame['receivables'],
               frame['holdings'].get(STOCK, 0), frame['holdings'][BOND]), f"{model} {row['date']} legacy balance")
    keys = ('signal', 'symbol', 'side', 'target', 'requested', 'filled', 'fee', 'reason')
    old = [(f['date'], o['price'], *(o[k] for k in keys)) for f in frames for o in f['orders']]
    new = [(o['day'], o['modeled_price'] if o['filled'] else None, *(o[k] for k in keys)) for o in orders]
    check(old == new, f'{model} legacy orders')
    if model == 'volume_daily' and params['fees'] == 'base':
        blocked = [o for o in orders if o['day'] == date(2026, 1, 19) and o['symbol'] == STOCK]
        check(len(blocked) == 1 and blocked[0]['reason'] == 'known_ex_dividend_day'
              and blocked[0]['side'] == 'sell' and blocked[0]['requested'] == 10000
              and blocked[0]['filled'] == 0, 'Ex-day rejection missing')


def verify_totals(model, book, totals):
    daily, orders, _ = book
    held = [row['units_'+STOCK] > 0 for row in daily]
    exits = [i for i in range(1, len(held)) if held[i-1] and not held[i]]
    peak = D(0)
    worst = D(0)
    for row in daily:
        peak = max(peak, row['equity'])
        worst = min(worst, row['equity'] / peak - 1)
    expected = dict(pnl=daily[-1]['equity'] - daily[0]['equity'], maxDrawdown=worst,
                    commission=sum(o['fee'] for o in orders),
                    slippage=sum(o['filled'] * abs(o['modeled_price']-o['open']) for o in orders),
                    stockHoldingDays=sum(held), trades=sum(o['filled'] > 0 for o in orders),
                    observations=len(held), exits=len(exits),
                    quickReentries=sum(any(held[i+1:i+6]) for i in exits))
    for key, value in expected.items():
        check(D(totals[key]) == value, f'{model} {key} mismatch')


def verify_windows(ctx, entries, periods, signals, bars, events):
    lookup = {(row['years'], row['start']): row for row in entries}
    check(len(lookup) == len(entries), 'Duplicate entry windows')
    checked = sampled = 0
    for years in (1, 2):
        windows = []
        for i, start in enumerate(ctx.days):
            year = start.year + years
            target = date(year, start.month, min(start.day, monthrange(year, start.month)[1]))
            j = bisect_left(ctx.days, target)
            if j == len(ctx.days):
                break
            row = lookup[years, str(start)]
            check(row['end'] == str(ctx.days[j]) and set(row['equity']) == set(MODELS),
                  f'{start} {years}y maturity')
            threshold = ctx.initial * D('1.04') ** (D((ctx.days[j] - start).days) / D('365.25'))
            windows.append((i, j, row, threshold))
        checked += len(windows)
        for model in MODELS:
            balances = [D(row['equity'][model]) for _, _, row, _ in windows]
            lowest = balances.index(min(balances))
            worst = windows[lowest][2]
            expected = dict(count=len(windows), profitable=sum(x > ctx.initial for x in balances),
                            losing=sum(x < ctx.initial for x in balances), flat=balances.count(ctx.initial),
                            reached=sum(x >= w[3] for x, w in zip(balances, windows)),
                            worstStart=worst['start'], worstEnd=worst['end'])
            stats = periods[str(years)][model]
            check(all(stats[key] == v for key, v in expected.items())
                  and D(str(stats['worstPnl'])) == balances[lowest] - ctx.initial, f'{model} {years}y stats')
            for idx in sorted({0, len(windows)//2, len(windows)-1, lowest}):
                i, j, _, _ = windows[idx]
                dates = ctx.days[i:j+1]
                book = engine.run(ctx, model, days=dates)
                verify_account(model, dates, signals, bars, events, book)
                check(book[0][-1]['equity'] == balances[idx], f'{model} {dates[0]} terminal balance')
                sampled += 1
    check(checked == len(entries), 'Unexpected windows')
    return checked * len(MODELS), sampled


def clipped_context(inputs, volumes, cutoff, params):
    """Remove later quotes, volume and late announcements before recalculating the indicators."""
    base, calendar, bars, halts = inputs

    def clipped(rows):
        return {key: {day: v for day, v in values.items() if day <= cutoff} for key, values in rows.items()}

    known = replace(base, bars=clipped(base.bars), sessions=tuple(d for d in base.sessions if d <= cutoff),
                    dividends=tuple(e for e in base.dividends if e.announcement_date <= cutoff))
    market = (known, tuple(d for d in calendar if d <= cutoff), clipped(bars),
              {(d, s) for d, s in halts if d <= cutoff})
    with patch('interactive_backtest.inputs', return_value=market), \
            patch('technical_factors.volume_inputs', return_value=(clipped(volumes), {})):
        return engine.prepare(**dict(params, end=str(cutoff)))


def verify(report):
    source = report.read_bytes()
    raw_entries = report.with_name('entries.json').read_bytes()
    summary = json.loads(source, parse_float=D)
    entries = json.loads(raw_entries)
    fees = summary['parameters']['fees']
    params = dict(PARAMS, fees=fees)
    check(fees in ('low', 'base', 'high') and summary['dataVersion'] == NOV27
          and summary['parameters'] == params, 'Wrong study inputs')
    check(set(summary['models']) == set(engine.MODELS) == set(MODELS), 'Missing or extra study models')
    check(set(summary['periods']) == {'1', '2'}, 'Expected one- and two-year periods')
    with using(NOV27):
        inputs, _, (volumes, _) = nov27_market_data.admitted()
    base, _, bars, _ = inputs
    ctx = engine.prepare(**params)
    check(ctx.initial == D(PARAMS['capital']) and len(ctx.days) == 1131
          and str(ctx.days[0]) == PARAMS['start'] and str(ctx.days[-1]) == PARAMS['end'], 'Replay period')
    signals = independent_signals(ctx, base, bars, volumes)
    clipped = clipped_context(inputs, volumes, date(2026, 1, 19), params)
    check(clipped.signals == {d: ctx.signals[d] for d in clipped.days}, 'Signal prefix changed')
    resets = {}
    for model in MODELS:
        book = engine.run(ctx, model)
        verify_account(model, ctx.days, signals, bars, base.dividends, book)
        verify_totals(model, book, summary['fullPeriod'][model])
        if model in LEGACY:
            verify_legacy(model, book, params)
        daily, orders, decisions = book
        truncated = (daily[:len(clipped.days)], [o for o in orders if o['day'] <= clipped.days[-1]],
                     {d: decisions[d] for d in clipped.days})
        check(engine.run(clipped, model) == truncated, f'{model} prefix changed')
        if model in ENTRY:
            # A warm account can keep stocks here. A cash-start account must wait for confirmation.
            idx = next(i for i, row in enumerate(daily[:-1]) if row['units_'+STOCK] > 0
                       and signals[row['date']][0] >= 2 and not signals[row['date']][1][model])
            restart = ctx.days[idx:idx+2]
            fresh = engine.run(ctx, model, days=restart)
            verify_account(model, restart, signals, bars, base.dividends, fresh)
            check(decisions[restart[0]]['regime'] == 'balanced' and fresh[0][1]['units_'+STOCK] == 0,
                  f'{model} inherited a previous holding')
            resets[model] = str(restart[0])
    endpoints, sample = verify_windows(ctx, entries, summary['periods'], signals, bars, base.dividends)
    return dict(status='passed', dataVersion=NOV27, fees=fees, signalDays=len(signals), models=len(MODELS),
                accountDays=len(ctx.days)*len(MODELS), legacyModels=len(LEGACY), prefixThrough=str(clipped.days[-1]),
                cashRestarts=resets, exDayRejection='2026-01-19' if fees == 'base' else None, reportedEndpoints=endpoints,
                replayedEndpoints=sample, worstWindows=len(MODELS)*2,
                summarySha256=hashlib.sha256(source).hexdigest(), entriesSha256=hashlib.sha256(raw_entries).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True, help='Published summary.json next to entries.json')
    print(json.dumps(verify(parser.parse_args().report), indent=2))
