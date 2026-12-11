"""Rebuild the expanded entry/hold experiment on the admitted domestic history."""
import argparse
from collections import defaultdict
from datetime import date
from decimal import Decimal as D
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from entry_hold import LABELS, PAIRS, account_gap, full_account, periods
from build_entry_windows import entry_schedule, measure_entry
from compare_three_markets import anniversary, metrics
from entry_hold_engine import MODELS, prepare, run
from interactive_backtest import InputError
from overlay_attribution import cumulative_ledger
from research_profile import NOV27

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'reports/2026-12-10-low-turnover'
PARAMS = dict(start='2019-03-20', end='2026-11-27', capital='100000', fees='base')
FEES = ('low', 'base', 'high')
HORIZONS = (1, 2)
ANCHORS = (PARAMS['start'], '2022-03-30')
SCOPES = {'extended': ANCHORS[0], 'original': ANCHORS[1]}
REFERENCES = ('bonds', 'base', 'balanced', 'volume_daily', 'kdj_daily')


@lru_cache(maxsize=len(FEES) * len(SCOPES))
def context(fees='base', scope='extended'):
    if fees not in FEES:
        raise InputError('费用档须为 low、base 或 high。')
    if scope not in SCOPES:
        raise InputError('区间须为 extended 或 original。')
    params = dict(PARAMS, start=SCOPES[scope], fees=fees)
    ctx = prepare(**params)
    if (ctx.days[0].isoformat(), ctx.days[-1].isoformat()) != (params['start'], params['end']):
        raise ValueError('The preregistered endpoints must be admitted trading days')
    return ctx


def full_metrics(ctx, daily, orders):
    stats = full_account(ctx, daily, orders)
    risk = metrics(daily)
    if risk['max_drawdown'] != stats['maxDrawdown']:
        raise ValueError('The two account summaries disagree on maximum drawdown')
    underwater = risk['max_drawdown'] < 0
    peak_on = peak_to_recovery = None
    if underwater:
        # The engine finds the right depth using the last equal peak. This protocol
        # dates a tied peak to its first observation at the same rolling high.
        peak_equity = next(row['equity'] for row in daily if row['date'] == risk['peak'])
        peak_index = next(i for i, row in enumerate(daily) if row['equity'] == peak_equity)
        peak_on = daily[peak_index]['date']
        if risk['recovery'] is not None:
            recovery_index = next(i for i, row in enumerate(daily) if row['date'] == risk['recovery'])
            peak_to_recovery = recovery_index - peak_index
    # Each observation gets the same weight, including the initial cash close.
    weights = [
        row['units_510300'] * ctx.bars['510300'][row['date']].close / row['equity']
        for row in daily
    ]
    stats.update(
        netReturn=risk['total_return'],
        endingDrawdown=risk['ending_drawdown'],
        drawdownStatus='none' if not underwater else 'recovered' if risk['recovery'] else 'unrecovered',
        drawdownPeak=peak_on,
        drawdownLow=risk['trough'] if underwater else None,
        drawdownRecovery=risk['recovery'] if underwater else None,
        peakToRecoverySessions=peak_to_recovery,
        troughToRecoverySessions=risk['trough_to_recovery_sessions'] if underwater else None,
        observedSinceTroughSessions=risk['observed_since_trough_sessions'],
        stockExposure=sum(weights, D(0)) / len(weights),
        stockExposureMax=max(weights),
    )
    return stats


def rolling_entries(ctx):
    entries = []
    for sessions, endpoints in entry_schedule(ctx.days):
        windows = {
            y: dict(start=sessions[0], end=sessions[offset], years=y, equity={}, outcomes={})
            for y, offset in endpoints.items()
        }
        for model in MODELS:
            # The immutable indicators may roll across windows. Holdings and orders start over.
            daily, _, _ = run(ctx, model, days=sessions)
            for outcome in measure_entry(daily, endpoints, ctx.initial):
                row = windows[outcome['years']]
                row['equity'][model] = outcome['ending_equity']
                row['outcomes'][model] = outcome
        entries.extend(windows.values())
    return entries


def by_start_year(cohort, horizon):
    by_year = defaultdict(list)
    for row in cohort:
        by_year[row['start'].year].append(row)
    return {year: periods(rows, horizon) for year, rows in sorted(by_year.items())}


def comparisons(cohort):
    counts = {}
    for model in MODELS:
        counts[model] = {}
        for reference in REFERENCES:
            if reference == model:
                continue
            differences = [row['equity'][model] - row['equity'][reference] for row in cohort]
            counts[model][reference] = dict(
                count=len(differences),
                wins=sum(x > 0 for x in differences),
                ties=sum(x == 0 for x in differences),
                losses=sum(x < 0 for x in differences),
            )
    return counts


def non_overlapping(cohort, anchor, horizon, ctx):
    by_start = {row['start']: row for row in cohort}
    if len(by_start) != len(cohort):
        raise ValueError('Duplicate anniversary start in the same horizon')
    chain = []
    start = anchor
    while (row := by_start.get(start)) is not None:
        chain.append(row)
        start = row['end']
    if not chain:
        raise ValueError(f'No complete {horizon}-year window for the declared anchor')
    windows = [
        dict(start=row['start'], end=row['end'],
             pnl={model: value - ctx.initial for model, value in row['equity'].items()})
        for row in chain
    ]
    tail = None
    if start < ctx.days[-1]:
        # The tail is a real but immature span. Keep it outside the window statistics.
        tail_days = ctx.days[ctx.days.index(start):]
        end = tail_days[-1]
        due = anniversary(start, horizon)
        if due <= end:
            raise ValueError('A mature tail is missing from the non-overlapping chain')
        tail = dict(start=start, through=end, anniversary=due, observations=len(tail_days),
                    calendarDaysShort=(due - end).days, status='not_matured')
    return dict(
        cohortStart=chain[0]['start'], cohortEnd=chain[-1]['end'], count=len(chain),
        windows=windows, models=periods(chain, horizon), comparisonCounts=comparisons(chain), tail=tail,
    )


def calculate(fees=PARAMS['fees'], scope='extended'):
    ctx = context(fees, scope)
    anchors = tuple(anchor for anchor in ANCHORS if anchor >= SCOPES[scope])
    if any(date.fromisoformat(anchor) not in ctx.signals for anchor in anchors):
        raise ValueError('A declared non-overlapping anchor is not an admitted session')
    full, ledgers = {}, {}
    for model in MODELS:
        daily, orders, _ = run(ctx, model)
        full[model] = full_metrics(ctx, daily, orders)
        ledgers[model] = cumulative_ledger(daily, orders, ctx.bars, ctx.events)
    start, end = ctx.days[0], ctx.days[-1]
    gaps = {
        model: {
            reference: account_gap(ledgers, model, reference, start, end)
            for reference in REFERENCES if model != reference
        }
        for model in MODELS
    }

    entries = rolling_entries(ctx)
    cohorts = {y: [row for row in entries if row['years'] == y] for y in HORIZONS}
    chains = {
        anchor: {
            y: non_overlapping(cohorts[y], date.fromisoformat(anchor), y, ctx)
            for y in HORIZONS
        }
        for anchor in anchors
    }
    summary = dict(
        dataVersion=NOV27, scope=scope, parameters=dict(PARAMS, start=SCOPES[scope], fees=fees),
        models=LABELS, sessions=[day.isoformat() for day in ctx.days],
        fullPeriod=full, differences={model: gaps[model][reference] for model, reference in PAIRS},
        differenceReferences=dict(PAIRS), fullComparisons=gaps,
        periods={y: periods(cohorts[y], y) for y in HORIZONS},
        yearGroups={y: by_start_year(cohorts[y], y) for y in HORIZONS},
        comparisonCounts={y: comparisons(cohorts[y]) for y in HORIZONS},
        nonOverlapping={y: chains[anchors[0]][y]['windows'] for y in HORIZONS},
        nonOverlappingChains=chains,
        protocol=(REPORT / 'PROTOCOL.md').relative_to(ROOT).as_posix(),
    )
    return summary, [
        {key: value for key, value in row.items() if key != 'outcomes'} for row in entries
    ]


def build(output, fees=None, scope='extended'):
    output.mkdir(parents=True, exist_ok=False)
    for fee in (fees,) if fees is not None else FEES:
        summary, entries = calculate(fee, scope)
        directory = output / fee
        directory.mkdir()
        for name, data in (('summary.json', summary), ('entries.json', entries)):
            raw = (json.dumps(data, ensure_ascii=False, default=str, allow_nan=False,
                              indent=2 if name == 'summary.json' else None) + '\n').encode('utf-8')
            (directory / name).write_bytes(raw)
            print(fee, name, hashlib.sha256(raw).hexdigest(), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New directory for the expanded experiment')
    parser.add_argument('--fees', choices=FEES, help='Build only the specified fee cohort')
    parser.add_argument('--scope', choices=SCOPES, default='extended', help='Preregistered historical range')
    args = parser.parse_args()
    build(args.output, args.fees, args.scope)
