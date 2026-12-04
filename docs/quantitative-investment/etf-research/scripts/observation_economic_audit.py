"""Reconcile the registered nonoverlapping economy comparison from original rows."""
from decimal import Decimal

from etf_research.baselines import SCENARIOS
from etf_research.observation_experiment import label_floor
from etf_research.policy_events import instant


BOOKS = {'fixed_50_50':'stock_bond_50_50', 'bond_only':'bond_100'}
CASH_FIELDS = ('endingCash','availableCash','dividendReceivable')
EFFECT_FIELDS = ('terminalReturn','maxDrawdown','commission','slippage')
METRICS = (*EFFECT_FIELDS,*CASH_FIELDS)


def selected_windows(schedule, cutoff):
    selected = {}
    for phase in schedule.values():
        held_until = None
        for window in phase['windows']:
            if held_until is not None and window.entry<=held_until:
                continue
            held_until = window.last
            if label_floor(window)<=cutoff:
                selected[str(window.entry)] = str(window.last)
    return selected


def checked_outcome(label):
    orders = label['orders']
    return dict({name:label.get(name) for name in METRICS}, orders=orders,
                unfilledOrders=sum(order['filled']<order['requested'] for order in orders.values()))


def means(outcomes):
    summary = {}
    for field in METRICS:
        amounts = [Decimal(outcome[field]) for outcome in outcomes if outcome[field] is not None]
        summary[field] = str(sum(amounts)/len(amounts)) if amounts else None
        if field in CASH_FIELDS:
            summary[field+'KnownWindows'] = len(amounts)
    summary['windowsWithUnfilledOrders'] = sum(row['unfilledOrders']>0 for row in outcomes)
    return summary


def paired_effects(matches, outcomes):
    changed_allocations = sum(row['choices']['baseline']!=row['choices']['expanded'] for row in matches)
    scenarios = {}
    for scenario in SCENARIOS:
        windows = []
        for entry, result in zip(matches,outcomes,strict=True):
            baseline, expanded = (result[book][scenario] for book in ('baseline','expanded'))
            differences = {field:Decimal(expanded[field])-Decimal(baseline[field]) for field in EFFECT_FIELDS}
            windows.append(dict(entryDay=entry['entryDay'],allocationChanged=entry['choices']['baseline']!=entry['choices']['expanded'],
                                changes={field:str(value) for field,value in differences.items()}))
        returns = [Decimal(row['changes']['terminalReturn']) for row in windows]
        means = {field:str(sum(Decimal(row['changes'][field]) for row in windows)/len(windows)) for field in EFFECT_FIELDS}
        scenarios[scenario] = dict(meanChanges=means, higherReturnWindows=sum(value>0 for value in returns),
                                   lowerReturnWindows=sum(value<0 for value in returns),
                                   equalReturnWindows=sum(value==0 for value in returns),windows=windows)
    return dict(allocationChangedWindows=changed_allocations,scenarios=scenarios)


def audit_economic_windows(report, labels, forecasts, schedule):
    cutoff = instant(report['asOf'])
    selected = selected_windows(schedule, cutoff)
    label_by_day = {row['entryDay']:row for row in labels['windows'] if 'economicOutcomes' in row}
    forecast_by_day = {row['entryDay']:row for row in forecasts['forecasts']}
    verified = {}
    for variant, group in report['comparisons'].items():
        economics = group['economics']
        if 'averages' not in economics:
            continue
        matches = economics['windows']
        days = [row['entryDay'] for row in matches]
        gaps = set(economics['gaps'])
        if (not matches or len(set(days))!=len(days) or bool(set(days)&gaps) or
                set(days)|gaps!=set(selected) or economics['selectedWindows']!=len(selected) or
                economics['matchedWindows']!=len(matches)):
            raise ValueError(f'Economic window inventory differs for {variant}')

        coverage = {row['entryDay']:row for row in group['coverage']}
        collected = []
        for row in matches:
            day = row['entryDay']
            if row['lastSession']!=selected[day]:
                raise ValueError(f'Economic holding sessions differ for {variant} on {day}')
            evidence, forecast = label_by_day[day], forecast_by_day[day]
            proof = coverage[day]
            if (proof['reason'] is not None or
                    evidence['archiveSha256']!=row['labelArchiveSha256'] or
                    proof['labelArchiveSha256']!=evidence['archiveSha256'] or
                    proof['forecastArchiveSha256']!=forecast['archiveSha256']):
                raise ValueError(f'Economic archive references differ for {variant} on {day}')
            prediction = forecast['predictions'][variant]
            allocations = dict(BOOKS, **{
                model:(BOOKS['fixed_50_50'] if prediction[model][0]>0 else BOOKS['bond_only'])
                for model in ('baseline','expanded')
            })
            if row['choices'] != allocations:
                raise ValueError(f'Economic allocation differs for {variant} on {day}')
            outcomes = {
                book:{scenario:checked_outcome(evidence['economicOutcomes'][allocation][scenario])
                      for scenario in SCENARIOS}
                for book,allocation in allocations.items()
            }
            if row['outcomes'] != outcomes:
                raise ValueError(f'Economic costs, marks or cash differ for {variant} on {day}')
            collected.append(outcomes)
        averages = {book:{scenario:means([row[book][scenario] for row in collected])
                          for scenario in SCENARIOS} for book in collected[0]}
        if averages != economics['averages']:
            raise ValueError(f'Economic summary does not reconcile for {variant}')
        verified[variant] = dict(selectedWindows=len(selected),matchedWindows=len(matches),
                                 missingWindows=len(gaps),checkedOutcomes=len(matches)*len(averages)*len(SCENARIOS),
                                 pairedEffects=paired_effects(matches,collected))
    return dict(reconciledComparisons=verified)
