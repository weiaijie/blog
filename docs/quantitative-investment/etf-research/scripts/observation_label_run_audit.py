"""Explain night-export label gaps using the original systemd journal."""
from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path
import re

from etf_research.policy_events import TZ, instant
from seal_observation_labels import SERVICE


INVOCATION = re.compile(r'[0-9a-f]{32}')
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def journal_time(entry):
    return EPOCH + timedelta(microseconds=int(entry['__REALTIME_TIMESTAMP']))


def result_key(record):
    return record['entryDay'], record['archiveSha256'], record['status'], instant(record['archiveVerifiedAt'])


def audit_run(batch, journal_entries):
    """Cross-check process results and export attempts without changing label eligibility."""
    cutoff = instant(batch['exportCutoff'])
    slot = datetime.combine(cutoff.astimezone(TZ).date(), time(20, 15), TZ)
    invocations, job_results = {}, []
    for item in journal_entries:
        logged = journal_time(item)
        if not slot <= logged <= cutoff:
            continue
        if item.get('USER_UNIT') == SERVICE and 'JOB_RESULT' in item:
            job_results.append(dict(at=logged.isoformat(), result=item['JOB_RESULT']))
        if item.get('_SYSTEMD_USER_UNIT') != SERVICE or item.get('_TRANSPORT') != 'stdout':
            continue
        invocation = item.get('_SYSTEMD_INVOCATION_ID', '')
        message = item.get('MESSAGE', '')
        if not INVOCATION.fullmatch(invocation) or not message.startswith('{'):
            continue
        result = json.loads(message)
        if not {'observedAt', 'due', 'results', 'issues'} <= result.keys():
            continue
        observed = instant(result['observedAt'])
        clock = result.get('timerEvidence')
        if (not slot <= observed <= logged or invocation in invocations
                or (clock is not None and clock.get('invocationId') != invocation)):
            raise ValueError('Label process result does not match the journal invocation or cutoff')
        invocations[invocation] = dict(invocationId=invocation, observedAt=result['observedAt'],
                                       loggedAt=logged.isoformat(), due=result['due'], issues=result['issues'],
                                       timerEvidence=clock, results=result['results'])

    reported = {
        (*result_key(record), inv['invocationId'])
        for inv in invocations.values()
        for record in inv['results']
    }
    archived = {
        (*result_key(dict(record, archiveVerifiedAt=record['archivedAt'])),
         Path(record['receipt']).parent.name)
        for record in batch['attempts']
        if slot <= instant(record['archivedAt']) <= cutoff
    }

    def references(records):
        return [dict(entryDay=day, archiveSha256=digest, status=status,
                     archiveVerifiedAt=ready.isoformat(), invocationId=invocation)
                for day, digest, status, ready, invocation in sorted(records)]

    coverage = batch['windowCoverage']
    gaps = []
    for day in coverage['dueWithoutVerifiedAttempt']:
        reasons = [dict(invocationId=inv['invocationId'], reason=issue.get('reason'))
                   for inv in invocations.values() for issue in inv['issues']
                   if issue.get('entryDay') == day]
        if any(record[0] == day for record in reported - archived):
            state = 'reported_archive_absent_from_batch'
        elif reasons:
            state = 'service_reported_window_issue'
        elif invocations:
            state = 'no_archive_reported_for_window'
        elif any(row['result'] != 'done' for row in job_results):
            state = 'manager_reported_service_failure'
        else:
            state = 'process_result_unavailable'
        gaps.append(dict(entryDay=day, status=state, reasons=reasons))
    return dict(scheduledAt=slot.isoformat(), exportCutoff=batch['exportCutoff'],
                managerJobResults=job_results, runs=list(invocations.values()),
                matchingArchives=references(reported & archived),
                reportedOnly=references(reported - archived), batchOnly=references(archived - reported),
                withoutVerifiedAttempt=gaps)


def read_journal(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
