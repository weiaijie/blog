"""Reconcile the registered calendar and surviving samples at an assessment cutoff."""

from collections import Counter
from datetime import date

from observation_calendar_window_audit import window_counts
from observation_out_of_sample import VARIANT_NAMES, calendar_plan
from observation_sample_ledger import assessment_by_day
from etf_research.observation_decision_receipt import deadline
from etf_research.policy_events import instant


def fold_sample_accounting(root, report):
    observed = instant(report['asOf'])
    origin = report['studyOrigin']
    if origin is None:
        return dict(cutoffAt=report['asOf'],status='observation_origin_pending',folds=[])
    start = date.fromisoformat(origin['date'])
    plan = calendar_plan(root,start,observed)
    calendar = window_counts(root,start,observed)[1:]
    assessments, counts = assessment_by_day(report)
    expected_entries = set()
    output = []
    if len(report['folds'])!=len(plan):
        raise ValueError('Assessment does not list every registered holdout fold')

    def due(days):
        return [str(day) for day in days if deadline(day)<=observed]

    for boundary, assessed in zip(calendar,report['folds'],strict=True):
        fold = boundary['startOn']
        registered = plan[date.fromisoformat(fold)]
        entries = {str(window.entry):window for window in registered['windows'] if window.cutoff<=observed}
        cross = due(map(date.fromisoformat,boundary['crossBoundaryEntries']))
        unresolved = due(map(date.fromisoformat,boundary['unresolvedTailEntries']))
        verified = due(registered['calendar'])
        if (sorted([*entries,*cross,*unresolved])!=verified
                or assessed['start']!=fold or assessed['end']!=boundary['endBefore']
                or assessed['eligibleCalendarDays']!=boundary['withinRangeWindows']
                or assessed['missingCalendarYear']!=boundary['calendarMissingYear']
                or assessed['observedDecisionDays']!=len(entries)):
            raise ValueError('Assessment denominator differs from the registered calendar for '+fold)
        expected_entries.update(entries)
        groups = {}
        for name in VARIANT_NAMES:
            missing = Counter()
            paired = []
            holding_days = set()
            for day,window in entries.items():
                item = assessments.get(day,{}).get(name)
                if item is None or item['fold']!=fold or item['lastSession']!=str(window.last):
                    raise ValueError(f'Missing or inconsistent {name} assessment window on {day}')
                if item['reason'] is None:
                    paired.append(day)
                    holding_days.update(window.sessions)
                else:
                    missing[item['reason']] += 1
            published = report['comparisons'][name]['foldCoverage'][fold]['completedPairs']
            if published!=len(paired):
                raise ValueError(f'{name} paired coverage differs for {fold}')
            groups[name] = dict(pairedDays=paired, distinctPairedHoldingDays=len(holding_days),
                                exclusions=dict(sorted(missing.items())))
        output.append(dict(startOn=fold,endBefore=boundary['endBefore'],calendarMissingYear=boundary['calendarMissingYear'],
                           verifiedDueDays=len(verified),eligibleDueEntries=list(entries),
                           crossBoundaryDueEntries=cross,unresolvedTailDueEntries=unresolved,comparisons=groups))
    if set(assessments)!=expected_entries:
        raise ValueError('Assessment contains dates outside eligible windows at its cutoff')
    state = 'calendar_incomplete' if any(row['calendarMissingYear'] is not None for row in output) else 'verified'
    return dict(cutoffAt=report['asOf'],status=state,folds=output,pairedTotals=counts)


def verify_midterm_denominator(accounting, midterm):
    for variant, published in midterm['comparisons'].items():
        counts = Counter()
        for fold in accounting['folds']:
            counts.update(fold['comparisons'][variant]['exclusions'])
        totals = accounting['pairedTotals'][variant]
        if dict(counts)!=published['exclusions'] or any(published[key]!=value for key,value in totals.items()):
            raise ValueError('Midterm sample counts differ for '+variant)
