"""Read-only coverage of the first registered training cohort."""

from collections import Counter
from datetime import date, timedelta

from observation_labels import label_window
from observation_status import expected_days
from seal_observation_decision import first_archive
from train_observation_models import admitted_row, fold_cutoff
from etf_research.observation_decision_receipt import deadline
from etf_research.observation_experiment import MIN_TRAIN, VARIANTS, holdouts
from etf_research.policy_events import TZ


def training_coverage(root, store, observed):
    origin = first_archive(root, store, observed)
    result = dict(schemaVersion=1, asOf=observed.isoformat(), studyOrigin=origin,
                  minimumTrainingDays=MIN_TRAIN, rows=[], comparisons={})
    if origin is None:
        return dict(result, status='observation_origin_pending')
    start = date.fromisoformat(origin['date'])
    first_fold, _ = holdouts(start)[0]
    freeze = fold_cutoff(first_fold)
    visible = min(observed, freeze)
    # Receipts at the preview instant are visible. The registered fit still
    # uses an exclusive training cutoff once the fold starts.
    cutoff = min(freeze, observed + timedelta(microseconds=1))
    through = min(first_fold-timedelta(days=1), visible.astimezone(TZ).date())
    scheduled, unknown_year = expected_days(root, start, through, observed=visible)
    for entry in scheduled:
        if deadline(entry) > visible:
            continue
        day = str(entry)
        try:
            window = label_window(root, entry, visible)
        except (OSError, ValueError):
            result['rows'].append(dict(entryDay=day, reason='holding_calendar_unverified'))
            continue
        if window.last >= first_fold:
            result['rows'].append(dict(entryDay=day, reason='holding_window_crosses_fold',
                                       lastSession=str(window.last)))
            continue
        try:
            row, problem = admitted_row(root, store, entry, window, origin, cutoff, observed)
        except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as error:
            row, problem = None, dict(reason='training_evidence_invalid', errorType=type(error).__name__)
        if row is None:
            if problem['reason'] == 'label_evidence_complete':
                # A label at the exclusive preview bound is still one microsecond in the future.
                problem = dict(reason='label_after_preview_cutoff')
            result['rows'].append(dict(entryDay=day, lastSession=str(window.last), **problem))
        else:
            result['rows'].append(dict(entryDay=day, lastSession=row['lastSession'], reason=None,
                                       labelReadyAt=row['labelReadyAt'],
                                       decisionArchiveSha256=row['decisionArchiveSha256'],
                                       labelArchiveSha256=row['labelArchiveSha256'],
                                       available=[key for key, vector in row['vectors'].items() if vector is not None]))
    admitted = [row for row in result['rows'] if row['reason'] is None]
    for group in VARIANTS:
        count = sum(group in row['available'] for row in admitted)
        result['comparisons'][group] = dict(readyTrainingDays=count, remainingDays=max(0, MIN_TRAIN-count))
    return dict(result, status='preview' if observed < freeze else 'first_fold_cutoff_elapsed',
                firstFoldStart=str(first_fold), trainingCutoff=freeze.isoformat(),
                calendarUnknownYear=unknown_year, checkedDecisionDays=len(result['rows']),
                admittedBaselineDays=len(admitted),
                exclusions=dict(Counter(row['reason'] for row in result['rows'] if row['reason'])))
