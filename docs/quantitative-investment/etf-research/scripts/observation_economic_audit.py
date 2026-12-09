"""Reconcile the registered nonoverlapping economy comparison from original rows."""
from decimal import Decimal

from observation_labels import EVIDENCE_ERRORS
from observation_out_of_sample import audit_outcome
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


def audit_economic_coverage(report, labels, selected, gates):
    """Account for every due nonoverlapping window, even when no average is published."""
    restored = {row['entryDay']: row for row in labels['windows'] if 'economicOutcomes' in row}
    groups = {}
    for variant, group in report['comparisons'].items():
        covered = {row['entryDay']: row for row in group['coverage']}
        matches, gaps = [], {}
        for day, last in sorted(selected.items()):
            row = covered.get(day)
            if row is None or row['lastSession'] != last or not row['nonoverlapSelected']:
                raise ValueError(f'Missing registered economic window for {variant} on {day}')
            if not row.get('forecastArchiveSha256'):
                gaps[day] = 'paired_forecast_missing'
                continue
            reason = row['reason']
            if reason is not None and reason != 'label_outcome_unverified':
                if not reason.startswith('label_'):
                    raise ValueError(f'Inconsistent economic label gap for {variant} on {day}')
                gaps[day] = reason
                continue
            evidence = restored.get(day)
            if evidence is None or evidence['archiveSha256'] != row['labelArchiveSha256']:
                raise ValueError(f'Missing restored economic label for {variant} on {day}')
            try:
                for allocation in BOOKS.values():
                    for fee in SCENARIOS:
                        audit_outcome(evidence['economicOutcomes'][allocation][fee])
            except EVIDENCE_ERRORS:
                gaps[day] = 'economic_outcome_unverified'
            else:
                if reason is not None:
                    raise ValueError(f'Economic label gap disagrees with restored outcomes for {variant} on {day}')
                matches.append(day)

        economics = group['economics']
        if (economics['selectedWindows'] != len(selected) or economics['matchedWindows'] != len(matches)
                or economics['gaps'] != gaps):
            raise ValueError(f'Economic coverage does not reconcile for {variant}')
        gate = gates['comparisons'][variant]
        eligible = gate['publishesMetrics'] or gate['status'] == 'insufficient_samples'
        blocked = eligible and 'economic_outcome_unverified' in gaps.values()
        publishes = eligible and not blocked and bool(matches)
        fields = {'windows', 'averages'}
        if (economics.get('status') != ('economic_evidence_unverified' if blocked else None)
                or fields.intersection(economics) != (fields if publishes else set())):
            raise ValueError(f'Economic publication does not follow the verified coverage for {variant}')
        if publishes and [row['entryDay'] for row in economics['windows']] != matches:
            raise ValueError(f'Published economic matches differ for {variant}')
        groups[variant] = dict(selectedWindows=len(selected), matchedWindows=len(matches),
                               matchedDays=matches, gaps=gaps, publishesEconomics=publishes)
    return dict(comparisons=groups)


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
