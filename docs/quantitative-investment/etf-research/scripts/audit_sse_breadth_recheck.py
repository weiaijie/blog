"""Read-only audit of the original and same-day rechecked Shanghai breadth sample."""

import argparse
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from observation_breadth_status import breadth_view, check_delivery, production_paths
from run_sse_market_breadth_pilot import ROOT, SERVICE, SLOTS, TIMER
from etf_research.forward_timer import confirmed_service_activation
from etf_research.observation_slots import trigger_instant
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha


TARGET = '/api/v1/research/observation/breadth'
MODES = ('verified_pilot', 'retained_existing_sample')


def scheduled_runs(journal, day, cutoff):
    slots = [datetime.combine(day, slot, TZ) for slot in SLOTS]
    runs = {}
    completions = []
    for entry in journal:
        logged = trigger_instant(int(entry['__REALTIME_TIMESTAMP']))
        if not slots[0] <= logged <= cutoff:
            continue
        if entry.get('USER_UNIT') == SERVICE and entry.get('JOB_TYPE') == 'start' and 'JOB_RESULT' in entry:
            completions.append((logged, entry['JOB_RESULT']))
        if entry.get('_SYSTEMD_USER_UNIT') != SERVICE or entry.get('_TRANSPORT') != 'stdout':
            continue
        message = entry.get('MESSAGE', '')
        if not message.startswith('{'):
            continue
        result = json.loads(message)
        invocation = entry.get('_SYSTEMD_INVOCATION_ID')
        delivery = result['delivery']
        trigger = delivery['trigger']
        checked = instant(delivery['checkedAt'])
        activated = confirmed_service_activation(trigger, invocation, delivery['checkedAt'], timer=TIMER, service=SERVICE)
        if (activated is None or instant(trigger['activatedAt']) != activated
                or trigger['invocationId'] != invocation or result['day'] != str(day)
                or result['mode'] != 'scheduled' or not activated <= checked <= logged):
            raise ValueError('Breadth journal and activation evidence differ')
        slot = activated.astimezone(TZ).replace(second=0, microsecond=0)
        if slot not in slots or slot in runs:
            raise ValueError('Missing unique invocation at the registered breadth slot')
        if (result['status'] != MODES[slots.index(slot)]
                or delivery['mirrorStatus'] != 'verified'):
            raise ValueError(f"Unexpected breadth result at {slot.isoformat()}: {result['status']}")
        runs[slot] = dict(invocationId=invocation, loggedAt=logged.isoformat(), result=result)
    if set(runs) != set(slots):
        raise ValueError('Both original and recheck invocations must have completed by the audit cutoff')
    for slot, run in runs.items():
        finished = [(clock, status) for clock, status in completions if slot <= clock < slot+timedelta(minutes=1)]
        if len(finished) != 1 or finished[0][1] != 'done' or finished[0][0] < instant(run['loggedAt']):
            raise ValueError(f'No matching successful manager completion for {slot.isoformat()}')
        run['finishedAt'] = finished[0][0].isoformat()
    return [runs[slot] for slot in slots]


def bind_archive(root, source, mirror, day, runs):
    original, recheck = (item['result'] for item in runs)
    if (original['run'] != runs[0]['invocationId'] or original['run'] != recheck['run']
            or runs[0]['invocationId'] == runs[1]['invocationId']):
        raise ValueError('Recheck did not reuse the original run under a distinct systemd invocation')
    attempt = root/'runs'/str(day)/original['run']
    start_path = attempt/'evidence/started.json'
    result_path = attempt/'evidence/result.json'
    result_sha, start_sha = sha(result_path), sha(start_path)
    receipts = [read(path) for path in sorted((attempt/'delivery').glob('*.json'))]
    first, second = original['delivery'], recheck['delivery']
    for receipt in (first, second):
        if receipts.count(receipt) != 1 or not check_delivery(attempt, receipt, source, mirror, result_sha, start_sha):
            raise ValueError('The journal delivery is absent or differs from the dual archive')
    if (read(start_path)['trigger'] != first['trigger'] or recheck['trigger'] != second['trigger']
            or read(result_path)['status'] != MODES[0]
            or not instant(read(result_path)['checkedAt']) <= instant(first['checkedAt']) < instant(second['checkedAt'])
            or any(first[key] != second[key] for key in ('snapshot', 'mirrorReceiptSha256', 'evidenceManifestSha256'))):
        raise ValueError('Original and recheck delivery do not prove one immutable snapshot')
    return first, second


def api_sample(api_base, day, cutoff, local):
    target = TARGET+'?'+urlencode(dict(day=str(day), asOf=cutoff.isoformat()))
    with urlopen(api_base.rstrip('/')+target, timeout=15) as response:
        body = response.read()
    remote = json.loads(body)
    if (remote['day'] != str(day) or instant(remote['asOf']) != cutoff or remote['state'] != local['state']
            or remote['scheduledSample'] != local['scheduledSample'] or remote['attempts'] != local['attempts']):
        raise ValueError(f'Workbench and Agent differ from sealed audit at {cutoff.isoformat()}')
    return dict(requestTarget=target, responseSha256=sha256(body).hexdigest())


def audit(project, day, cutoff, journal, *, api_base=None):
    root, primary, mirror = production_paths()
    runs = scheduled_runs(journal, day, cutoff)
    first, second = bind_archive(root, primary, mirror, day, runs)
    first_ready = instant(first['checkedAt'])
    rechecked = instant(second['checkedAt'])
    records = []
    for clock, expected_check in ((rechecked-timedelta(microseconds=1), first_ready),
                                  (rechecked, rechecked)):
        result = breadth_view(project, root, primary, mirror, day, clock)
        sample = result['scheduledSample']
        if (result['state'] != 'verified' or sample is None or instant(sample['readyAt']) != first_ready
                or instant(sample['lastCheckedAt']) != expected_check or sample['snapshot'] != first['snapshot']
                or sample['run'] != runs[0]['invocationId']
                or sum(row['mode'] == 'scheduled' for row in result['attempts']) != 1):
            raise ValueError(f'Invalid recheck visibility at {clock.isoformat()}')
        record = dict(asOf=clock.isoformat(), state=result['state'], scheduledSample=sample)
        if api_base is not None:
            record['api'] = api_sample(api_base, day, clock, result)
        records.append(record)
    if records[0]['scheduledSample']['sample'] != records[1]['scheduledSample']['sample']:
        raise ValueError('Recheck changed immutable breadth counts')
    return dict(schemaVersion=1, day=str(day), asOf=cutoff.isoformat(), status='verified',
                firstReadyAt=first['checkedAt'], lastCheckedAt=second['checkedAt'],
                snapshot=first['snapshot'], runs=runs, visibility=records)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--day', required=True, type=date.fromisoformat)
    parser.add_argument('--as-of', required=True, type=instant)
    parser.add_argument('--journal', required=True, type=Path)
    parser.add_argument('--api-base', help='Optional base URL for the shared Workbench and Agent API')
    args = parser.parse_args()
    data = args.journal.read_bytes()
    journal = [json.loads(line) for line in data.splitlines() if line.strip()]
    result = audit(ROOT, args.day, args.as_of, journal, api_base=args.api_base)
    result['journalSha256'] = sha256(data).hexdigest()
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
