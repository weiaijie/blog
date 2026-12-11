"""Check whether 950175's rounded records can explain the interim return gap."""

from argparse import ArgumentParser
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
from itertools import combinations
import json
from pathlib import Path
from runpy import run_path
from statistics import stdev
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PRECISION = ROOT / 'reports/2026-12-11-950175-public-precision'
BONDS = ROOT / 'reports/2026-12-11-etf-tracking-supplement/bonds'
HALF_DISPLAY_UNIT = D('0.005')
GRID_SCALE = 10000
GRID_MAX_OFFSET = 49
ANNUAL_SESSIONS = 252


def exact_return_window(previous, hundredths_of_percent):
    """Inclusive integer bounds with strict inequalities at the rounding ties."""
    lower = previous + (2 * hundredths_of_percent - 1) * previous // 20000 + 1
    upper = previous + ((2 * hundredths_of_percent + 1) * previous - 1) // 20000
    return lower, upper


def daily_transitions(official_rows):
    centers = [int(row['close'] * GRID_SCALE) for row in official_rows]
    choices = [range(center - GRID_MAX_OFFSET, center + GRID_MAX_OFFSET + 1)
               for center in centers]
    transitions = []
    for before, after, row in zip(choices[:-1], choices[1:], official_rows[1:], strict=True):
        change = int(row['change'] * GRID_SCALE)
        percent = int(row['changePct'] * 100)
        reachable = {}
        for prior in before:
            lo, hi = exact_return_window(prior, percent)
            first = max(lo, prior + change - GRID_MAX_OFFSET, after.start)
            last = min(hi, prior + change + GRID_MAX_OFFSET, after.stop - 1)
            if first <= last:
                reachable[prior] = range(first, last + 1)
        transitions.append(reachable)
    return choices, transitions


def trace(start, transitions, reverse):
    layers = [{start: None}]
    for stage in transitions:
        parents = {}
        for prior in sorted(layers[-1], reverse=reverse):
            for following in stage.get(prior, ()):
                parents.setdefault(following, prior)
        if not parents:
            return []
        layers.append(parents)
    return layers


def recover(endpoint, layers):
    path = [endpoint]
    for layer in reversed(layers[1:]):
        path.append(layer[path[-1]])
    return path[::-1]


def example(choices, transitions, march_end, disclosures, reverse):
    for first in sorted(choices[0], reverse=reverse):
        q1 = exact_return_window(first, disclosures['q1'])
        h1 = exact_return_window(first, disclosures['h1'])
        first_quarter = trace(first, transitions[:march_end], reverse)
        if not first_quarter:
            continue
        for middle in sorted(first_quarter[-1], reverse=reverse):
            if not q1[0] <= middle <= q1[1]:
                continue
            q2 = exact_return_window(middle, disclosures['q2'])
            second_quarter = trace(middle, transitions[march_end:], reverse)
            if second_quarter:
                for last in sorted(second_quarter[-1], reverse=reverse):
                    if max(q2[0], h1[0]) <= last <= min(q2[1], h1[1]):
                        return recover(middle, first_quarter) + recover(last, second_quarter)[1:]
    raise ValueError('No strictly compatible example was found on the four-decimal grid')


def annualized_spread(nav, index):
    spreads = [(after / before - D(end) / start) * 100
               for before, after, start, end in zip(nav[:-1], nav[1:], index[:-1], index[1:], strict=True)]
    return stdev(spreads) * D(ANNUAL_SESSIONS).sqrt()


def nearest(value):
    return value.quantize(D('0.01'), rounding=ROUND_HALF_UP)


def bounded_tracking_error(rows, nav):
    # Every compatible daily active return is within its independently derived interval.
    active_ranges = []
    half = HALF_DISPLAY_UNIT
    for prior, current, start, end in zip(rows[:-1], rows[1:], nav[:-1], nav[1:], strict=True):
        p, q = prior['close'], current['close']
        delta, rate = current['change'], current['changePct']
        denominators = (p - half, p + half)
        minimum = max(((q - half) / (p + half) - 1) * 100, rate - half,
                      min((delta - half) / d for d in denominators) * 100)
        maximum = min(((q + half) / (p - half) - 1) * 100, rate + half,
                      max((delta + half) / d for d in denominators) * 100)
        if minimum > maximum:
            raise ValueError('Daily rounding intervals do not overlap')
        nav_return = (end / start - 1) * 100
        active_ranges.append((nav_return - maximum, nav_return - minimum))

    # Sample variance is the sum of squared pairwise differences divided by n(n-1).
    lower = upper = D(0)
    for (a, b), (c, d) in combinations(active_ranges, 2):
        lo, hi = a - d, b - c
        lower += max(lo, -hi, D(0)) ** 2
        upper += max(abs(lo), abs(hi)) ** 2
    n = len(active_ranges)
    denominator = D(n * (n - 1))
    return (lower * ANNUAL_SESSIONS / denominator).sqrt(), (upper * ANNUAL_SESSIONS / denominator).sqrt()


def check_example(rows, nav, levels, march_end, disclosures):
    # Verify the sampled path independently of the search, without publishing hypothetical points.
    for row, level in zip(rows, levels, strict=True):
        assert nearest(D(level) / GRID_SCALE) == row['close']
    for row, start, end in zip(rows[1:], levels[:-1], levels[1:], strict=True):
        assert nearest(D(end - start) / GRID_SCALE) == row['change']
        assert nearest((D(end) / start - 1) * 100) == row['changePct']
    returns = {}
    for label, start, end in (('q1', 0, march_end), ('q2', march_end, len(rows) - 1), ('h1', 0, len(rows) - 1)):
        gain = (D(levels[end]) / levels[start] - 1) * 100
        assert nearest(gain) == D(disclosures[label]) / 100
        returns[label] = str(gain.quantize(D('0.000000001')))
    return dict(periodReturnPct=returns, annualizedTrackingErrorPct=str(
        annualized_spread(nav, levels).quantize(D('0.000000001'))))


def run():
    bond = run_path(str(BONDS / 'reproduce.py'))
    data = BONDS / 'data'
    _, blockers = bond['compute'](ROOT, data, BONDS / 'verified-documents')
    if blockers != bond['read'](BONDS / 'blockers.json'):
        raise ValueError('The original tracking gate did not reproduce')
    precision = run_path(str(PRECISION / 'verify_950175.py'))
    assessment = precision['run'](precision['INTERIM'])
    values = {key: int(D(assessment[key]['disclosure']['benchmarkReturnPct']) * 100)
              for key in ('q1', 'q2', 'h1')}

    rows = bond['read'](data / 'index_950175.body')['data']
    nav_rows = bond['read'](data / 'nav_511130.body')['aaData']
    nav = {row['valuationDate'].replace('-', ''): D(row['shareNetValue']) for row in nav_rows}
    days = [row['tradeDate'] for row in rows]
    assert days == sorted(nav) == sorted({day.strftime('%Y%m%d') for day in bond['expected_days'](ROOT)})
    nav = [nav[day] for day in days]
    choices, transitions = daily_transitions(rows)
    march_end = days.index('20260331')
    summaries = [check_example(rows, nav, example(choices, transitions, march_end, values, reverse), march_end, values)
                 for reverse in (False, True)]
    if summaries[0]['annualizedTrackingErrorPct'] == summaries[1]['annualizedTrackingErrorPct']:
        raise ValueError('The two constructed paths did not distinguish tracking error')
    low, high = bounded_tracking_error(rows, nav)
    for item in summaries:
        assert low <= D(item['annualizedTrackingErrorPct']) <= high
    return dict(
        fundCode='511130', benchmarkCode='950175', gate='blocked', actualHigherPrecisionSeries=None,
        annualizedTrackingErrorPct=None, marks=len(rows), dailyReturns=len(rows) - 1,
        officialPublishedCloseAnnualizedSensitivityPct=str(annualized_spread(
            nav, [row['close'] for row in rows]).quantize(D('0.000000001'))),
        conditionalRoundingBoundsPct=[
            str(low.quantize(D('0.000000001'), rounding='ROUND_FLOOR')),
            str(high.quantize(D('0.000000001'), rounding='ROUND_CEILING'))],
        scope='hypothetical_strict_nearest_rounding_with_published_fund_nav_held_fixed',
        compatibleExamplesSummaries=summaries,
        inputs=blockers['511130']['returnsSource'],
    )


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--check', action='store_true')
    args = cli.parse_args()
    with localcontext() as context:
        context.prec = 48
        result = (json.dumps(run(), ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    if args.check:
        if result != (HERE / 'results.json').read_bytes():
            raise ValueError('Rounding consistency report is not reproducible')
        print('PASS 117 source marks and two distinct compatible hypothetical tracking errors')
    else:
        sys.stdout.buffer.write(result)
