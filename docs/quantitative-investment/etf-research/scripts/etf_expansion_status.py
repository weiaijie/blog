"""Read sealed expansion collection attempts and count the 30 scheduled sessions."""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

from collect_etf_expansion import ROOT, SERVICE, SLOTS, TIMER, registration_scope, successful
from etf_expansion_review import GRACE, period_progress
from etf_research.admission import completed_date, sessions_between
from etf_research.exchange_calendar import calendar_at
from etf_research.forward_timer import confirmed_service_activation
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha, verify_bundle


def scheduled(start):
    evidence = start.get('timerEvidence')
    if not evidence or not evidence.get('manager_clock'):
        return False
    invocation = evidence.get('manager_clock', {}).get('invocation_id')
    trigger = confirmed_service_activation(evidence, invocation, start['startedAt'], timer=TIMER, service=SERVICE)
    if trigger is None:
        return False
    local = trigger.astimezone(TZ)
    slot = SLOTS[start['phase']]
    day = date.fromisoformat(start['day'])
    nominal_day = day.toordinal() + (start['phase'] == 'register')
    return (local.date().toordinal() == nominal_day
            and (local.hour, local.minute) == (slot.hour, slot.minute))


def read_attempts(root, observed):
    by_day = defaultdict(list)
    dirs = (root / 'data/snapshots').glob('etf-expansion-*')
    for folder in sorted(dirs):
        if not (folder / 'started.json').exists():
            continue
        start = read(folder / 'started.json')
        if instant(start['startedAt']) > observed:
            continue
        day = date.fromisoformat(start['day'])
        item = dict(id=folder.name, phase=start['phase'], startedAt=start['startedAt'], scheduled=scheduled(start))
        if not (folder / 'manifest.json').exists():
            item['state'] = 'unsealed'
        else:
            verify_bundle(folder)
            result_path = folder / 'result.json'
            result = read(result_path if result_path.exists() else folder / 'failure.json')
            finished = result.get('readyAt', result.get('failedAt'))
            if instant(finished) < instant(start['startedAt']):
                raise ValueError('Expansion run finished before it started')
            if result_path.exists() and (result.get('day') != start['day'] or result.get('phase') != start['phase']
                                         or result.get('researchAdmission') is not False):
                raise ValueError('Expansion result differs from its scheduled collection scope')
            if instant(finished) > observed:
                item['state'] = 'unsealed_as_of'
            else:
                groups = []
                for stage in ('primary', 'retries'):
                    request_log = folder / stage / 'requests.json'
                    groups.append(read(request_log) if request_log.is_file() else [])
                primary, retries = groups
                requests = primary + retries
                failures = [row['name'] for row in requests if not successful(row)]
                if result_path.exists() and (result.get('tryCount') != len(requests)
                                             or result.get('failedAttempts') != failures):
                    raise ValueError('Expansion result differs from the underlying request logs')
                item.update(manifestSha256=sha(folder / 'manifest.json'),
                            state=result.get('state', 'failed'), finishedAt=finished,
                            checks=result.get('checks'), error=result.get('reason'),
                            requestCount=len(requests), retryCount=len(retries),
                            failedAttempts=failures)
        by_day[day].append(item)
    return by_day


def completed_phases(attempts, observed):
    available = set()
    for item in attempts:
        if item['scheduled'] and item['state'] == 'evidence_collected':
            closing = instant(item['finishedAt'])
            if closing <= observed:
                available.add(item['phase'])
    return available


def phase_summary(day, phase, attempts, observed):
    due_day = day + timedelta(days=phase == 'register')
    due = datetime.combine(due_day, SLOTS[phase], TZ)
    actual = [item for item in attempts if item['phase'] == phase and item['scheduled']]
    finished = [item for item in actual if item['state'] == 'evidence_collected']
    if finished:
        chosen = min(finished, key=lambda item: instant(item['finishedAt']))
        checks = chosen['checks']
        # The registration phase can finish while Shenzhen fund register coverage remains unknown.
        coverage = 'partial'
        if phase == 'close' and checks and all(value.get('marketEvidenceReady') is True
                                              for value in checks.values()):
            coverage = 'complete'
        return dict(state='captured', coverage=coverage, dueAt=due.isoformat(),
                    readyAt=chosen['finishedAt'], receipt=chosen['id'])
    if observed < due:
        state = 'upcoming'
    elif any(item['state'] == 'failed' for item in actual):
        state = 'failed'
    elif observed < due + GRACE:
        state = 'awaiting_receipt'
    elif actual:
        state = 'unsealed'
    else:
        state = 'not_captured'
    return dict(state=state, coverage=None, dueAt=due.isoformat(), readyAt=None, receipt=None)


def status(root, observed, *, include_reviews=True):
    if observed.utcoffset() is None:
        raise ValueError('Status requires a timestamp with offset')
    by_day = read_attempts(root, observed)
    first = next((day for day in sorted(by_day)
                  if completed_phases(by_day[day], observed) == set(SLOTS)), None)
    config = read(root / 'config/etf_expansion.json')
    calendar = calendar_at(root, observed)
    coverage = date(max(map(int, calendar.ranges)), 12, 31)
    through = min(completed_date(observed), coverage)
    if first is None:
        days = []
    else:
        days = sessions_between(calendar.ranges, first, through)[:config['runDays']]
    ledger = {
        str(day): dict(day=str(day), phases={phase: phase_summary(day, phase, by_day[day], observed) for phase in SLOTS})
        for day in days
    }
    periods = []
    interval = config['reviewEveryDays']
    for i in range(0, len(days), interval):
        cohort = days[i:i + interval]
        period = i // interval + 1
        sessions = [str(day) for day in cohort]
        item = dict(review=period, sessions=sessions,
                    schedulePairs=sum(completed_phases(by_day[day], observed) == set(SLOTS) for day in cohort))
        if include_reviews:
            progress = period_progress(root, period, sessions, ledger, observed, interval)
            item['reviewStatus'] = {key: value for key, value in progress.items() if key != 'report'}
        periods.append(item)
    latest_close = next((day for day in sorted(by_day, reverse=True)
                         if day <= through and any(item['scheduled'] and item['phase'] == 'close'
                                                   for item in by_day[day])), None)
    latest_scheduled = None
    if latest_close is not None:
        latest_phases = {phase: phase_summary(latest_close, phase, by_day[latest_close], observed)
                         for phase in SLOTS}
        close_id = latest_phases['close']['receipt']
        register_id = latest_phases['register']['receipt']
        details = next((item['checks'] for item in by_day[latest_close] if item['id'] == close_id), None)
        register = next((item['checks'] for item in by_day[latest_close] if item['id'] == register_id), None)
        latest_scheduled = dict(day=str(latest_close), phases=latest_phases, closeChecks=details,
                                registerChecks=registration_scope(register) if register is not None else None)
    return dict(observedAt=observed.isoformat(), firstScheduledDay=str(first) if first else None,
                latestScheduledSession=latest_scheduled,
                targetTradingDays=config['runDays'], calendarVerifiedThrough=str(coverage),
                tradingDaysInWindow=len(days),
                scheduledPairs=sum(completed_phases(by_day[day], observed) == set(SLOTS) for day in days),
                calendarSha256=calendar.digest, weeklyPeriods=periods, sessionLedger=list(ledger.values()),
                attemptsByDay={str(day): by_day[day] for day in sorted(by_day)},
                scope='Collection-clock status. Separate reviewed evidence determines backtest admission.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', type=instant, default=datetime.now(timezone.utc))
    options = parser.parse_args()
    if options.as_of > datetime.now(timezone.utc):
        parser.error('--as-of cannot be in the future')
    print(json.dumps(status(ROOT, options.as_of), ensure_ascii=False, indent=2))
