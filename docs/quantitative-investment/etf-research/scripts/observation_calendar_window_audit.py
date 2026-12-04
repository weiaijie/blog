"""Reconcile the calendar capacity of the pre-registered five-session holdouts."""
from datetime import date, timedelta

from observation_evaluation_status import latest_evaluation
from observation_out_of_sample import calendar_plan
from observation_status import expected_days
from seal_observation_decision import first_archive
from etf_research.exchange_calendar import calendar_at
from etf_research.observation_experiment import HORIZON, MIN_TEST, holdouts
from etf_research.policy_events import TZ, instant


def window_counts(root, origin, observed):
    intervals = holdouts(origin)
    plan = calendar_plan(root,origin,observed)
    rows = []
    for start,end in [(origin,intervals[0][0]),*intervals]:
        sessions, unknown = expected_days(root,start,end-timedelta(days=1),observed=observed)
        tails = list(sessions[-(HORIZON-1):])
        inside = [(entry,sessions[index+HORIZON-1])
                  for index,entry in enumerate(sessions[:max(0,len(sessions)-HORIZON+1)])]
        if start in plan:
            configured = plan[start]
            registered = [(window.entry,window.last) for window in configured['windows']]
            if registered != inside or configured['unknownYear'] != unknown:
                raise ValueError(f'Independent window count disagrees with the registered holdout {start}')
        rows.append(dict(
            role='initial_training' if start==origin else 'out_of_sample',
            startOn=str(start), endBefore=str(end), calendarMissingYear=unknown,
            verifiedSessions=len(sessions), knownThrough=str(sessions[-1]) if sessions else None,
            withinRangeWindows=len(inside),
            lastWhollyKnownEntry=str(inside[-1][0]) if inside else None,
            crossBoundaryEntries=list(map(str,tails)) if unknown is None else [],
            unresolvedTailEntries=list(map(str,tails)) if unknown is not None else []))
    return rows


def audit(root, store, observed):
    origin = first_archive(root,store,observed)
    result = dict(schemaVersion=1,asOf=observed.astimezone(TZ).isoformat(),studyOrigin=origin)
    if origin is None:
        return dict(result,status='observation_origin_pending',intervals=[])
    start = date.fromisoformat(origin['date'])
    intervals = window_counts(root,start,observed)
    holdout_rows = intervals[1:]
    known = all(row['calendarMissingYear'] is None for row in holdout_rows)
    upper = sum(row['withinRangeWindows'] for row in holdout_rows) if known else None
    evaluation,_ = latest_evaluation(root,store,observed)
    record = None
    if evaluation is not None and evaluation[1]['studyOrigin']==origin:
        receipt,report = evaluation
        earlier = window_counts(root,start,instant(report['asOf']))[1:]
        expected = [(row['startOn'],row['endBefore'],row['withinRangeWindows'],row['calendarMissingYear'])
                    for row in earlier]
        actual = [(row['start'],row['end'],row['eligibleCalendarDays'],row['missingCalendarYear'])
                  for row in report['folds']]
        if actual!=expected:
            raise ValueError('Published fold capacity differs from its original exchange calendar')
        record = dict(archiveSha256=receipt['archiveSha256'],assessedAt=report['asOf'],matchedFolds=len(earlier))
    return dict(result,status='verified' if known else 'calendar_incomplete',
                calendarSha256=calendar_at(root,observed).digest,intervals=intervals,
                pairCalendarUpperBound=upper,requiredPairedDays=MIN_TEST,assessment=record)
