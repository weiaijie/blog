"""Fixed entry/hold experiment. Independently restart each account from cash."""
import argparse
from collections import defaultdict
from datetime import date
from decimal import Decimal as D
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from build_entry_windows import entry_schedule, measure_entry, summarize
from entry_hold_engine import MODELS, prepare, run
from factor_lab import account_summary
from interactive_backtest import InputError
from overlay_attribution import cumulative_ledger, interval
from research_profile import NOV27


REPORT = ROOT / 'reports/2026-12-10-entry-hold'
PARAMS = dict(start='2022-03-30', end='2026-11-27', capital='100000', fees='base')
LABELS = {
    'bonds': '纯国债',
    'balanced': '股债各半一次建仓',
    'base': '原三因子',
    'volume_daily': '每日放量上涨',
    'volume_entry': '入场看放量',
    'rise_entry': '入场看上涨',
    'both_entry': '入场看放量上涨',
    'kdj_daily': '每日 KDJ',
    'kdj_entry': '入场看 KDJ',
}
PAIRS = (('both_entry', 'volume_daily'), ('kdj_entry', 'kdj_daily'))
ARCHIVES = {
    'summary.json': '9164e3025a60b438932dfe0d7c6052f0d95647adc8369376f0aded238adef2d0',
    'entries.json': 'b2da398205c87cdba493b181ae7b82f5ec9e50fb92dc068d9a2ad8825c6a57be',
}


@lru_cache(maxsize=1)
def context():
    return prepare(**PARAMS)


def full_account(ctx, daily, orders):
    stats = account_summary(daily, orders, ctx.initial)
    holding = [row['units_510300'] > 0 for row in daily]
    exits = [i for i in range(1, len(holding)) if holding[i-1] and not holding[i]]
    stats.update(
        exits=len(exits),
        quickReentries=sum(any(holding[i+1:i+6]) for i in exits),
        buys=sum(o['filled'] > 0 and o['side'] == 'buy' for o in orders),
        sells=sum(o['filled'] > 0 and o['side'] == 'sell' for o in orders),
        zeroFills=sum(o['filled'] == 0 for o in orders),
        endingEquity=daily[-1]['equity'],
        annualized=(daily[-1]['equity'] / ctx.initial) ** (D('365.25') / (daily[-1]['date'] - daily[0]['date']).days) - 1,
    )
    return stats


def periods(entries, years):
    cohort = [row for row in entries if row['years'] == years]
    # Re-use the same calendar and threshold as the production window comparison.
    result = {}
    for model in MODELS:
        rows = [row['outcomes'][model] for row in cohort]
        stats = summarize(rows)
        stats.update(losing=sum(o['pnl'] < 0 for o in rows), flat=sum(o['pnl'] == 0 for o in rows))
        for benchmark in ('base', 'bonds', 'balanced'):
            stats.setdefault('beat', {})[benchmark] = sum(
                row['equity'][model] > row['equity'][benchmark] for row in cohort)
        result[model] = stats
    return result


def account_gap(ledgers, model, reference, start, end):
    pair = {name: ledgers[name] for name in (model, reference)}
    change = interval(pair, start, end)['differences'][model + '-' + reference]
    return dict(**change['totals'], byEtf={s: change['byEtf'][s] for s in ('510300', '511010')})


def calculate(fees=PARAMS['fees']):
    parameters = dict(PARAMS, fees=fees)
    ctx = context() if fees == PARAMS['fees'] else prepare(**parameters)
    full, ledgers = {}, {}
    for model in MODELS:
        daily, orders, _ = run(ctx, model)
        full[model] = full_account(ctx, daily, orders)
        ledgers[model] = cumulative_ledger(daily, orders, ctx.bars, ctx.events)
    gaps = {model: account_gap(ledgers, model, reference, ctx.days[0], ctx.days[-1])
            for model, reference in PAIRS}
    entries = []
    nonoverlap = {1: [], 2: []}
    next_start = {1: ctx.days[0], 2: ctx.days[0]}
    for sessions, endpoints in entry_schedule(ctx.days):
        # An anniversary close can serve both horizons. Earlier dates cannot seed the account.
        windows = {y: dict(start=sessions[0], end=sessions[j], years=y, equity={}, outcomes={})
                   for y, j in endpoints.items()}
        for model in MODELS:
            daily, _, _ = run(ctx, model, days=sessions)
            for outcome in measure_entry(daily, endpoints, ctx.initial):
                window = windows[outcome['years']]
                window['equity'][model] = outcome['ending_equity']
                window['outcomes'][model] = outcome
        for y, row in windows.items():
            entries.append(row)
            if row['start'] == next_start[y]:
                nonoverlap[y].append(dict(start=row['start'], end=row['end'],
                    pnl={m: eq - ctx.initial for m, eq in row['equity'].items()}))
                next_start[y] = row['end']
    stats = {y: periods(entries, y) for y in (1, 2)}
    for row in entries:
        del row['outcomes']
    return dict(dataVersion=NOV27, parameters=parameters, models=LABELS, fullPeriod=full,
                differences=gaps, periods=stats, nonOverlapping=nonoverlap,
                protocol='79caa7ac29d828aff93480429928c0a51316e70c'), entries


def archived(name):
    raw = (REPORT / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != ARCHIVES[name]:
        raise ValueError('Entry/hold research archive has changed')
    return json.loads(raw)


def summary(params):
    if params:
        raise InputError('固定实验只接受预设参数。')
    return dict(archived('summary.json'), differenceReferences=dict(PAIRS))


def windows(params):
    if params:
        raise InputError('逐日起点清单只接受预设参数。')
    return dict(parameters=PARAMS, models=LABELS, entries=archived('entries.json'))


def detail(params):
    model, reference = params['model'], params['reference']
    if model not in MODELS or reference not in MODELS or model == reference:
        raise InputError('请选择两个不同的已登记模型。')
    try:
        start, end = (date.fromisoformat(params[key]) for key in ('start', 'end'))
    except ValueError as exc:
        raise InputError('日期应为 YYYY-MM-DD。') from exc
    if str(start) != params['start'] or str(end) != params['end'] or not PARAMS['start'] <= str(start) < str(end) <= PARAMS['end']:
        raise InputError('请选择实验范围内的起止交易日。')
    ctx = context()
    if start not in ctx.signals or end not in ctx.signals:
        raise InputError('起止日期需要是已核验的交易日。')
    days = ctx.days[ctx.days.index(start):ctx.days.index(end)+1]
    books = {name: run(ctx, name, days=days) for name in (model, reference)}
    ledgers = {name: cumulative_ledger(daily, orders, ctx.bars, ctx.events)
               for name, (daily, orders, _) in books.items()}
    return dict(**params, dataVersion=NOV27, capital=PARAMS['capital'], fees=PARAMS['fees'],
                models=detail_models(ctx, books), signals=[dict(date=d, **ctx.signals[d]) for d in days],
                difference=account_gap(ledgers, model, reference, start, end))


def detail_models(ctx, books):
    """Render the close account and its actual orders for each supplied model."""
    models = {}
    for name, (daily, orders, decisions) in books.items():
        executions = defaultdict(list)
        for order in orders:
            fields = {key: order[key] for key in ('signal', 'symbol', 'side', 'requested', 'filled', 'fee', 'reason', 'target', 'open')}
            fields['price'] = order['modeled_price'] if order['filled'] else None
            executions[order['day']].append(fields)
        peak, curve = ctx.initial, []
        for row in daily:
            day, equity = row['date'], row['equity']
            peak = max(peak, equity)
            curve.append(dict(date=day, equity=equity, drawdown=equity/peak-1,
                              stock=row['units_510300'], bond=row['units_511010'],
                              cash=row['cash'], availableCash=row['available_cash'], receivables=row['receivables'],
                              orders=executions[day], **decisions[day]))
        models[name] = dict(curve=curve, **full_account(ctx, daily, orders))
    return models


def build(output, fees=PARAMS['fees']):
    output.mkdir(parents=True, exist_ok=False)
    summary, entries = calculate(fees)
    for name, data in (('summary.json', summary), ('entries.json', entries)):
        raw = (json.dumps(data, ensure_ascii=False, default=str, allow_nan=False,
                          indent=2 if name == 'summary.json' else None) + '\n').encode()
        (output / name).write_bytes(raw)
        print(name, hashlib.sha256(raw).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New directory for an offline rebuild')
    parser.add_argument('--fees', choices=('low', 'base', 'high'), default=PARAMS['fees'])
    args = parser.parse_args()
    build(args.output, args.fees)
