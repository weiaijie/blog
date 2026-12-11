"""Read dated Shanghai breadth pilot evidence for both the dashboard and Agent."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import os
from pathlib import Path

from archive_evidence import mirror_receipt_dir
from run_sse_market_breadth_pilot import RUN_ID, SERVICE, SLOTS, TIMER
from etf_research.admission import sessions_between
from etf_research.evidence_archive import object_path, read_archive_manifest, safe_path
from etf_research.exchange_calendar import calendar_at
from etf_research.forward_timer import confirmed_service_activation
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha

FIRST_SCHEDULED = date(2026,12,4)
RUN_WINDOW = timedelta(minutes=12)
REFERENCE = '8fafbc9288de01d2f565e870196c3cc90ba18c4a3d5fe0023d8bbf109fbb3c52'
REFERENCE_VISIBLE = instant('2026-12-04T04:50:22+08:00')
EVIDENCE_ERRORS = (OSError,ValueError,KeyError,TypeError,ArithmeticError)


def production_paths():
    projects = Path.home()/'projects'
    return (Path(os.environ.get('ETF_BREADTH_ROOT',projects/'etf-research-breadth-pilot')),
            Path(os.environ.get('ETF_BREADTH_ARCHIVE',projects/'etf-research-evidence-archive')),
            Path(os.environ.get('ETF_BREADTH_MIRROR',Path.home()/'.local/share/etf-research-recovery/archive')))


def metrics(result):
    sample = result['breadth']
    denominator = sample['eligibleStocks']
    moves = {name:sample['movement'][name] for name in ('up','down','flat')}
    if (type(denominator) is not int or denominator<=0 or any(type(count) is not int or count<0 for count in moves.values())
            or sum(moves.values())!=denominator or Decimal(sample['advancingShare'])!=Decimal(moves['up'])/denominator):
        raise ValueError('Breadth summary does not reconcile')
    quote_time = instant(sample['exchangeSnapshotAt'])
    checked = instant(result['checkedAt'])
    if quote_time.astimezone(TZ).date().isoformat()!=result['day'] or quote_time>checked:
        raise ValueError('Breadth quote clock does not match the sample')
    return dict(day=result['day'],quoteAt=quote_time.isoformat(),eligibleStocks=denominator,
                movement=moves,advancingShare=sample['advancingShare'])


def mirror_manifest(primary, secondary, snapshot):
    source,_,manifest = read_archive_manifest(primary,snapshot)
    mirror,_,_ = read_archive_manifest(secondary,snapshot)
    if primary.stat().st_dev==secondary.stat().st_dev or sha(source)!=sha(mirror):
        raise ValueError('Breadth mirror is on the same filesystem or its manifest differs')
    return sha(source), manifest


def reference_sample(primary, secondary, observed):
    if observed<REFERENCE_VISIBLE:
        return None
    try:
        _,manifest = mirror_manifest(primary,secondary,REFERENCE)
        digest = manifest['files']['summary.json']['sha256']
        original = object_path(primary,digest)
        second = object_path(secondary,digest)
        if sha(original)!=digest or sha(second)!=digest or instant(manifest['created_at_utc'])>observed:
            raise ValueError('Breadth reference bytes or clock do not verify')
        return dict(metrics(read(original)['pilots']),snapshot=REFERENCE,mode='manual')
    except EVIDENCE_ERRORS:
        return None


def eligible_slot(start, run):
    trigger = start.get('trigger')
    if start['mode']!='scheduled':
        return None
    if not isinstance(trigger,dict) or trigger.get('invocationId')!=run:
        raise ValueError('Breadth invocation does not match its scheduled attempt')
    activated = confirmed_service_activation(trigger,run,start['startedAt'],timer=TIMER,service=SERVICE)
    if activated is None or instant(trigger['activatedAt'])!=activated:
        raise ValueError('Scheduled breadth attempt lacks a matching activation receipt')
    slot = activated.astimezone(TZ).replace(second=0,microsecond=0)
    if (slot.date().isoformat()!=start['day'] or slot.date()<FIRST_SCHEDULED or slot.time() not in SLOTS
            or instant(start['startedAt']).astimezone(TZ).replace(second=0,microsecond=0)!=slot):
        raise ValueError('Breadth activation is outside the registered collection minute')
    return slot.isoformat()


def check_delivery(attempt, delivery, primary, secondary, result_sha, start_sha):
    evidence_hash = sha(attempt/'evidence/manifest.json')
    if evidence_hash!=delivery['evidenceManifestSha256']:
        raise ValueError('Breadth delivery binds a different evidence manifest')
    snapshot = delivery['snapshot']
    _,_,manifest = read_archive_manifest(primary,snapshot)
    expected = {'evidence/manifest.json':evidence_hash,'evidence/result.json':result_sha,
                'evidence/started.json':start_sha}
    if any(manifest['files'][name]['sha256']!=digest for name,digest in expected.items()):
        raise ValueError('Breadth result or start receipt differs from sealed archive')
    if instant(manifest['created_at_utc'])>instant(delivery['checkedAt']):
        raise ValueError('Breadth archive was sealed after delivery')
    if delivery['mirrorStatus']!='verified':
        return False
    digest = delivery['mirrorReceiptSha256']
    if not isinstance(digest,str) or len(digest)!=64 or any(ch not in '0123456789abcdef' for ch in digest):
        raise ValueError('Invalid breadth mirror receipt digest')
    receipt = safe_path(mirror_receipt_dir(primary,snapshot),f'{digest}.json')
    mirror = read(receipt)
    manifest_hash,_ = mirror_manifest(primary,secondary,snapshot)
    if (sha(receipt)!=digest or mirror['status']!='verified' or mirror['snapshot']!=snapshot
            or mirror['source_manifest_sha256']!=manifest_hash or mirror['result']['snapshot']!=snapshot
            or mirror['result']['verified_files']!=len(manifest['files'])
            or not instant(manifest['created_at_utc'])<=instant(mirror['started_at_utc'])
                <=instant(mirror['finished_at_utc'])<=instant(delivery['checkedAt'])):
        raise ValueError('Breadth mirror receipt differs from delivery')
    return True


def attempt_at(attempt, day, primary, secondary, observed):
    source = attempt/'evidence/started.json'
    if not source.is_file():
        return None
    start = read(source)
    start_at = instant(start['startedAt'])
    if start_at>observed:
        return None
    if start['day']!=str(day) or start['mode'] not in ('scheduled','manual'):
        raise ValueError('Breadth attempt directory and start receipt differ')
    slot = eligible_slot(start,attempt.name)
    row = dict(run=attempt.name,mode=start['mode'],startedAt=start_at.isoformat(),slot=slot,
               state='pending_receipt',readyAt=None,lastCheckedAt=None,snapshot=None,sample=None)
    receipts = [read(p) for p in sorted((attempt/'delivery').glob('*.json'))]
    visible = [item for item in receipts if instant(item['checkedAt'])<=observed]
    if not visible:
        return row
    visible.sort(key=lambda item: instant(item['checkedAt']))
    delivery = visible[-1]
    result_path = attempt/'evidence/result.json'
    result = read(result_path)
    checked = instant(delivery['checkedAt'])
    computed = instant(result['checkedAt'])
    if not start_at <= computed <= checked:
        raise ValueError('Breadth receipt chronologies differ')
    result_sha, start_sha = sha(result_path), sha(source)
    mirrored = check_delivery(attempt, delivery, primary, secondary, result_sha, start_sha)
    row.update(readyAt=checked.isoformat(), lastCheckedAt=checked.isoformat(),
               snapshot=delivery['snapshot'], mirrorVerified=mirrored)
    if result['status']!='verified_pilot':
        return dict(row,state='blocked')
    summary = metrics(result)
    if summary['day']!=str(day):
        raise ValueError('Breadth result has a different decision day')
    if not mirrored:
        return dict(row, state='mirror_pending')

    # A later verification of the same snapshot updates the check time only.
    for earlier in visible[:-1]:
        if earlier.get('snapshot')!=delivery['snapshot'] or earlier.get('mirrorStatus')!='verified':
            continue
        first = instant(earlier['checkedAt'])
        if first < computed:
            continue
        try:
            earlier_mirrored = check_delivery(attempt, earlier, primary, secondary, result_sha, start_sha)
        except EVIDENCE_ERRORS:
            continue
        if earlier_mirrored:
            row['readyAt'] = first.isoformat()
            break
    return dict(row, state='verified', sample=summary)


def breadth_view(project, root, primary, secondary, day, observed):
    rows = []
    for folder in sorted((root/'runs'/str(day)).glob('*')):
        if not folder.is_dir() or folder.resolve()!=folder.absolute() or not RUN_ID.fullmatch(folder.name):
            continue
        try:
            row = attempt_at(folder,day,primary,secondary,observed)
        except EVIDENCE_ERRORS:
            row = dict(run=folder.name,mode=None,state='unverified',readyAt=None,lastCheckedAt=None,slot=None,sample=None)
        if row is not None:
            rows.append(row)
    qualified = [row for row in rows if row.get('slot') and row['state']=='verified']
    best = max(qualified,key=lambda row:instant(row['readyAt']),default=None)
    manual = max((row for row in rows if row['mode']=='manual' and row['state']=='verified'),
                 key=lambda row:instant(row['readyAt']),default=None)
    reference = (dict(manual['sample'], snapshot=manual['snapshot'], mode='manual', readyAt=manual['readyAt'])
                 if manual is not None else reference_sample(primary,secondary,observed))
    result = dict(day=str(day),asOf=observed.isoformat(),pilotStartedOn=str(FIRST_SCHEDULED),
                  attempts=rows,scheduledSample=best,referenceSample=reference,
                  slots=[],nextSlot=None)
    if day<FIRST_SCHEDULED:
        return dict(result,state='before_pilot')
    try:
        calendar = calendar_at(project,observed)
        sessions = sessions_between(calendar.ranges,day,day)
    except EVIDENCE_ERRORS:
        return dict(result,state='calendar_unverified')
    if not sessions:
        return dict(result,state='non_trading_day')
    slots = [datetime.combine(day,clock,TZ) for clock in SLOTS]
    completed_close = datetime.combine(day,time(16),TZ)
    scheduled = [row for row in rows if row.get('slot')]
    result['slots'] = [slot.isoformat() for slot in slots]
    result['nextSlot'] = next((slot.isoformat() for slot in slots if slot>observed),None)
    if best is not None:
        state = 'verified'
    elif any(row['state']=='unverified' for row in rows):
        state = 'evidence_unverified'
    elif observed<completed_close:
        state = 'awaiting_close'
    elif observed<slots[0]:
        state = 'awaiting_first_slot'
    elif any(row['state']=='mirror_pending' for row in scheduled):
        state = 'mirror_pending'
    elif observed<slots[0]+RUN_WINDOW:
        state = 'awaiting_retry' if any(row['state']=='blocked' for row in scheduled) else 'awaiting_receipt'
    elif observed<slots[1]:
        state = 'awaiting_retry'
    elif observed<slots[1]+RUN_WINDOW:
        state = 'awaiting_receipt'
    elif any(row['state']=='blocked' for row in scheduled):
        state = 'source_blocked'
    elif scheduled:
        state = 'unsealed_attempt'
    else:
        state = 'missing_receipt'
    return dict(result,state=state)
