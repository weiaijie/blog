"""Reconcile final per-fold MAE from reproduced forecasts and outcomes."""
from collections import defaultdict
from math import fsum, isclose, isfinite

TARGETS = ('terminalReturn', 'maxDrawdown')
SIDES = ('baseline', 'expanded')


def error_vector(prediction, outcome):
    errors = tuple(abs(float(score)-float(actual)) for score, actual in zip(prediction, outcome, strict=True))
    if len(errors) != len(TARGETS) or not all(map(isfinite, errors)):
        raise ValueError('Expected both finite forecast errors')
    return errors


def mean_errors(errors):
    return [fsum(column)/len(errors) for column in zip(*errors, strict=True)] if errors else None


def audit_fold_errors(report, labels, forecasts):
    outcomes = {row['entryDay']:row['outcome'] for row in labels['windows'] if 'outcome' in row}
    predictions = {row['entryDay']:row['predictions'] for row in forecasts['forecasts']}
    results = {}
    for variant, group in report['comparisons'].items():
        score = group['score']
        if 'baselineMae' not in score:
            continue
        pairs = [row for row in group['coverage'] if row['reason'] is None]
        if len({row['entryDay'] for row in pairs}) != len(pairs) or len(pairs) != score['completedPairs']:
            raise ValueError(f'Paired error dates do not match the {variant} coverage')

        errors = defaultdict(list)
        for row in pairs:
            day, fold = row['entryDay'], row['fold']
            outcome = outcomes.get(day)
            prediction = predictions.get(day, {}).get(variant)
            if outcome is None or prediction is None or fold not in group['foldCoverage']:
                raise ValueError(f'Missing reproduced forecast, outcome or fold for {variant} on {day}')
            errors[fold].append({side:error_vector(prediction[side],outcome) for side in SIDES})

        folds = []
        for fold in report['folds']:
            start = fold['start']
            rows = errors[start]
            if len(rows) != group['foldCoverage'][start]['completedPairs']:
                raise ValueError(f'Paired error dates do not match the {variant} fold {start}')
            means = {side:mean_errors([row[side] for row in rows]) for side in SIDES}
            improvement = [left-right for left,right in zip(means['baseline'],means['expanded'],strict=True)] if rows else None
            folds.append(dict(start=start,end=fold['end'],pairedDays=len(rows),
                              eligibleCalendarDays=fold['eligibleCalendarDays'],
                              baselineMae=means['baseline'],expandedMae=means['expanded'],
                              meanPairedImprovement=improvement))

        days = sum(fold['pairedDays'] for fold in folds)
        if days != len(pairs) or not days:
            raise ValueError(f'Fold inventory does not match the {variant} paired error dates')
        for side in SIDES:
            name = side+'Mae'
            weighted = [fsum(fold[name][i]*fold['pairedDays'] for fold in folds if fold['pairedDays'])/days
                        for i in range(len(TARGETS))]
            if not all(isclose(value, expected, rel_tol=1e-12, abs_tol=1e-15)
                       for value, expected in zip(weighted,score[name],strict=True)):
                raise ValueError(f'Fold-weighted {name} does not reconcile for {variant}')
        results[variant] = folds
    return dict(targets=list(TARGETS),reconciledComparisons=results)


def replay_interval(differences, calendars):
    """Recreate the registered draws by walking each sampled calendar block."""
    from itertools import islice

    from numpy.random import default_rng

    from etf_research.observation_experiment import BLOCK_SESSIONS, RESAMPLES, RESAMPLE_SEED

    rng = default_rng(RESAMPLE_SEED)
    totals = [[0.0,0.0] for _ in range(RESAMPLES)]
    counts = [0]*RESAMPLES
    fold_counts = {}
    for fold, calendar in sorted(calendars.items()):
        days = tuple(calendar)
        size = len(days)
        if size<BLOCK_SESSIONS or tuple(sorted(set(days)))!=days:
            raise ValueError(f'Invalid full trading calendar for {fold}')
        entries = differences[fold]
        if not entries.keys()<=set(days):
            raise ValueError(f'Paired date outside its full trading calendar for {fold}')
        fold_counts[fold] = dict(sessions=size,pairedDays=len(entries),maskedDays=size-len(entries))
        draws = rng.integers(size,size=(RESAMPLES,(size+BLOCK_SESSIONS-1)//BLOCK_SESSIONS)).tolist()
        for index, blocks in enumerate(draws):
            positions = ((start+offset)%size for start in blocks for offset in range(BLOCK_SESSIONS))
            observed = [entries[days[pos]] for pos in islice(positions,size) if days[pos] in entries]
            counts[index] += len(observed)
            for target in range(len(TARGETS)):
                totals[index][target] += fsum(row[target] for row in observed)

    def quantile(values, p):
        position = (len(values)-1)*p
        lower = int(position)
        upper = min(lower+1,len(values)-1)
        return values[lower]+(values[upper]-values[lower])*(position-lower)

    valid = sum(count>0 for count in counts)
    interval = None
    if valid*100>=RESAMPLES*95:
        interval = []
        for target in range(len(TARGETS)):
            values = sorted(row[target]/count for row,count in zip(totals,counts,strict=True) if count)
            interval.append([quantile(values,p) for p in (.025,.975)])
    return dict(blockSessions=BLOCK_SESSIONS,resamples=RESAMPLES,seed=RESAMPLE_SEED,
                validResamples=valid,foldCalendars=fold_counts,interval=interval)


def audit_block_intervals(report, labels, forecasts, fold_calendars):
    """Check sealed interval endpoints and the principal decision independently."""
    from etf_research.observation_experiment import MIN_EVENTS, MIN_QUARTERS, MIN_TEST, PRIMARY, VARIANTS

    outcomes = {row['entryDay']:row['outcome'] for row in labels['windows'] if 'outcome' in row}
    predictions = {row['entryDay']:row['predictions'] for row in forecasts['forecasts']}
    results = {}
    for variant, group in report['comparisons'].items():
        score = group['score']
        if 'baselineMae' not in score:
            continue
        if (score['completedPairs']<MIN_TEST or score['quarters']<MIN_QUARTERS or
                ('policyActiveCount' in VARIANTS[variant] and score['independentEvents']<MIN_EVENTS)):
            raise ValueError(f'Resampling thresholds were not met for {variant}')

        differences = defaultdict(dict)
        for row in group['coverage']:
            if row['reason'] is not None:
                continue
            day,fold = row['entryDay'],row['fold']
            if day in differences[fold]:
                raise ValueError(f'Duplicate resampling date {day} for {variant}')
            predicted = predictions[day][variant]
            base,expanded = (error_vector(predicted[side],outcomes[day]) for side in SIDES)
            differences[fold][day] = tuple(left-right for left,right in zip(base,expanded,strict=True))
        if sum(map(len,differences.values()))!=score['completedPairs'] or len(differences)!=score['quarters']:
            raise ValueError(f'Resampling dates do not reconcile for {variant}')

        audit = replay_interval(differences,{fold:fold_calendars[fold] for fold in differences})
        actual,expected = audit['interval'],score['pairedImprovementInterval']
        if (actual is None)!=(expected is None) or (actual is not None and not all(
                isclose(a,b,rel_tol=1e-12,abs_tol=1e-15)
                for calculated,sealed in zip(actual,expected,strict=True)
                for a,b in zip(calculated,sealed,strict=True))):
            raise ValueError(f'Resampled improvement interval differs for {variant}')
        status = 'exploratory'
        if variant==PRIMARY:
            status = 'uncertain' if actual is None else (
                'improved' if all(low>0 for low,_ in actual) else 'not_established')
        if score['status']!=status:
            raise ValueError(f'Interval conclusion differs for {variant}')
        results[variant] = audit
    return dict(targets=list(TARGETS),reconciledComparisons=results)
