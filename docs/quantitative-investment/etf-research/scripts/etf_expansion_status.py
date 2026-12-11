"""Read sealed expansion collection attempts and count the 30 scheduled sessions."""
import argparse
from collections import defaultdict
from datetime import date, datetime, timezone
import json
from pathlib import Path

from collect_etf_expansion import ROOT, SERVICE, SLOTS, TIMER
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
            if instant(finished) > observed:
                item['state'] = 'unsealed_as_of'
            else:
                item.update(manifestSha256=sha(folder / 'manifest.json'),
                            state=result.get('state', 'failed'), finishedAt=finished,
                            checks=result.get('checks'), error=result.get('reason'),
                            failedAttempts=result.get('failedAttempts', []))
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


def status(root, observed):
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
    periods = []
    for i in range(0, len(days), config['reviewEveryDays']):
        cohort = days[i:i + config['reviewEveryDays']]
        periods.append(dict(review=i // config['reviewEveryDays'] + 1, sessions=[str(day) for day in cohort],
                            schedulePairs=sum(completed_phases(by_day[day], observed) == set(SLOTS)
                                              for day in cohort)))
    return dict(observedAt=observed.isoformat(), firstScheduledDay=str(first) if first else None,
                targetTradingDays=config['runDays'], calendarVerifiedThrough=str(coverage),
                tradingDaysInWindow=len(days),
                scheduledPairs=sum(completed_phases(by_day[day], observed) == set(SLOTS) for day in days),
                weeklyPeriods=periods,
                attemptsByDay={str(day): by_day[day] for day in sorted(by_day)},
                scope='Collection-clock status. Separate reviewed evidence determines backtest admission.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', type=instant, default=datetime.now(timezone.utc))
    options = parser.parse_args()
    if options.as_of > datetime.now(timezone.utc):
        parser.error('--as-of cannot be in the future')
    print(json.dumps(status(ROOT, options.as_of), ensure_ascii=False, indent=2))
