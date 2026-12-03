"""Explain the scheduled polls behind an archived or upcoming policy feature."""
from collections import Counter, defaultdict
from observation_decision_status import SEALED_INPUT, decision_row
from observation_inputs import date_context, feature
from observation_policy_inputs import expected_slots, load_policy_context
from observation_status import archive_index
from etf_research.evidence_archive import safe_path
from etf_research.observation_decision_receipt import DECISIONS, deadline
from etf_research.observation_slots import TIMER, scheduled_slot, trigger_instant
from etf_research.policy_events import TZ, instant
from etf_research.publication import read


def poll_evidence(receipt, record):
    trigger = record['trigger']
    slot = scheduled_slot(record)
    clock = None
    if trigger:
        manager = trigger.get('managerTimer') or {}
        clock = trigger_instant(manager.get('lastTriggerUsec', trigger.get('timerRealtimeUsec')))
    coverage = record['coverage']
    return dict(attempt=receipt['attempt'], archiveSha256=receipt['archive'],
                startedAt=record['startedAt'], verifiedAt=receipt['archiveVerifiedAt'],
                verifiedSlot=slot.isoformat() if slot else None,
                timerRecordedAt=clock.astimezone(TZ).isoformat() if clock else None,
                clockSource=('manager' if trigger and 'managerTimer' in trigger else
                             'environment' if trigger else None),
                triggerUnit=trigger['unit'] if trigger else None, phase=receipt['phase'],
                sourceStatus=coverage['policy']['status'] if coverage else None)


def slot_rows(scope, ceiling, attempts):
    rows = []
    for interval in scope['intervals']:
        start, end = map(instant, (interval['startAt'], interval['endAt']))
        limit = min(ceiling, end)
        pending = {row['slot']:row for row in interval['pendingReviews']}
        for when in expected_slots(start,end):
            key = when.isoformat()
            available = attempts.get(key, [])
            timely = [item for item in available if instant(item['verifiedAt'])<=limit]
            sourced = [item for item in timely if item['verifiedSlot']==key]
            if key in interval['upcomingPolls']:
                status = 'upcoming'
            elif key in pending:
                status = 'review_pending'
            elif key not in interval['missingPolls']:
                if not any(item['sourceStatus']=='archived' for item in sourced):
                    raise ValueError(f'Complete policy poll lacks archived source: {key}')
                status = 'complete'
            elif sourced:
                status = 'source_not_complete'
            elif any(item['verifiedSlot']==key for item in available):
                status = 'archive_after_cutoff'
            elif any(item['triggerUnit']==TIMER for item in timely):
                status = 'timer_proof_invalid'
            else:
                status = 'manual_only' if timely else 'no_verified_attempt'
            rows.append(dict(slot=key, usableAtOrBefore=limit.astimezone(TZ).isoformat(), status=status,
                             attempts=available, pendingReview=pending.get(key)))
    return rows


def compare_sealed(inputs, scope):
    cell = inputs['cells'].get('policyActiveCount')
    if cell is None:
        gap = inputs['gaps']['policyActiveCount']
        if gap.get('reviewedScope') != scope:
            raise ValueError('Archived policy coverage differs from its original-cutoff reproduction')
        return gap['reason']
    if scope is None or scope['count'] is None:
        raise ValueError('Archived policy count lacks complete coverage')
    refs = {tuple(ref.items()):ref for ref in [*scope['reviewEvidence'],*scope['pollEvidence']]}
    expected = feature(inputs['anchorDay'],scope['count'],scope['reviewReadyAt'],scope['dependencyReadyAt'],
                       list(refs.values()))
    expected.update(eventIds=scope['eventIds'],readyAt=inputs['computedAt'])
    if expected != cell:
        raise ValueError('Archived policy input differs from its original-cutoff reproduction')
    return None


def audit_policy_input(project, destination, entry, observed):
    root, store = destination/'ledger', destination/'pack/archive'
    cutoff = min(observed, deadline(entry))
    decision = decision_row(root,store,entry,observed,planned=True)
    inputs = None
    if decision['status'] in SEALED_INPUT:
        selected = decision['latest']
        folder = safe_path(root,f'{DECISIONS}/{entry}/{selected["id"]}')
        inputs = read(folder/'records/inputs.json')
        cutoff = instant(inputs['evidenceCutoff'])
    dates = date_context(project,entry,cutoff)
    if inputs is not None and list(map(str,dates)) != inputs['lookbackSessions']:
        raise ValueError('Policy input calendar differs from the archived decision')
    scope = load_policy_context(root,store,dates,entry,cutoff)
    result = dict(entryDay=str(entry), asOf=observed.astimezone(TZ).isoformat(),
                  evidenceCutoff=cutoff.astimezone(TZ).isoformat(),decisionStatus=decision['status'],
                  decisionArchive=decision['latest']['archiveSha256'] if inputs is not None else None,
                  reproduction='sealed_decision' if inputs is not None else 'coverage_preview',
                  inputMissingReason=compare_sealed(inputs,scope) if inputs is not None else None)
    if scope is None:
        return dict(result,policyStatus='no_verified_reviews',slots=[])

    config = read(root/'config/research_observation.json')
    entries, issues = archive_index(root,store,config,observed)
    by_start = defaultdict(list)
    for records in entries.values():
        for receipt, record in records:
            key = instant(record['startedAt']).astimezone(TZ).replace(second=0,microsecond=0).isoformat()
            by_start[key].append(poll_evidence(receipt,record))
    rows = slot_rows(scope,cutoff,by_start)
    return dict(result, policyStatus='complete' if scope['count'] is not None else 'coverage_incomplete',
                eventCount=scope['count'],observedReviewedEventIds=scope['observedReviewedEventIds'],
                coveredIntervals=scope['coveredIntervals'],expectedIntervals=scope['expectedIntervals'],
                statusCounts=dict(Counter(row['status'] for row in rows)), slots=rows, archiveIssues=dict(issues))
