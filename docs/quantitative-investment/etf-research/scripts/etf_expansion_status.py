"""Read sealed expansion collection attempts and count the 30 scheduled sessions."""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

from collect_etf_expansion import ROOT, SERVICE, SLOTS, TIMER, registration_scope, successful
from etf_expansion_day import day_evidence, price_followup
from etf_expansion_review import GRACE, period_progress
from etf_research.admission import completed_date, sessions_between
from etf_research.archived_bundle import verify_archived_bundle
from etf_research.exchange_calendar import calendar_at
from etf_research.forward_timer import confirmed_service_activation
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha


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


def terminal_path(folder):
    candidates = [folder / name for name in ('result.json', 'failure.json') if (folder / name).is_file()]
    if len(candidates) != 1:
        raise ValueError('An expansion receipt must have exactly one terminal record')
    return candidates[0]


def pending_terminal(folder, observed, started):
    pending = []
    for name, timestamp in (('result', 'readyAt'), ('failure', 'failedAt')):
        path = folder / (name + '.json')
        if path.is_file():
            try:
                written = instant(read(path)[timestamp])
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
            if started <= written <= observed:
                pending.append(name)
    return 'conflicting' if len(pending) == 2 else next(iter(pending), None)


def sealed_attempt(folder, start, observed):
    verify_archived_bundle(folder)
    path = terminal_path(folder)
    success = path.name == 'result.json'
    result = read(path)
    finished = result['readyAt' if success else 'failedAt']
    end = instant(finished)
    admission = result.get('researchAdmission', False if not success else None)
    if end < instant(start['startedAt']) or admission is not False:
        raise ValueError('Invalid expansion result time or admission scope')
    if success and (result.get('day') != start['day'] or result.get('phase') != start['phase']
                    or result.get('state') != 'evidence_collected'):
        raise ValueError('Expansion result differs from its scheduled collection scope')
    if end > observed:
        return dict(state='unsealed_as_of')
    logs = [folder / stage / 'requests.json' for stage in ('primary', 'retries')]
    primary, retries = (read(log) if log.is_file() else [] for log in logs)
    requests = primary + retries
    failures = [row['name'] for row in requests if not successful(row)]
    if success and (result.get('tryCount') != len(requests) or result.get('failedAttempts') != failures):
        raise ValueError('Expansion result differs from the underlying request logs')
    return dict(manifestSha256=sha(folder / 'manifest.json'),
                state='evidence_collected' if success else 'failed', finishedAt=finished,
                checks=result.get('checks'), error=result.get('reason'), requestCount=len(requests),
                retryCount=len(retries), failedAttempts=failures)


def read_attempts(root, observed, *, target_day=None):
    by_day = defaultdict(list)
    prefix = 'etf-expansion-' if target_day is None else f'etf-expansion-{target_day}-'
    dirs = (root / 'data/snapshots').glob(prefix + '*')
    for folder in sorted(dirs):
        if not (folder / 'started.json').is_file():
            continue
        try:
            start = read(folder / 'started.json')
            started = instant(start['startedAt'])
            day = date.fromisoformat(start['day'])
            phase = start['phase']
            if phase not in SLOTS:
                continue
            proven = scheduled(start)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            # A partial start record gives no trustworthy historical timestamp.
            continue
        if started > observed or (target_day is not None and day != target_day):
            continue
        item = dict(id=folder.name, phase=phase, startedAt=start['startedAt'], scheduled=proven)
        if not item['scheduled'] and start.get('timerEvidence') is not None:
            item['triggerVerification'] = 'timer_unverified'
        if not (folder / 'manifest.json').is_file():
            item['state'] = 'unsealed'
            pending = pending_terminal(folder, observed, started)
            if pending is not None:
                item['pendingTerminal'] = pending
        else:
            try:
                item.update(sealed_attempt(folder, start, observed))
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
                # A broken seal cannot count. Keep otherwise valid days visible for diagnosis.
                item.update(state='invalid_receipt', integrityError=type(error).__name__)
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
    elif any(item['state'] == 'invalid_receipt' for item in actual):
        state = 'invalid_receipt'
    elif observed < due + GRACE:
        state = 'awaiting_receipt'
    elif actual:
        state = 'unsealed'
    else:
        state = 'not_captured'
    return dict(state=state, coverage=None, dueAt=due.isoformat(), readyAt=None, receipt=None)


class InvalidTradingDay(ValueError):
    """A requested day lies outside the independently verified trading calendar."""


def session_view(root, day, attempts, observed):
    phases = {phase: phase_summary(day, phase, attempts, observed) for phase in SLOTS}
    receipts = {item['id']: item for item in attempts}
    close = receipts.get(phases['close']['receipt'])
    register = receipts.get(phases['register']['receipt'])
    followup = price_followup(root, str(day), close, observed)
    result = dict(day=str(day), phases=phases,
                  closeChecks=close['checks'] if close else None,
                  registerChecks=registration_scope(register['checks']) if register else None,
                  evidence=day_evidence(root, str(day), phases, close, register, followup, observed))
    if followup is not None:
        result['priceFollowup'] = followup
    return result


def daily_status(root, day, observed):
    if observed.utcoffset() is None:
        raise ValueError('Status requires a timestamp with offset')
    calendar = calendar_at(root, observed)
    if (day > observed.astimezone(TZ).date() or str(day.year) not in calendar.ranges
            or not sessions_between(calendar.ranges, day, day)):
        raise InvalidTradingDay(day.isoformat())
    attempts = read_attempts(root, observed).get(day, [])
    return dict(observedAt=observed.isoformat(), **session_view(root, day, attempts, observed), attempts=attempts)


def calendar_plan(calendar, coverage, config, first, latest):
    start = first
    basis = 'confirmed' if first is not None else 'not_started'
    if (first is None and latest is not None and latest['phases']['close']['state'] == 'captured'
            and latest['phases']['register']['state'] in ('upcoming', 'awaiting_receipt', 'unsealed')):
        start = date.fromisoformat(latest['day'])
        basis = 'awaiting_registration'

    target = config['runDays']
    interval = config['reviewEveryDays']
    sessions = sessions_between(calendar.ranges, start, coverage)[:target] if start is not None else ()
    targets = []
    for offset in range(0, target, interval):
        cohort = sessions[offset:offset + interval]
        end = cohort[-1] if len(cohort) == interval else None
        due = datetime.combine(end + timedelta(days=1), SLOTS['register'], TZ) if end is not None else None
        targets.append(dict(period=offset // interval + 1, sessions=[str(day) for day in cohort],
                            endDay=end.isoformat() if end is not None else None,
                            registerDueAt=due.isoformat() if due is not None else None))
    return dict(basis=basis, startDay=start.isoformat() if start is not None else None,
                verifiedThrough=coverage.isoformat(), targetTradingDays=target,
                plannedSessions=[str(day) for day in sessions],
                awaitingCalendarDays=target-len(sessions) if start is not None else None,
                reviewTargets=targets)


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
    views = {day: session_view(root, day, by_day[day], observed) for day in days}
    ledger = {
        str(day): {field: entry[field] for field in ('day', 'phases', 'evidence')}
        for day, entry in views.items()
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
        latest_scheduled = views.get(latest_close)
        if latest_scheduled is None:
            latest_scheduled = session_view(root, latest_close, by_day[latest_close], observed)
    return dict(observedAt=observed.isoformat(), firstScheduledDay=str(first) if first else None,
                latestScheduledSession=latest_scheduled,
                targetTradingDays=config['runDays'], calendarVerifiedThrough=str(coverage),
                tradingDaysInWindow=len(days),
                scheduledPairs=sum(completed_phases(by_day[day], observed) == set(SLOTS) for day in days),
                calendarSha256=calendar.digest,
                calendarPlan=calendar_plan(calendar, coverage, config, first, latest_scheduled),
                weeklyPeriods=periods, sessionLedger=list(ledger.values()),
                attemptsByDay={str(day): by_day[day] for day in sorted(by_day)},
                scope='Collection-clock status. Separate reviewed evidence determines backtest admission.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', type=instant, default=datetime.now(timezone.utc))
    options = parser.parse_args()
    if options.as_of > datetime.now(timezone.utc):
        parser.error('--as-of cannot be in the future')
    print(json.dumps(status(ROOT, options.as_of), ensure_ascii=False, indent=2))
