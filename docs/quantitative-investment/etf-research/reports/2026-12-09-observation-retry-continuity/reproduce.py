"""Reconcile the morning observation and optional retry with the public evidence."""

from collections import Counter
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_evening_timer import completed_run, verify_attempts
from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from observation_continuity import SERVICE_TIMEOUT
from observation_status import archive_index, expected_days
from etf_research.observation_slots import POLL_TIMES, RETRY_TIME, TIMER, TIMER_TIMES, manager_activation
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'
FIRST = date(2026,11,28)
LAST = date(2026,12,9)


def verified_run(journal, slot, until):
    invocation, activation, logged, finished, result = completed_run(journal, slot, until)
    if manager_activation(result['trigger'], TIMER, TIMER_TIMES, logged) != activation:
        raise ValueError(f'Unexpected timer definition or trigger clock at {slot}')
    observed = dict(invocationId=invocation, activatedAt=activation.astimezone(TZ).isoformat(),
                    resultLoggedAt=logged.astimezone(TZ).isoformat(),
                    managerFinishedAt=finished.astimezone(TZ).isoformat())
    return observed, result, activation, logged


def trace_mornings(root, store, observed, journal):
    config = read(root/'config/research_observation.json')
    start = date.fromisoformat(config['observationEarliestDate'])
    sessions, unknown = expected_days(root, start, LAST, observed=observed)
    if unknown is not None:
        raise ValueError('Incomplete exchange calendar for the morning audit')
    rows = []
    for offset in range((LAST-FIRST).days+1):
        day = FIRST+timedelta(days=offset)
        target = max(session for session in sessions if session < day)
        morning = datetime.combine(day, POLL_TIMES[0], TZ)
        retry = datetime.combine(day, RETRY_TIME, TZ)
        initial, result, _, logged = verified_run(journal, morning, retry-timedelta(microseconds=1))
        attempts, main = verify_attempts(root, store, result, morning, logged, target)
        initial.update(attempts=[row['attempt'] for row in attempts], target=compact_receipt(main))
        followup, result, activated, logged = verified_run(journal, retry, retry+SERVICE_TIMEOUT)
        entries, issues = archive_index(root, store, config, activated, days=(target,))
        if any(row['status']=='unverified' for row in issues.get(str(target), ())):
            raise ValueError(f'Unverified collection evidence for {target}')
        prior = next((receipt for receipt, _ in entries.get(str(target), ()) if receipt['forwardEligible']), None)
        if result['attempts']:
            attempts, retried = verify_attempts(root, store, result, retry, logged, target)
            if prior is not None or len(attempts)!=1:
                raise ValueError(f'Unexpected retry on {day}')
            followup.update(state='retried', result=compact_receipt(retried))
        else:
            if prior is None:
                raise ValueError(f'Empty retry omitted an unqualified session on {day}')
            followup.update(state='already_qualified', priorQualified=dict(attempt=Path(prior['attempt']).name,
                            archiveSha256=prior['archive'], archiveVerifiedAt=prior['archiveVerifiedAt']))
        rows.append(dict(day=str(day), exchangeSession=day in sessions, targetDay=str(target),
                         scheduledCollection=initial, optionalRetry=followup))
    return rows


def compact_receipt(receipt):
    return {key:receipt[key] for key in ('attempt','receiptSha256','archiveSha256','archiveVerifiedAt',
                                         'phase','forwardEligible')}


def reproduce():
    journal_path = REPORT/'journal.jsonl'
    journal = [json.loads(line) for line in journal_path.read_bytes().splitlines()]
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), MANIFEST)
    with TemporaryDirectory(prefix='etf-morning-retry-') as directory:
        restored = Path(directory)/'restored'
        chain = audit(PROJECT, catalog, destination=restored)
        observed = instant(chain['publishedThrough'])
        rows = trace_mornings(restored/'ledger', restored/'pack/archive', observed, journal)
    return dict(schemaVersion=1, publishedThrough=chain['publishedThrough'], manifestSha256=MANIFEST,
                journalSha256=sha(journal_path), completedServices=len(rows)*2,
                scheduledTargetQualified=sum(row['scheduledCollection']['target']['forwardEligible'] for row in rows),
                distinctTargetDays=len({row['targetDay'] for row in rows}),
                retryStates=dict(Counter(row['optionalRetry']['state'] for row in rows)), rows=rows)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
