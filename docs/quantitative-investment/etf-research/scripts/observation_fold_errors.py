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
