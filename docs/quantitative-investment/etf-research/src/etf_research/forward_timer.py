"""Read and verify the daily timer activation from systemd's user manager."""
from datetime import datetime, timedelta, timezone
import re
import subprocess

from .observation_slots import BUS, MANAGER, TIMER_INTERFACE, query, trigger_instant
from .policy_events import instant

DAILY_TIMER = 'etf-research-daily.timer'
DAILY_SERVICE = 'etf-research-daily.service'


def unit_path(name, run_query):
    reply = run_query(['call', BUS, MANAGER, BUS + '.Manager', 'GetUnit', 's', name])
    if len(reply) != 2 or reply[0] != 'o' or not reply[1].startswith(MANAGER + '/unit/'):
        raise ValueError('systemd did not resolve the configured unit')
    return reply[1]


def usec_property(reply):
    if len(reply) != 2 or reply[0] != 't' or not reply[1].isdecimal():
        raise ValueError('systemd did not return a microsecond clock')
    return int(reply[1])


def read_manager_clock(timer, service, invocation, *, run_query=query):
    timer_args = ['get-property', BUS, unit_path(timer, run_query), TIMER_INTERFACE]
    service_args = ['get-property', BUS, unit_path(service, run_query), BUS + '.Unit']
    if run_query([*timer_args, 'Unit']) != ['s', service]:
        raise ValueError('Timer targets a different service')
    activated = usec_property(run_query([*timer_args, 'LastTriggerUSec']))
    restart_window = usec_property(run_query([*service_args, 'StartLimitIntervalUSec']))
    service_identity = run_query([*service_args, 'InvocationID'])
    if (len(service_identity) != 18 or service_identity[:2] != ['ay', '16']
            or bytes(map(int, service_identity[2:])).hex() != invocation):
        raise ValueError('Invocation differs from the running systemd service')
    return dict(timer=timer, service=service, invocation_id=invocation,
                last_trigger_usec=activated, start_limit_interval_usec=restart_window)


def capture_manager_clock(trigger):
    if not trigger['daily_timer'] or trigger['invocation_id'] is None:
        return trigger
    try:
        clock = read_manager_clock(DAILY_TIMER, DAILY_SERVICE, trigger['invocation_id'])
        error = None
    except (OSError, ValueError, subprocess.SubprocessError) as failure:
        clock, error = None, type(failure).__name__
    return dict(trigger, manager_clock=clock, manager_clock_error=error,
                manager_clock_checked_at=datetime.now(timezone.utc).isoformat())


def confirmed_manager_activation(trigger, started):
    clock = trigger.get('manager_clock')
    invocation = trigger.get('invocation_id')
    if (not isinstance(clock, dict) or trigger.get('manager_clock_error') is not None
            or not isinstance(invocation, str) or not re.fullmatch('[0-9a-f]{32}', invocation)
            or clock.get('timer') != DAILY_TIMER or clock.get('service') != DAILY_SERVICE
            or clock.get('invocation_id') != invocation):
        return None
    activated = trigger_instant(clock.get('last_trigger_usec'))
    window = clock.get('start_limit_interval_usec')
    if activated is None or type(window) is not int or window < 0:
        return None
    try:
        checked = instant(trigger['manager_clock_checked_at'])
        started = instant(started)
        if activated <= checked <= started and started - activated <= timedelta(microseconds=window):
            return activated
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return None
