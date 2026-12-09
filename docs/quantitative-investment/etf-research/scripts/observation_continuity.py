"""Audit scheduled exchange sessions against archived evidence."""
import argparse
from collections import Counter
from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path

from observation_monthly import SOURCES, availability, gap_runs
from observation_policy_inputs import expected_slots
from observation_status import archive_index, day_row, expected_days, parse_day, production_paths, view_attempt
from etf_research.admission import completed_date
from etf_research.observation_decision_receipt import deadline
from etf_research.observation_slots import POLL_TIMES, RETRY_TIME, scheduled_slot
from etf_research.policy_events import TZ, instant
from etf_research.publication import read

WINDOW = 20
SERVICE_TIMEOUT = timedelta(minutes=15)
EVENING = time(22,20)


def slot_status(slot, records, observed):
    matching=[]
    near=[]
    for receipt,record in records:
        if receipt['trigger'] is None:
            continue
        started=instant(record['startedAt'])
        if not slot<=started<slot+timedelta(minutes=1):
            continue
        attempt=dict(id=Path(receipt['attempt']).name,archiveSha256=receipt['archive'],
                     startedAt=record['startedAt'],archiveVerifiedAt=receipt['archiveVerifiedAt'],
                     phase=receipt['phase'])
        if scheduled_slot(record)==slot:
            matching.append(attempt)
        else:
            near.append(attempt)
    if matching:
        state='verified'
    elif near:
        state='unconfirmed_clock'
    elif observed<slot:
        state='upcoming'
    elif observed<slot+SERVICE_TIMEOUT:
        state='awaiting_archive'
    else:
        state='not_verified'
    return dict(at=slot.isoformat(),state=state,verified=matching,unconfirmed=near)


def source_timing(attempts, evening, decision, observed):
    verified = [attempt for attempt in attempts if
                attempt['qualificationEvidence']['timer']['state']=='scheduled_slot_verified']
    sources = {}
    for key in SOURCES:
        source = availability(verified,key,decision,observed)
        ready = instant(source['readyAt']).astimezone(TZ) if source['readyAt'] else None
        if ready is None:
            timing = 'unverified'
        elif ready <= evening:
            timing = 'same_evening'
        elif decision is None:
            timing = 'decision_not_verified'
        elif ready <= decision:
            timing = 'later_before_decision'
        else:
            timing = 'after_decision'
        sources[key] = dict(timing=timing,firstVerifiedAt=ready.isoformat() if ready else None,
                            archiveSha256=source['archiveSha256'])
    return sources


def decision_timing(root, store, session, next_day, records, observed):
    from observation_decision_status import FIRST_DECISION, SEALED_INPUT, decision_row

    evening = datetime.combine(session,EVENING,TZ)
    cutoff, accepted = None, None
    if next_day is None:
        state = 'calendar_unknown'
    else:
        row = decision_row(root,store,next_day,observed,planned=next_day>=FIRST_DECISION)
        state = row['status']
        if state in SEALED_INPUT:
            receipt = row['latest']
            cutoff = instant(receipt['startedAt']).astimezone(TZ)
            accepted = dict(cutoffAt=cutoff.isoformat(), archivedAt=receipt['archivedAt'],
                            archiveSha256=receipt['archiveSha256'], receiptSha256=receipt['receiptSha256'],
                            availableVariants=receipt['availableVariants'], featureGaps=receipt['featureGaps'])
    attempts = [view_attempt(receipt,record) for receipt,record in records]
    first = min((attempt for attempt in attempts if attempt['qualified']
                 and attempt['qualificationEvidence']['timer']['state']=='scheduled_slot_verified'
                 and instant(attempt['archivedAt'])<=observed),
                key=lambda attempt:instant(attempt['archivedAt']),default=None)
    full = None if first is None else {key:first[key] for key in ('id','archiveSha256','archivedAt')}
    ready = instant(first['archivedAt']) if first else None
    nominal = deadline(next_day) if next_day is not None else None
    if cutoff is None:
        full_state = 'decision_unverified'
    elif ready is None:
        full_state = 'no_qualified_archive'
    elif ready<=cutoff:
        full_state = 'available_at_decision'
    elif ready<=nominal:
        full_state = 'after_decision_by_deadline'
    else:
        full_state = 'after_deadline'
    return dict(entryDay=next_day.isoformat() if next_day else None,
                status=state,eveningCutoffAt=evening.isoformat(),decision=accepted,
                sources=source_timing(attempts,evening,cutoff,observed),
                qualifiedArchiveAtDecision=dict(status=full_state, earliestArchive=full,
                                                scheduledDeadlineAt=nominal.isoformat() if nominal else None))


def session_row(day, next_day, records, issues, observed):
    cutoff=deadline(next_day) if next_day is not None else None
    first_poll=datetime.combine(day,POLL_TIMES[-1],TZ)
    expected=expected_slots(datetime.combine(day,time(16),TZ),cutoff) if cutoff else [first_poll]
    optional = {when for _,record in records if (when := scheduled_slot(record)) is not None
                and when.time()==RETRY_TIME and first_poll<=when<=min(cutoff or observed,observed)}
    slots=[slot_status(slot,records,observed) for slot in sorted([*expected,*optional])]
    attempts=[view_attempt(receipt,record) for receipt,record in records if receipt['trigger'] is not None]
    manual_count=len(records)-len(attempts)
    qualified=[attempt for attempt in attempts if attempt['qualified']]
    on_time=bool(cutoff and any(instant(attempt['archivedAt'])<=cutoff for attempt in qualified))
    if on_time:
        state='on_time'
    elif cutoff is None:
        state='cutoff_unknown'
    elif observed<cutoff:
        state='awaiting_cutoff'
    elif qualified:
        state='qualified_late'
    else:
        state='incomplete' if attempts else 'no_scheduled_archive'
    return dict(day=day.isoformat(),cutoffAt=cutoff.isoformat() if cutoff else None,
                cutoffPassed=cutoff is not None and observed>=cutoff,qualification=state,
                scheduledAttempts=len(attempts),manualAttempts=manual_count,
                verifiedSlots=sum(slot['state']=='verified' for slot in slots),slots=slots,
                sources={key:availability(attempts,key,cutoff,observed) for key in SOURCES},
                archiveIssues=issues)


def audit(root,store,observed,*,include_decision_timing=False,study_origin=None,study_end_before=None):
    config=read(root/'config/research_observation.json')
    start=parse_day(study_origin['date'] if study_origin else config['observationEarliestDate'])
    origin_clock=instant(study_origin['archiveVerifiedAt']) if study_origin else None
    through=completed_date(observed)
    if study_end_before is not None:
        if study_origin is None or study_end_before<=start:
            raise ValueError('Study coverage end must follow its verified origin')
        through=min(through,study_end_before-timedelta(days=1))
    # Look beyond the latest completed session only to identify the next known cutoff.
    calendar,unknown=expected_days(root,start,through+timedelta(days=31),observed=observed)
    planned=tuple(day for day in (calendar if study_origin else calendar[:WINDOW]) if day<=through)
    entries,errors=archive_index(root,store,config,observed,days=planned) if planned else ({},{})
    rows,acquisition_states=[],Counter()
    for i,day in enumerate(planned):
        following=calendar[i+1] if i+1<len(calendar) else None
        key=day.isoformat()
        records=entries.get(key,())
        if origin_clock is not None:
            records=[pair for pair in records if instant(pair[0]['archiveVerifiedAt'])>=origin_clock]
        row=session_row(day,following,records,errors.get(key,[]),observed)
        if study_origin:
            status=day_row(key,True,{key:records},errors)['status']
            acquisition_states[status]+=1
            first=next((receipt for receipt,_ in records if receipt['forwardEligible']),None)
            row.update(acquisitionStatus=status, firstQualifiedArchive=None if first is None else
                       dict(archiveSha256=first['archive'],archivedAt=first['archiveVerifiedAt']))
        if include_decision_timing:
            row['decisionTiming']=decision_timing(root,store,day,following,records,observed)
        rows.append(row)
    closed=[row for row in rows if row['cutoffPassed']]
    result = dict(schemaVersion=1,asOf=observed.astimezone(TZ).isoformat(),
                  targetSessions=WINDOW,trackedSessions=len(rows),completedWindows=len(closed),
                  collecting=len(closed)<WINDOW,
                  calendarUnknownYear=unknown if len(calendar)<=WINDOW else None,
                  daysWithScheduledArchive=sum(row['scheduledAttempts']>0 for row in rows),
                  daysWithVerifiedTimer=sum(row['verifiedSlots']>0 for row in rows),
                  qualifiedOnTime=sum(row['qualification']=='on_time' for row in rows),
                  missedCutoffRuns=gap_runs(closed,lambda row:row['qualification']!='on_time'),
                  notOnTimeBySource={key:sum(row['sources'][key]['status']!='on_time' for row in closed)
                                     for key in SOURCES},days=rows)
    if include_decision_timing:
        counts = Counter(row['decisionTiming']['qualifiedArchiveAtDecision']['status'] for row in rows)
        result['qualifiedAtActualDecision'] = dict(sorted(counts.items()))
    if study_origin:
        missing_year=unknown if unknown is not None and unknown<=through.year else None
        result.update(scope='from_study_origin',studyOrigin=study_origin,targetSessions=len(planned),
                      collecting=len(closed)<len(planned) or missing_year is not None,calendarUnknownYear=missing_year,
                      acquisition=dict(expected=len(planned),qualified=acquisition_states['qualified'],
                                       statuses=dict(acquisition_states),missingCalendarYear=missing_year))
        if study_end_before is not None:
            result['studyEndBefore']=str(study_end_before)
    return result


def reconcile_study_coverage(continuity, ledger):
    """Keep the annual trace aligned with the ledger used to support the result."""
    if (continuity['studyOrigin']!=ledger['studyOrigin'] or continuity['asOf']!=ledger['asOf']
            or continuity['studyEndBefore']!=ledger['finalOn']
            or continuity['calendarUnknownYear']!=ledger['calendarUnknownYear']
            or [row['day'] for row in continuity['days']] != [row['day'] for row in ledger['rows']]):
        raise ValueError('Annual collection audit and sample ledger use different study dates')
    for counted, row in zip(continuity['days'],ledger['rows'],strict=True):
        collection = row['collection']
        first = collection['firstQualified']
        proof = ({key:first[key] for key in ('archiveSha256','archivedAt')} if first is not None else None)
        if counted['acquisitionStatus']!=collection['status'] or counted['firstQualifiedArchive']!=proof:
            raise ValueError(f"Annual collection audit differs on {row['day']}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    root,store=production_paths()
    parser.add_argument('--observation-root',type=Path,default=root)
    parser.add_argument('--archive-store',type=Path,default=store)
    parser.add_argument('--as-of',type=instant)
    args=parser.parse_args()
    now=datetime.now(timezone.utc)
    observed=args.as_of or now
    if observed>now:
        parser.error('Audit cutoff cannot be in the future')
    result=audit(args.observation_root.resolve(),args.archive_store.resolve(),observed)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))


if __name__=='__main__':
    main()
