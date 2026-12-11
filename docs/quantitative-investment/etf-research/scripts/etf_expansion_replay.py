"""Compare admitted ETF allocations on identical, uninterrupted exchange sessions."""
from datetime import date
from decimal import Decimal
from fractions import Fraction
from functools import partial

from build_entry_windows import TARGET, entry_schedule, measure_entry, summarize
from compare_three_markets import SCENARIOS, metrics, simulate


def denominator_vector(weights):
    ratios = {code: Fraction(value) for code, value in weights.items()}
    if not ratios or any(value <= 0 for value in ratios.values()) or sum(ratios.values()) != 1:
        raise ValueError('A frozen allocation requires positive weights summing to one')
    return {code: 1 / ratio for code, ratio in ratios.items()}


def replay_report(days, play, capital, horizons):
    outcomes = {year: [] for year in horizons}
    for sessions, endpoints in entry_schedule(days):
        rows, _ = play(sessions)
        for outcome in measure_entry(rows, endpoints, capital):
            year = outcome['years']
            if year in outcomes:
                path = rows[:endpoints[year] + 1]
                outcome.update(metrics(path))
                outcomes[year].append(outcome)
    periods = {}
    for year, rows in outcomes.items():
        if rows:
            worst_drawdown = min(rows, key=lambda row: row['max_drawdown'])
            worst_pnl = min(rows, key=lambda row: row['pnl'])
            periods[year] = dict(**summarize(rows), maximumDrawdown=worst_drawdown['max_drawdown'],
                                 drawdownWindow=worst_drawdown, worstWindow=worst_pnl)
        else:
            periods[year] = dict(count=0, status='insufficient_mature_windows')
    return periods


def common_sessions(calendar, bars, windows, codes):
    if any(code not in windows or code not in bars for code in codes):
        raise ValueError('An ETF has no reviewed price and corporate-action interval')
    start = max(windows[code][0] for code in codes)
    end = min(windows[code][1] for code in codes)
    days = tuple(day for day in calendar if start <= day <= end)
    if len(days) < 2 or days[0] != start or days[-1] != end or days != tuple(sorted(set(days))):
        raise ValueError('No valid uninterrupted common exchange calendar')
    for code in codes:
        if any(day not in bars[code] for day in days):
            raise ValueError('An admitted common interval still has a quote gap: ' + code)
    return days


def plans_for(config, comparison, bars, events, halts, instruments):
    cases = {'reference': config['anchors'][comparison['against']], 'candidate': comparison['weights']}
    initial = Decimal(config['capitalCny'])
    plays = {
        name: partial(simulate, bars=bars, events=events, halts=halts, denominators=denominator_vector(weights),
                      initial=initial, costs=SCENARIOS[config['feeScenario']], rebalance=config['rebalance'],
                      instruments=instruments)
        for name, weights in cases.items()
    }
    return cases, initial, plays


def compare(config, comparison, *, calendar, bars, windows, events, halts, instruments):
    """Research prices, events and trading limits must already be admitted by the caller."""
    if (config['entryHorizonsYears'] != [1, 2] or Decimal(config['targetAnnualizedReturn']) != TARGET
            or config['schemaVersion'] != 1):
        raise ValueError('Unknown frozen expansion comparison policy')
    cases, initial, plays = plans_for(config, comparison, bars, events, halts, instruments)
    codes = set().union(*cases.values())
    if not codes <= instruments.keys():
        raise ValueError('Missing verified trading rules')
    days = common_sessions(calendar, bars, windows, codes)
    plans = {key: replay_report(days, play, initial, config['entryHorizonsYears'])
             for key, play in plays.items()}
    for year in config['entryHorizonsYears']:
        if plans['candidate'][year]['count'] != plans['reference'][year]['count']:
            raise ValueError('Reference and candidate maturities differ')
    return dict(name=comparison['name'], reference=comparison['against'], weights=cases,
                firstSession=str(days[0]), lastSession=str(days[-1]), sessionCount=len(days), periods=plans,
                settings=dict(capitalCny=config['capitalCny'], feeScenario=config['feeScenario'],
                              rebalance=config['rebalance'], annualTarget=config['targetAnnualizedReturn']))


def paired_worst(config, comparison, reviewed, years, *, calendar, bars, windows, events, halts, instruments):
    cases, initial, plays = plans_for(config, comparison, bars, events, halts, instruments)
    if reviewed['name'] != comparison['name'] or reviewed['weights'] != cases:
        raise ValueError('Archived comparison weights differ')
    period = reviewed['periods']['candidate'][str(years)]
    if not period['count']:
        raise ValueError('No mature window to replay')
    start, end = (date.fromisoformat(period[key]) for key in ('worstStart', 'worstEnd'))
    common = common_sessions(calendar, bars, windows, set().union(*cases.values()))
    days = tuple(day for day in common if start <= day <= end)
    if len(days) < 2 or days[0] != start or days[-1] != end:
        raise ValueError('Archived worst period falls outside the common interval')
    lines, orders, summaries = {}, {}, {}
    for key, play in plays.items():
        rows, orders[key] = play(days)
        summaries[key] = dict(metrics(rows), pnl=rows[-1]['equity'] - initial)
        peak = initial
        lines[key] = []
        for point in rows:
            peak = max(peak, point['equity'])
            lines[key].append(dict(date=point['date'], equity=point['equity'],
                                   drawdown=point['equity'] / peak - 1))
    if summaries['candidate']['pnl'] != Decimal(str(period['worstPnl'])):
        raise ValueError('Independent worst case replay differs')
    return dict(comparison=reviewed['name'], duration=years, start=start, end=end,
                lines=lines, orders=orders, summary=summaries)
