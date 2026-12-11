"""Run an isolated market-breadth pilot and keep the source and mirror receipts."""
import argparse
from datetime import date, datetime, time, timezone
import json
import os
from pathlib import Path
import re
from uuid import uuid4

from archive_evidence import mirror_captured, mirror_status
from audit_sse_market_breadth import ROOT, collect
from etf_research.admission import sessions_between
from etf_research.evidence_archive import capture, verify
from etf_research.exchange_calendar import calendar_at
from etf_research.forward_timer import capture_service_clock, confirmed_service_activation
from etf_research.observation_slots import timer_identity
from etf_research.policy_events import TZ, instant
from etf_research.publication import create, lock, read, seal, sha, verify_bundle

TIMER = 'etf-research-breadth-pilot.timer'
SERVICE = 'etf-research-breadth-pilot.service'
SLOTS = (time(18,10),time(18,35))
RUN_ID = re.compile('[0-9a-f]{32}')


def scheduled_activation(env):
    trigger = timer_identity(env,TIMER)
    if trigger is None:
        raise ValueError('Market breadth pilot requires the configured timer or an explicit manual day')
    invocation = trigger['invocationId']
    trigger.update(capture_service_clock(TIMER,SERVICE,invocation))
    started = datetime.now(timezone.utc)
    activated = confirmed_service_activation(trigger,invocation,started.isoformat(),timer=TIMER,service=SERVICE)
    if activated is None:
        raise ValueError('Timer activation clock could not be verified')
    local = activated.astimezone(TZ)
    called = started.astimezone(TZ)
    if (local.replace(second=0,microsecond=0).time() not in SLOTS or called.date()!=local.date()
            or called.time().replace(second=0,microsecond=0)!=local.time().replace(second=0,microsecond=0)):
        raise ValueError('Market breadth timer fired outside its scheduled minute')
    return local.date(),started,dict(trigger,activatedAt=activated.isoformat())


def inspect_attempt(attempt):
    evidence = attempt/'evidence'
    began = read(evidence/'started.json')
    if not (evidence/'manifest.json').is_file():
        return dict(run=attempt.name,mode=began['mode'],status='unsealed_attempt',delivery=None)
    verify_bundle(evidence)
    outcome = read(evidence/'result.json')
    receipts = sorted((attempt/'delivery').glob('*.json'))
    delivery = read(receipts[-1]) if receipts else None
    if delivery is not None and delivery['evidenceManifestSha256']!=sha(evidence/'manifest.json'):
        raise ValueError('Market breadth delivery is bound to different evidence')
    return dict(run=attempt.name,mode=began['mode'],status=outcome['status'],
                checkedAt=outcome.get('checkedAt'),breadth=outcome.get('breadth'),
                failure=outcome.get('failure'),delivery=delivery)


def attempts(root, day):
    return [inspect_attempt(path) for path in sorted((root/'runs'/str(day)).glob('*'))
            if path.is_dir() and RUN_ID.fullmatch(path.name) and (path/'evidence/started.json').is_file()]


def deliver(attempt,store,recovery,trigger):
    evidence = attempt/'evidence'
    verify_bundle(evidence)
    status_file = attempt/'.runtime/archive_status.json'
    names = {file.relative_to(attempt).as_posix():sha(file) for file in evidence.rglob('*') if file.is_file()}
    if status_file.is_file():
        archive = read(status_file)
    else:
        archive = capture(attempt,store,sorted(names),compress_manifest=True)
    snapshot = archive['snapshot']
    archived = verify(store,snapshot)
    if {name:row['sha256'] for name,row in archived['files'].items()}!=names:
        raise ValueError('Archived market breadth evidence differs from the sealed attempt')
    status = mirror_status(store,snapshot)
    if status['status']=='verified':
        if store.stat().st_dev==recovery.stat().st_dev:
            raise ValueError('Archive store and recovery must be on different filesystems')
        verify(recovery,snapshot)
    else:
        status = mirror_captured(store,snapshot,recovery)
    receipt = dict(snapshot=snapshot,checkedAt=datetime.now(timezone.utc).isoformat(),trigger=trigger,
                   evidenceManifestSha256=sha(evidence/'manifest.json'),mirrorStatus=status['status'],
                   mirrorReceiptSha256=status.get('receipt_sha256'))
    if status.get('receipt_error_type'):
        receipt['mirrorStatus']='receipt_unverified'
    if status.get('error_type'):
        receipt['errorType']=status['error_type']
    key = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    create(attempt/'delivery'/f'{key}.json',receipt)
    return receipt


def run(root,store,recovery,day,started,trigger=None):
    mode = 'scheduled' if trigger is not None else 'manual'
    run_id = trigger['invocationId'] if trigger is not None else uuid4().hex
    root.mkdir(parents=True,exist_ok=True)
    with lock(root/'.pilot.lock'):
        records = attempts(root,day)
        if trigger is not None:
            verified = [record for record in records if record['mode']=='scheduled' and record['status']=='verified_pilot']
            if verified:
                chosen = max(verified,key=lambda record:instant(record['checkedAt']))
                attempt = root/'runs'/str(day)/chosen['run']
                receipt = deliver(attempt,store,recovery,trigger)
                return dict(day=str(day),run=chosen['run'],mode=mode,status='retained_existing_sample',
                            trigger=trigger,delivery=receipt)
        attempt = root/'runs'/str(day)/run_id
        evidence = attempt/'evidence'
        evidence.mkdir(parents=True,exist_ok=False)
        create(evidence/'started.json',dict(schemaVersion=1,day=str(day),mode=mode,
              startedAt=started.isoformat(),trigger=trigger,
              sourceSha256={name:sha(ROOT/'scripts'/name) for name in
                            ('run_sse_market_breadth_pilot.py','audit_sse_market_breadth.py')}))
        try:
            calendar = calendar_at(ROOT,started)
            sessions = sessions_between(calendar.ranges,day,day)
        except (OSError,ValueError) as error:
            outcome = dict(status='calendar_unverified',breadth=None,failure=str(error))
        else:
            if not sessions:
                outcome = dict(status='non_trading_day',breadth=None)
            else:
                try:
                    outcome = collect(day,evidence/'collection')
                except (OSError,ValueError,KeyError,TypeError) as error:
                    outcome = dict(status='capture_unverified',breadth=None,
                                   failure=f'{type(error).__name__}: {error}')
        outcome.setdefault('checkedAt',datetime.now(timezone.utc).isoformat())
        create(evidence/'result.json',outcome)
        seal(evidence)
        receipt = deliver(attempt,store,recovery,trigger)
        return dict(day=str(day),run=run_id,mode=mode,status=outcome['status'],delivery=receipt)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',required=True,type=Path)
    parser.add_argument('--store',type=Path)
    parser.add_argument('--mirror-store',type=Path)
    options=parser.add_mutually_exclusive_group()
    options.add_argument('--manual-day',type=date.fromisoformat)
    options.add_argument('--status',type=date.fromisoformat)
    args=parser.parse_args()
    if args.status is not None:
        print(json.dumps(dict(day=str(args.status),attempts=attempts(args.root,args.status)),ensure_ascii=False))
        return 0
    if args.store is None or args.mirror_store is None:
        parser.error('Collection requires both archive stores')
    if args.manual_day is None:
        day,started,trigger=scheduled_activation(os.environ)
    else:
        day,started,trigger=args.manual_day,datetime.now(timezone.utc),None
    result=run(args.root,args.store,args.mirror_store,day,started,trigger)
    print(json.dumps(result,ensure_ascii=False))
    return 0 if (result['status'] in ('verified_pilot','non_trading_day','retained_existing_sample')
                 and result['delivery']['mirrorStatus']=='verified') else 1


if __name__=='__main__':
    raise SystemExit(main())
