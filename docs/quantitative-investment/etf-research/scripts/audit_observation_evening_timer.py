"""Bind an evening independent observation archive to one completed systemd invocation."""

import argparse
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from observation_archive import open_attempt
from run_research_observation import check_receipt
from etf_research.evidence_archive import safe_path, verify as verify_archive
from etf_research.observation_slots import OBSERVATION_LOG, scheduled_slot, trigger_instant
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha


SERVICE = 'etf-research-observation.service'
TARGET = '/api/v1/research/observation'
EVENING = time(19, 40)


def completed_run(journal, slot, cutoff):
    runs, terminal = [], []
    for entry in journal:
        logged = trigger_instant(int(entry['__REALTIME_TIMESTAMP']))
        if not slot <= logged <= cutoff:
            continue
        if entry.get('USER_UNIT') == SERVICE and entry.get('JOB_TYPE') == 'start' and 'JOB_RESULT' in entry:
            terminal.append((logged, entry['JOB_RESULT']))
        if entry.get('_SYSTEMD_USER_UNIT') != SERVICE or entry.get('_TRANSPORT') != 'stdout':
            continue
        message = entry.get('MESSAGE', '')
        if not isinstance(message,str) or not message.startswith('{'):
            continue
        result = json.loads(message)
        if not {'trigger', 'attempts', 'progress'} <= result.keys():
            continue
        trigger = result['trigger']
        invocation = entry.get('_SYSTEMD_INVOCATION_ID')
        if not invocation or trigger['invocationId'] != invocation:
            raise ValueError('Observation stdout does not belong to its recorded invocation')
        activation = trigger_instant(trigger['managerTimer']['lastTriggerUsec'])
        if not slot <= activation < slot+timedelta(minutes=1):
            raise ValueError('Observation stdout belongs to a different timer slot')
        runs.append((invocation, activation, logged, result))
    if len(runs) != 1 or len(terminal) != 1:
        raise ValueError('Expected one original observation stdout and one manager completion')
    invocation, activation, logged, result = runs[0]
    finished, state = terminal[0]
    if state != 'done' or not activation <= logged <= finished:
        raise ValueError('Original observation lacks successful manager completion')
    return invocation, activation, logged, finished, result


def verify_attempts(root, store, result, slot, logged, day):
    config = read(root/'config/research_observation.json')
    entries, target = [], None
    for receipt in result['attempts']:
        folder = safe_path(root, receipt['attempt'])
        if folder.parent.parent != root/OBSERVATION_LOG/'runs':
            raise ValueError('Observation attempt lies outside the official ledger')
        expected = check_receipt(folder,store,config,root=root)
        if expected != receipt or receipt['trigger'] != result['trigger']:
            raise ValueError('Journal output and stored observation receipt differ')
        capture = read(folder/'result.json')
        ready = instant(receipt['archiveVerifiedAt'])
        if scheduled_slot(capture) != slot or not instant(capture['startedAt']) <= ready <= logged:
            raise ValueError('Verified attempt is outside the original execution clock')
        verified = verify_archive(store,receipt['archive'])
        if len(verified['files']) != receipt['files']:
            raise ValueError('Observation receipt file count differs from sealed objects')
        attempt = open_attempt(root,store,folder,config)
        if attempt is None and (receipt['phase'] != 'failed' or receipt['forwardEligible']):
            raise ValueError('Completed observation lacks replayable source inputs')
        path = f"{OBSERVATION_LOG}/archives/{receipt['session']}/{folder.name}.json"
        row = dict(day=receipt['session'], attempt=folder.name, receiptPath=path, receiptSha256=sha(root/path),
                   archiveSha256=receipt['archive'], archiveVerifiedAt=receipt['archiveVerifiedAt'],
                   phase=receipt['phase'], forwardEligible=receipt['forwardEligible'], files=receipt['files'],
                   errors=capture['errors'])
        if attempt is not None:
            coverage = capture['coverage']
            row['coverage'] = {key:coverage[key] for key in ('policy','etf','market','evidence')}
        entries.append(row)
        if receipt['session'] == str(day):
            if target is not None:
                raise ValueError('One invocation archived the same target date twice')
            target = row
    if target is None:
        raise ValueError('Completed observation journal omitted the requested day')
    return entries,target


def read_from_shared_api(base, day, target):
    ready = instant(target['archiveVerifiedAt'])
    result = []
    for clock, available in ((ready-timedelta(microseconds=1),False),(ready,True)):
        path = TARGET+'?'+urlencode(dict(day=str(day),asOf=clock.isoformat()))
        with urlopen(base.rstrip('/')+path,timeout=25) as response:
            raw = response.read()
        body = json.loads(raw)
        session = body['session']
        attempt = next((row for row in session['attempts'] if row['id']==target['attempt']),None)
        if (session['day'] != str(day) or instant(body['reportedAt']) != clock
                or (attempt is not None) != available):
            raise ValueError('Shared observation API did not follow the archive availability time')
        if attempt is not None and (attempt['qualified'] != target['forwardEligible']
                                    or attempt['phase'] != target['phase']
                                    or attempt['archiveSha256'] != target['archiveSha256']):
            raise ValueError('Shared observation API differs from the verified receipt')
        result.append(dict(requestTarget=path,responseSha256=sha256(raw).hexdigest(),status=session['status'],
                           archivedAttempts=session['archivedAttempts'],selectedAttempt=attempt))
    return result


def audit(root, store, day, cutoff, journal, *, api_base=None):
    slot = datetime.combine(day,EVENING,TZ)
    invocation,activation,logged,finished,result = completed_run(journal,slot,cutoff)
    attempts,target = verify_attempts(root,store,result,slot,logged,day)
    report = dict(schemaVersion=1, day=str(day), asOf=cutoff.isoformat(), scheduledAt=slot.isoformat(),
                  invocationId=invocation, activatedAt=activation.isoformat(), loggedAt=logged.isoformat(),
                  managerFinishedAt=finished.isoformat(), managerResult='done',
                  attempts=attempts, targetAttempt=target['attempt'])
    if api_base is not None:
        report['sharedApi'] = read_from_shared_api(api_base,day,target)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',required=True,type=Path)
    parser.add_argument('--archive-store',required=True,type=Path)
    parser.add_argument('--day',required=True,type=date.fromisoformat)
    parser.add_argument('--as-of',required=True,type=instant)
    parser.add_argument('--journal',required=True,type=Path)
    parser.add_argument('--api-base')
    args = parser.parse_args()
    original = args.journal.read_bytes()
    journal = [json.loads(line) for line in original.splitlines() if line.strip()]
    output = audit(args.root.resolve(),args.archive_store.resolve(),args.day,args.as_of,journal,api_base=args.api_base)
    output['journalSha256'] = sha256(original).hexdigest()
    print(json.dumps(output,ensure_ascii=False,indent=2,allow_nan=False))
