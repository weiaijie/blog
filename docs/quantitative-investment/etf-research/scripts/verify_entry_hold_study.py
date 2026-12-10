"""Independent checks against admitted bars, archived endpoints and cash-start ledgers."""
import argparse
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path

from entry_hold import REPORT as ORIGINAL_REPORT, PAIRS
from entry_hold_attribution import paired
from entry_hold_engine import MODELS, run
from entry_hold_study import FEES, PARAMS, SCOPES, context
import nov27_market_data
from research_profile import NOV27, using
from verify_entry_hold import (
    check, clipped_context, independent_signals, verify_account, verify_totals,
    verify_windows, verify_legacy, LEGACY,
)


COMPONENTS = ('price', 'dividend', 'commission', 'slippage')
COUNTS = {'extended': (1867, 1625, 1382), 'original': (1131, 889, 646)}


def expected_outcomes(rows, initial):
    result = {}
    for model in MODELS:
        gains = [D(row['equity'][model]) - initial for row in rows]
        worst = min(range(len(gains)), key=gains.__getitem__)
        goal_hits = sum(
            D(row['equity'][model]) >= initial * D('1.04') ** (
                D((date.fromisoformat(row['end']) - date.fromisoformat(row['start'])).days) / D('365.25'))
            for row in rows
        )
        result[model] = dict(count=len(rows), profitable=sum(gain > 0 for gain in gains),
                             losing=sum(gain < 0 for gain in gains), flat=gains.count(D(0)), reached=goal_hits,
                             worstPnl=gains[worst], worstStart=rows[worst]['start'], worstEnd=rows[worst]['end'])
    return result


def verify_groups(ctx, entries, report):
    for horizon in (1, 2):
        term = str(horizon)
        rows = [row for row in entries if row['years'] == horizon]
        by_year = defaultdict(list)
        for row in rows:
            by_year[row['start'][:4]].append(row)
        check(set(by_year) == set(report['yearGroups'][term]), 'Start-year groups differ')
        for year, subset in by_year.items():
            for model, expected in expected_outcomes(subset, ctx.initial).items():
                actual = report['yearGroups'][term][year][model]
                check(all(actual[k] == value for k, value in expected.items()), f'{year} {term}y {model} results')
        for model, comparisons in report['comparisonCounts'][term].items():
            for ref, output in comparisons.items():
                counts = Counter((D(row['equity'][model]) > D(row['equity'][ref]))
                                 - (D(row['equity'][model]) < D(row['equity'][ref])) for row in rows)
                check(output == dict(count=len(rows), wins=counts[1], ties=counts[0], losses=counts[-1]),
                      f'{term}y paired record {model} {ref}')
        by_start = {row['start']: row for row in rows}
        anchors = {str(ctx.days[0]), '2022-03-30'}
        check(set(report['nonOverlappingChains']) == anchors, 'Unexpected non-overlapping anchors')
        for anchor, chain in report['nonOverlappingChains'].items():
            saved = chain[term]
            group = []
            next_start = anchor
            while next_start in by_start:
                candidate = by_start[next_start]
                group.append(candidate)
                next_start = candidate['end']
            check(len(group) == saved['count'] == len(saved['windows']), 'Unexpected independent window count')
            for row, window in zip(group, saved['windows'], strict=True):
                check((row['start'], row['end']) == (window['start'], window['end'])
                      and all(D(row['equity'][model]) - ctx.initial == D(window['pnl'][model]) for model in MODELS),
                      f'Non-overlapping balance {term}y {anchor}')
            for model, expected in expected_outcomes(group, ctx.initial).items():
                actual = saved['models'][model]
                check(all(actual[k] == v for k, v in expected.items()), f'Non-overlapping summary {anchor}')
            start = date.fromisoformat(next_start)
            anniversary_year = start.year + horizon
            due = date(anniversary_year, start.month, min(start.day, monthrange(anniversary_year, start.month)[1]))
            tail = saved['tail']
            check(tail['start'] == str(start) and tail['anniversary'] == str(due)
                  and due > ctx.days[-1] and tail['status'] == 'not_matured',
                  f'Unmatured tail {term}y {anchor}')


def verify_risk(ctx, book, report):
    daily = book[0]
    values = [row['equity'] for row in daily]
    high = 0
    worst = D(0)
    peak_index = low_index = None
    for i, value in enumerate(values):
        if value > values[high]:
            high = i
        drawdown = value / values[high] - 1
        if drawdown < worst:
            peak_index, low_index, worst = high, i, drawdown
    recovery = next((i for i in range(low_index + 1, len(daily))
                     if values[i] >= values[peak_index]), None) if low_index is not None else None
    fields = ('drawdownPeak', 'drawdownLow', 'drawdownRecovery')
    dates = tuple(str(daily[i]['date']) if i is not None else None for i in (peak_index, low_index, recovery))
    check(tuple(report[f] for f in fields) == dates, 'Drawdown date accounting')
    ages = (recovery - peak_index, recovery - low_index) if recovery is not None else (None, None)
    check(ages == (report['peakToRecoverySessions'], report['troughToRecoverySessions']), 'Drawdown recovery')
    exposure = sum(row['units_510300'] * ctx.bars['510300'][row['date']].close / row['equity']
                   for row in daily) / len(daily)
    check(exposure == D(report['stockExposure']), 'Mean stock exposure')


def verify_attribution(ctx, books, report, stored):
    for model, reference in PAIRS:
        result = paired(ctx, model, reference, books)
        rows = result.pop('days')
        check(json.loads(json.dumps(result, default=str)) == stored['comparisons'][model],
              f'{model} archived attribution summary or short-reentry records')
        cumulative = D(0)
        for row, a, b in zip(rows, books[model][0], books[reference][0], strict=True):
            delta = a['equity'] - b['equity']
            check(delta == row['cumulative'] == row['modelEquity'] - row['referenceEquity']
                  and delta - cumulative == row['change'], f'{model} {a["date"]} cumulative account gap')
            check(sum(row['totals'][key] for key in COMPONENTS) == row['change']
                  and all(sum(parts[key] for parts in row['byEtf'].values()) == row['totals'][key]
                          for key in COMPONENTS), f'{model} {a["date"]} components')
            cumulative = delta
        short = result['shortReentries']
        check(short['count'] == report['fullPeriod'][reference]['quickReentries']
              and short['modelCount'] == report['fullPeriod'][model]['quickReentries']
              and short['outsideEpisodesGap'] + short['netPathDifference'] == cumulative, 'Short reentries tie-out')


def read(root, relative, files):
    raw = (root / relative).read_bytes()
    check(hashlib.sha256(raw).hexdigest() == files[relative], f'Archive hash mismatch {relative}')
    return json.loads(raw, parse_float=D)


def verify(root, scope, fees):
    manifest = json.loads((root / 'manifest.json').read_bytes())
    expected = {f'{span}/{tier}/{file}' for span in SCOPES for tier in FEES
                for file in ('summary.json', 'entries.json', 'attribution.json')}
    check(manifest['dataVersion'] == NOV27 and set(manifest['files']) == expected, 'Manifest identity')
    report, entries, attribution = [read(root, f'{scope}/{fees}/{name}', manifest['files'])
                                    for name in ('summary.json', 'entries.json', 'attribution.json')]
    params = dict(PARAMS, start=SCOPES[scope], fees=fees)
    check(report['parameters'] == attribution['parameters'] == params, 'Archive study parameters')
    ctx = context(fees, scope)
    observations, one, two = COUNTS[scope]
    check(len(ctx.days) == observations
          and Counter(row['years'] for row in entries) == {1: one, 2: two}
          and [str(d) for d in ctx.days] == report['sessions'], 'Full calendar or rolling maturity coverage')
    with using(NOV27):
        inputs, _, (volumes, _) = nov27_market_data.admitted()
    base, _, bars, _ = inputs
    signals = independent_signals(ctx, base, bars, volumes)
    clipped = clipped_context(inputs, volumes, date(2026, 1, 19), params)
    check(clipped.signals == {day: ctx.signals[day] for day in clipped.days}, 'Truncating future changed indicators')
    books = {model: run(ctx, model) for model in MODELS}
    for model, book in books.items():
        verify_account(model, ctx.days, signals, bars, base.dividends, book)
        verify_totals(model, book, report['fullPeriod'][model])
        verify_risk(ctx, book, report['fullPeriod'][model])
        cutoff = clipped.days[-1]
        daily, orders, decisions = book
        check(run(clipped, model) == (daily[:len(clipped.days)], [o for o in orders if o['day'] <= cutoff],
                                    {d: decisions[d] for d in clipped.days}), f'{model} lookahead boundary')
    endpoints, rebuilt = verify_windows(ctx, entries, report['periods'], signals, bars, base.dividends)
    verify_groups(ctx, entries, report)
    verify_attribution(ctx, books, report, attribution)
    if scope == 'original':
        folder = ORIGINAL_REPORT if fees == 'base' else ORIGINAL_REPORT / fees
        original = json.loads((folder / 'summary.json').read_bytes(), parse_float=D)
        check(json.loads((folder / 'entries.json').read_bytes()) == entries, 'Archived original endpoints changed')
        for model, stats in original['fullPeriod'].items():
            check(all(report['fullPeriod'][model][key] == val for key, val in stats.items()),
                  f'{model} prior published account totals')
        for model in LEGACY:
            verify_legacy(model, books[model], params)
    return dict(status='passed', scope=scope, fees=fees, accountDays=len(MODELS) * observations,
                reconciledPairDays=len(PAIRS) * observations, verifiedMaturityResults=endpoints,
                independentlyReplayedEndpoints=rebuilt, worstWindows=2 * len(MODELS), clippedAsOf='2026-01-19',
                earlierFeeArchiveCompared=scope == 'original')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path)
    parser.add_argument('--scope', required=True, choices=SCOPES)
    parser.add_argument('--fees', required=True, choices=FEES)
    args = parser.parse_args()
    print(json.dumps(verify(args.results, args.scope, args.fees), indent=2))
