"""Verify one morning's initial collection, optional retry, and original decision cutoff."""
import argparse
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

from audit_observation_evening_timer import completed_run, verify_attempts
from observation_continuity import SERVICE_TIMEOUT, decision_timing
from observation_status import archive_index, expected_days
from etf_research.observation_slots import POLL_TIMES, RETRY_TIME, TIMER, TIMER_TIMES, manager_activation
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha


def run_evidence(journal, slot, ceiling):
    invocation, activation, logged, finished, result = completed_run(journal,slot,ceiling)
    if manager_activation(result['trigger'],TIMER,TIMER_TIMES,logged)!=activation:
        raise ValueError(f'Unexpected observation timer definition at {slot.isoformat()}')
    proof = dict(scheduledAt=slot.isoformat(),invocationId=invocation,activatedAt=activation.isoformat(),
                 resultLoggedAt=logged.isoformat(),managerFinishedAt=finished.isoformat())
    return proof, result, activation, logged


def audit_morning(root, store, day, observed, journal):
    config = read(root/'config/research_observation.json')
    start = date.fromisoformat(config['observationEarliestDate'])
    sessions, missing_year = expected_days(root,start,day,observed=observed)
    if missing_year is not None or not any(session<day for session in sessions):
        raise ValueError('The observation calendar does not identify the latest closed session')
    target = max(session for session in sessions if session<day)
    initial_slot = datetime.combine(day,POLL_TIMES[0],TZ)
    retry_slot = datetime.combine(day,RETRY_TIME,TZ)

    initial, initial_result, _, logged = run_evidence(journal,initial_slot,min(observed,retry_slot-timedelta(microseconds=1)))
    attempts, initial_target = verify_attempts(root,store,initial_result,initial_slot,logged,target)
    initial.update(target=initial_target,reportedAttempts=len(attempts))

    retry, retry_result, activated, logged = run_evidence(journal,retry_slot,min(observed,retry_slot+SERVICE_TIMEOUT))
    archives, issues = archive_index(root,store,config,observed,days=(target,))
    records = archives.get(str(target),())
    if any(row['status']=='unverified' for row in issues.get(str(target),())):
        raise ValueError(f'Unverified target-day collection archive for {target}')
    qualified = next((receipt for receipt,_ in records if receipt['forwardEligible']
                      and instant(receipt['archiveVerifiedAt'])<=activated),None)

    if retry_result['attempts']:
        retried, retry_target = verify_attempts(root,store,retry_result,retry_slot,logged,target)
        if qualified is not None or len(retried)!=1:
            raise ValueError('Optional retry must cover one previously unqualified target session')
        state = 'retry_qualified' if retry_target['forwardEligible'] else 'retry_incomplete'
        retry.update(status=state,target=retry_target)
    else:
        if qualified is None:
            raise ValueError('Retry skipped without a verified prior qualified archive')
        receipt_path = f"reports/research-observation/archives/{target}/{Path(qualified['attempt']).name}.json"
        retry.update(status='already_qualified',priorQualified=dict(receiptPath=receipt_path,
                     receiptSha256=sha(root/receipt_path),archiveSha256=qualified['archive'],
                     archivedAt=qualified['archiveVerifiedAt']))

    timing = decision_timing(root,store,target,day,records,observed) if day in sessions else None
    return dict(schemaVersion=1,day=str(day),targetSession=str(target),asOf=observed.isoformat(),
                initial=initial,retry=retry,decisionTiming=timing,archiveIssues=issues.get(str(target),[]))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',required=True,type=Path)
    parser.add_argument('--archive-store',required=True,type=Path)
    parser.add_argument('--day',required=True,type=date.fromisoformat)
    parser.add_argument('--as-of',required=True,type=instant)
    parser.add_argument('--journal',required=True,type=Path)
    args = parser.parse_args()
    if args.as_of>datetime.now(timezone.utc):
        parser.error('The evidence cutoff cannot be in the future')
    original = args.journal.read_bytes()
    journal = [json.loads(line) for line in original.splitlines() if line.strip()]
    output = audit_morning(args.root.resolve(),args.archive_store.resolve(),args.day,args.as_of,journal)
    output['journalSha256'] = sha256(original).hexdigest()
    print(json.dumps(output,ensure_ascii=False,indent=2,allow_nan=False))
