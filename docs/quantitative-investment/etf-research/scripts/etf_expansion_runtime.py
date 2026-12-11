"""Read current systemd expansion state without changing the archival status clock."""

from datetime import datetime, timedelta, timezone
import re
import subprocess

from collect_etf_expansion import SERVICE, SLOTS, TIMER
from etf_expansion_status import read_attempts
from etf_research.admission import sessions_between
from etf_research.exchange_calendar import calendar_at
from etf_research.policy_events import TZ
from etf_research.publication import read
from observation_runtime_health import parse_units, stamp


FIELDS = ('Id', 'LoadState', 'ActiveState', 'SubState', 'UnitFileState', 'Unit', 'LastTriggerUSec',
          'NextElapseUSecRealtime', 'InvocationID', 'ExecMainPID', 'ExecMainStartTimestamp',
          'ExecMainExitTimestamp', 'Result')


def read_units():
    args = ['systemctl', '--user', '--timestamp=unix', 'show']
    args.extend('--property=' + name for name in FIELDS)
    return parse_units(subprocess.check_output([*args, TIMER, SERVICE], encoding='utf-8', timeout=8))


def iso(value):
    return value.isoformat() if value is not None else None


def trigger_status(root, activated, service, observed):
    local = activated.astimezone(TZ)
    phase = next((name for name, slot in SLOTS.items()
                  if (local.hour, local.minute) == (slot.hour, slot.minute)), None)
    day = local.date() - timedelta(days=phase == 'register') if phase else None
    base = dict(day=iso(day), phase=phase, triggeredAt=iso(activated), attempt=None)
    if phase is None:
        return dict(base, state='outside_slot')

    attempts = read_attempts(root, observed, target_day=day).get(day, [])
    triggered_second = int(activated.timestamp())
    matched = []
    for attempt in attempts:
        if attempt['phase'] != phase or not attempt['scheduled']:
            continue
        started = read(root / 'data/snapshots' / attempt['id'] / 'started.json')
        evidence = started['timerEvidence']['manager_clock']
        if evidence['last_trigger_usec'] // 1_000_000 == triggered_second:
            matched.append((attempt, evidence['invocation_id']))
    if len(matched) > 1:
        return dict(base, state='uncorrelated')

    started = service['startedAt']
    running = service['activeState'] in ('activating', 'active') and service['hasProcess']
    correlated_clock = started is not None and activated <= started < activated + timedelta(minutes=1)
    if not matched:
        if running and correlated_clock:
            return dict(base, state='awaiting_started_record')
        if correlated_clock and service['result'] == 'success' and service['exitedAt'] is not None:
            calendar = calendar_at(root, observed)
            if str(day.year) in calendar.ranges and not sessions_between(calendar.ranges, day, day):
                return dict(base, state='exchange_closed')
        return dict(base, state='uncorrelated')

    attempt, invocation = matched[0]
    base.update(attempt=attempt['id'], attemptState=attempt['state'])
    if 'pendingTerminal' in attempt:
        base['pendingTerminal'] = attempt['pendingTerminal']
    if attempt['state'] == 'evidence_collected':
        return dict(base, state='captured')
    if attempt['state'] == 'failed':
        return dict(base, state='exited_failed')
    if service['invocationId'] != invocation:
        return dict(base, state='uncorrelated')
    if running:
        return dict(base, state='running')
    if service['activeState'] == 'failed' or (service['exitedAt'] is not None and service['result'] != 'success'):
        return dict(base, state='exited_failed')
    if service['exitedAt'] is not None or service['activeState'] == 'inactive':
        return dict(base, state='exited_unsealed')
    return dict(base, state='uncorrelated')


def runtime_status(root, *, clock=lambda: datetime.now(timezone.utc)):
    try:
        units = read_units()
        timer, service = units[TIMER], units[SERVICE]
        if timer['LoadState'] != 'loaded' or service['LoadState'] != 'loaded' or timer['Unit'] != SERVICE:
            raise ValueError('Expansion systemd timer or service is unavailable')
        activated = stamp(timer.get('LastTriggerUSec'))
        upcoming = stamp(timer.get('NextElapseUSecRealtime'))
        started = stamp(service.get('ExecMainStartTimestamp'))
        exited = stamp(service.get('ExecMainExitTimestamp'))
        invocation = service.get('InvocationID')
        if not invocation or not re.fullmatch(r'[0-9a-f]{32}', invocation) or invocation == '0' * 32:
            invocation = None
        observed = clock()
        if any(stamp > observed for stamp in (activated, started, exited) if stamp is not None):
            raise ValueError('Expansion manager reported a future clock')
        current = dict(activeState=service['ActiveState'], subState=service['SubState'], invocationId=invocation,
                       startedAt=started, exitedAt=exited, result=service.get('Result'),
                       hasProcess=int(service.get('ExecMainPID') or '0') > 0)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return dict(state='unavailable', observedAt=iso(clock()), timer=None, service=None, latestTrigger=None)

    latest = trigger_status(root, activated, current, observed) if activated is not None else None
    current.update(startedAt=iso(started), exitedAt=iso(exited))
    current.pop('hasProcess')
    return dict(state='observed', observedAt=iso(observed),
                timer=dict(activeState=timer['ActiveState'], enabled=timer.get('UnitFileState') == 'enabled',
                           lastTriggerAt=iso(activated), nextTriggerAt=iso(upcoming)),
                service=current, latestTrigger=latest)
