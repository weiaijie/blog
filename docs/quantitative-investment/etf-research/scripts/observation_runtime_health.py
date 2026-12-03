"""Observe independent research timers in the existing sealed health record."""
from datetime import datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shlex
import subprocess

from archive_evidence import mirror_status
from etf_research.evidence_archive import MIN_ARCHIVE_FREE_BYTES, object_path, read_archive_manifest
from etf_research.policy_events import TZ, instant
from etf_research.publication import inside, read, sha, verify_bundle

JOBS = ('calendar-watch','observation','model','decision','forecast','opening','label','evaluation',
        'monthly-coverage','observation-export')
FIELDS = ('Id','LoadState','ActiveState','UnitFileState','ActiveEnterTimestamp','TimersCalendar',
          'TimersMonotonic','Persistent','LastTriggerUSec','NextElapseUSecRealtime','Result',
          'ExecMainStartTimestamp','ExecMainExitTimestamp','ExecMainStatus','OnSuccess')
EXPORT_SERVICE = 'etf-research-observation-export.service'
BACKUP_SERVICE = 'etf-research-independent-backup.service'
TRIGGER_GRACE = timedelta(minutes=1)
STALE = timedelta(minutes=30)
STORAGE_HISTORY_TIME = time(23,30)
STORAGE_HISTORY_DAYS = 7


def configuration(root, unit):
    timer_file = (root/'deploy'/(unit+'.timer')).read_text().splitlines()
    service_file = (root/'deploy'/(unit+'.service')).read_text().splitlines()
    calendar = sorted(line.partition('=')[2] for line in timer_file if line.startswith('OnCalendar='))
    slots = tuple(time.fromisoformat(re.fullmatch(r'\*-\*-\* (\d{2}:\d{2}:\d{2}) Asia/Shanghai',value)[1])
                  for value in calendar)
    if not slots:
        raise ValueError('Missing independent schedule')
    persistent, = [line.partition('=')[2]=='true' for line in timer_file if line.startswith('Persistent=')]
    setting, = [line.partition('=')[2] for line in service_file if line.startswith('TimeoutStartSec=')]
    timeout = re.fullmatch(r'(\d+)(min|s)',setting)
    return calendar,slots,persistent,timedelta(seconds=int(timeout[1])*(60 if timeout[2]=='min' else 1))


def parse_units(output):
    units={}
    for block in output.strip().split('\n\n'):
        properties={}
        calendar=[]
        for line in block.splitlines():
            name,_,value=line.partition('=')
            if name=='TimersCalendar':
                match=re.fullmatch(r'\{ OnCalendar=(.+?) ; next_elapse=.* \}',value)
                if match is None:
                    raise ValueError('Unrecognized systemd calendar')
                calendar.append(match[1])
            else:
                properties[name]=value
        properties['calendar']=sorted(calendar)
        if 'Id' in properties:
            units[properties['Id']]=properties
    return units


def read_units():
    units=[f'etf-research-{name}.{suffix}' for name in JOBS for suffix in ('timer','service')]
    units.append(BACKUP_SERVICE)
    arguments=['systemctl','--user','--timestamp=unix','show',*('--property='+name for name in FIELDS),*units]
    return parse_units(subprocess.check_output(arguments,text=True,timeout=8))


def stamp(value):
    if not value:
        return None
    if not re.fullmatch(r'@\d+',value):
        raise ValueError('Invalid systemd timestamp')
    return datetime.fromtimestamp(int(value[1:]),timezone.utc).astimezone(TZ)


def job_status(timer,service,spec,observed):
    calendar,slots,persistent,timeout=spec
    activated=stamp(timer.get('ActiveEnterTimestamp'))
    triggered=stamp(timer.get('LastTriggerUSec'))
    upcoming=stamp(timer.get('NextElapseUSecRealtime'))
    started=stamp(service.get('ExecMainStartTimestamp'))
    finished=stamp(service.get('ExecMainExitTimestamp'))
    dates=(observed.date()-timedelta(days=1),observed.date())
    ready=[datetime.combine(day,slot,TZ) for day in dates for slot in slots]
    due=max((slot for slot in ready if activated and activated<=slot<=observed),default=None)
    result=service.get('Result')
    exit_code=service.get('ExecMainStatus')
    if timer.get('LoadState')!='loaded' or service.get('LoadState')!='loaded':
        state='unit_unavailable'
    elif timer.get('ActiveState')!='active' or timer.get('UnitFileState')!='enabled':
        state='timer_inactive'
    elif (activated is None or timer.get('calendar')!=calendar or timer.get('TimersMonotonic')
            or timer.get('Persistent')!=('yes' if persistent else 'no')):
        state='timer_configuration_mismatch'
    elif service.get('ActiveState') in ('activating','active'):
        state='stalled' if started and observed-started>timeout else 'running'
    elif triggered is not None and not started and result not in (None,'success'):
        state='failed'
    elif started and triggered and triggered<=started<triggered+TRIGGER_GRACE and (
            result!='success' or exit_code!='0'):
        state='failed'
    elif due and observed>=due+TRIGGER_GRACE and (not triggered or triggered<due):
        state='missed_schedule'
    elif not upcoming:
        state='timer_configuration_mismatch'
    elif not due or not triggered or triggered<due:
        state='waiting'
    elif not started or not triggered<=started<triggered+TRIGGER_GRACE or not finished or finished<started:
        state='waiting' if observed<triggered+TRIGGER_GRACE else 'execution_unverified'
    else:
        state='late_trigger' if triggered>=due+TRIGGER_GRACE else 'completed'
    return dict(state=state,latestDueAt=due.isoformat() if due else None,
                lastTriggerAt=triggered.isoformat() if triggered else None,
                finishedAt=finished.isoformat() if finished else None,
                nextAt=upcoming.isoformat() if upcoming else None,result=result,exitStatus=exit_code)


def read_filesystem(path):
    if not hasattr(os, 'statvfs'):
        raise NotImplementedError('Filesystem capacity is unavailable')
    stats = os.statvfs(path)
    block_size = stats.f_frsize or stats.f_bsize
    return path.stat().st_dev, dict(
        usedBytes=(stats.f_blocks - stats.f_bfree) * block_size,
        availableBytes=stats.f_bavail * block_size,
        availableInodes=stats.f_favail if stats.f_files else None,
    )


def storage_status(paths, *, query=read_filesystem):
    volumes = {}
    unavailable = []
    for role, path in paths:
        try:
            device, counters = query(Path(path))
        except (OSError, NotImplementedError):
            unavailable.append(role)
            continue
        volume = volumes.setdefault(device, dict(roles=[], **counters))
        volume['roles'].append(role)
    for volume in volumes.values():
        floor = MIN_ARCHIVE_FREE_BYTES if {'full-archive','archive-mirror'}.intersection(volume['roles']) else 1
        volume['state'] = 'low_capacity' if (
            volume['availableBytes'] < floor or volume['availableInodes'] == 0
        ) else 'measured'
    return dict(volumes=list(volumes.values()), unavailable=unavailable)


def configured_mirror(root):
    try:
        text = (root/'deploy/etf-research-archive.service').read_text()
    except FileNotFoundError:
        return None
    commands = [shlex.split(line.removeprefix('ExecStart=')) for line in text.splitlines()
                if line.startswith('ExecStart=')]
    for command in commands:
        if '--mirror-store' in command:
            value = command[command.index('--mirror-store')+1]
            return Path(value.replace('%h',str(Path.home())))
    return None


def archive_mirror_view(root, store, destination, observed):
    result = dict(state='awaiting_primary', primary=None, mirror=None)
    pointer = root/'.runtime/archive_status.json'
    if not pointer.is_file():
        return result
    try:
        if pointer.is_symlink():
            raise ValueError('Archive pointer is symlinked')
        raw = read(pointer)
        ready = instant(raw['finished_at_utc'])
        if ready > observed:
            return result
        snapshot = raw['snapshot']
        manifest, _, archived = read_archive_manifest(store,snapshot)
        if len(archived['files']) != raw['files'] or instant(archived['created_at_utc']) > ready:
            raise ValueError('Archive receipt file count differs from snapshot')
        result['primary'] = dict(snapshot=snapshot, finishedAt=ready.astimezone(TZ).isoformat(),
                                 files=raw['files'], manifestSha256=sha(manifest))
    except (OSError,ValueError,KeyError,TypeError):
        return dict(result,state='primary_unverified')

    try:
        receipt = mirror_status(store,snapshot)
        if receipt['status']=='no_scheduled_mirror_receipt':
            return dict(result,state='awaiting_mirror_receipt')
        started, finished = map(instant,(receipt['started_at_utc'],receipt['finished_at_utc']))
        if finished > observed:
            return dict(result,state='awaiting_mirror_receipt')
        if not ready <= started <= finished:
            raise ValueError('Mirror receipt chronologies differ')
        result['mirror'] = dict(snapshot=snapshot, finishedAt=finished.astimezone(TZ).isoformat(),
                                receiptSha256=receipt['receipt_sha256'])
        if receipt['status']=='failed':
            result['mirror']['errorType'] = receipt['error_type']
            return dict(result,state='mirror_failed')
        copied, _, other = read_archive_manifest(destination,snapshot)
        if (Path(store).stat().st_dev == Path(destination).stat().st_dev or sha(copied) != sha(manifest)
                or len(other['files']) != raw['files'] or receipt['result']['verified_files'] != raw['files']):
            raise ValueError('Mirror manifest differs from the primary archive')
        result['mirror'].update(files=raw['files'], manifestSha256=sha(copied))
        return dict(result,state='mirror_verified')
    except (OSError,ValueError,KeyError,TypeError):
        return dict(result,state='mirror_unverified')


def independent_recovery_store(root):
    service = root/'deploy'/BACKUP_SERVICE
    if not service.is_file():
        return None
    commands = [shlex.split(line.removeprefix('ExecStart=')) for line in service.read_text().splitlines()
                if line.startswith('ExecStart=')]
    args, = commands
    return Path(args[args.index('--store')+1].replace('%h',str(Path.home())))


def backup_journal():
    lines = subprocess.check_output(['journalctl','--user','-u',BACKUP_SERVICE,'-n','20','-o','json','--no-pager'],
                                    text=True,timeout=5)
    for line in reversed(lines.splitlines()):
        entry = json.loads(line)
        message = entry.get('MESSAGE')
        if isinstance(message,str) and message.startswith('{'):
            yield entry,json.loads(message)


def independent_backup_view(service, exporter, export_job, store, observed, *, journal=backup_journal):
    started, done = stamp(service.get('ExecMainStartTimestamp')), stamp(service.get('ExecMainExitTimestamp'))
    result = dict(nextExportAt=export_job.get('nextAt'), startedAt=started.isoformat() if started else None,
                  finishedAt=done.isoformat() if done else None, snapshot=None, batchId=None, files=None)
    if service.get('LoadState')!='loaded' or BACKUP_SERVICE not in exporter.get('OnSuccess','').split():
        return dict(result,state='backup_unlinked')
    if service.get('ActiveState') in ('activating','active'):
        return dict(result,state='stalled' if started and observed-started>timedelta(minutes=15) else 'running')
    if service.get('ActiveState')=='failed' or service.get('Result')!='success':
        return dict(result,state='failed')
    latest_export = export_job.get('finishedAt')
    pending = 'awaiting_export' if export_job.get('state')=='failed' else 'awaiting_backup'
    if started is not None and latest_export and instant(latest_export)>started:
        return dict(result,state=pending)
    if started is not None and (done is None or done<started):
        return dict(result,state='backup_unverified')
    try:
        for entry,receipt in journal():
            received = datetime(1970,1,1,tzinfo=timezone.utc) + timedelta(microseconds=int(entry['__REALTIME_TIMESTAMP']))
            if received>observed or (started is not None and not started<=received<done+timedelta(seconds=1)):
                continue
            backup_at = instant(receipt['cutoff'])
            if latest_export and instant(latest_export)>backup_at:
                return dict(result,state=pending)
            snapshot = receipt['snapshot']
            _manifest,_,archive = read_archive_manifest(store,snapshot)
            archived = archive['files']['recovery.json']
            recovery = object_path(store,archived['sha256'])
            if recovery.stat().st_size!=archived['bytes'] or sha(recovery)!=archived['sha256']:
                raise ValueError('Independent backup receipt differs from the archived object')
            binding = read(recovery)
            trigger = binding['exportTrigger']
            if (trigger['unit']!=EXPORT_SERVICE or trigger!=receipt['exportTrigger']
                    or len(archive['files'])!=receipt['files'] or binding['cutoff']!=receipt['cutoff']
                    or not (started or backup_at) <= backup_at <= instant(archive['created_at_utc']) <= received):
                raise ValueError('Independent backup receipt does not match its run and snapshot')
            return dict(result,state='backup_verified',snapshot=snapshot,batchId=trigger['batchId'],files=receipt['files'],
                        startedAt=backup_at.astimezone(TZ).isoformat(),finishedAt=received.astimezone(TZ).isoformat())
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        return dict(result,state='backup_unverified')
    return dict(result,state='awaiting_first_backup' if started is None else 'backup_unverified')


def observe(root, observed, *, query=read_units, storage_paths=()):
    if observed.tzinfo is None:
        raise ValueError('Timezone-aware health time required')
    observed=observed.astimezone(TZ)
    try:
        units=query()
    except (OSError,ValueError,subprocess.SubprocessError):
        units={}
    jobs={}
    for name in JOBS:
        unit='etf-research-'+name
        try:
            jobs[name]=job_status(units[unit+'.timer'],units[unit+'.service'],configuration(root,unit),observed)
        except (OSError,ValueError,KeyError,TypeError):
            jobs[name]=dict(state='unit_unavailable',latestDueAt=None,lastTriggerAt=None,
                            finishedAt=None,nextAt=None,result=None,exitStatus=None)
    issues=[name for name,row in jobs.items() if row['state'] not in ('completed','waiting','running')]
    report = dict(checkedAt=observed.isoformat(), issues=issues, jobs=jobs)
    if storage_paths:
        paths = list(storage_paths)
        primary = next((path for role,path in paths if role=='full-archive'),None)
        try:
            mirror = configured_mirror(root) if primary is not None else None
        except (OSError,ValueError,IndexError):
            mirror = None
            issues.append('archive-mirror')
        if mirror is not None:
            paths.append(('archive-mirror',mirror))
            view = report['archiveMirror'] = archive_mirror_view(root,primary,mirror,observed)
            if view['state'] in ('primary_unverified','mirror_failed','mirror_unverified'):
                issues.append('archive-mirror')
        try:
            recovery = independent_recovery_store(root)
            if recovery is not None:
                paths.append(('independent-backup',recovery))
                backup = independent_backup_view(units.get(BACKUP_SERVICE,{}),units.get(EXPORT_SERVICE,{}),
                                                 jobs['observation-export'],recovery,observed)
                report['independentBackup'] = backup
                if backup['state'] in ('backup_unlinked','backup_unverified','failed','stalled'):
                    issues.append('independent-backup')
        except (OSError,ValueError,KeyError,TypeError,IndexError):
            issues.append('independent-backup')
        storage = report['storage'] = storage_status(paths)
        if storage['unavailable'] or any(row['state'] == 'low_capacity' for row in storage['volumes']):
            issues.append('storage')
    return dict(report, state='attention' if issues else 'current')


def storage_history(root, ceiling):
    """Read one sealed storage observation per Beijing day without bridging gaps."""
    current = ceiling.astimezone(TZ)
    end = datetime.combine(current.date(),STORAGE_HISTORY_TIME,TZ)
    if current < end:
        end -= timedelta(days=1)
    slots = [end-timedelta(days=older) for older in reversed(range(STORAGE_HISTORY_DAYS))]
    keys = {slot.strftime('%Y%m%dT%H%M'):[] for slot in slots}
    for folder in (root/'reports/health').glob('*'):
        stamp = re.fullmatch(r'(\d{8}T\d{4})\d{2}-[a-f0-9]{8}',folder.name)
        if stamp and stamp[1] in keys:
            keys[stamp[1]].append(folder)

    days, previous = [], {}
    for slot in slots:
        row = dict(date=slot.date().isoformat(),state='missing',checkedAt=None,manifestSha256=None,volumes=[])
        candidates = keys[slot.strftime('%Y%m%dT%H%M')]
        if candidates:
            folder = max(candidates)
            try:
                if folder.is_symlink() or (folder/'result.json').is_symlink() or (folder/'manifest.json').is_symlink():
                    raise ValueError('Storage history cannot use symlinked evidence')
                verify_bundle(folder)
                evidence = read(folder/'result.json')
                checked = evidence.get('independent_study')
                at = instant(evidence['checked_at'] if checked is None else checked['checkedAt'])
                if (evidence['observation']!=folder.relative_to(root).as_posix()
                        or not slot<=at<slot+timedelta(minutes=1)):
                    raise ValueError('Storage history does not match its recorded slot')
                if at<=ceiling:
                    volumes = (checked or {}).get('storage',{}).get('volumes',[])
                    for volume in volumes:
                        identity=(tuple(sorted(volume['roles'])),volume['usedBytes']+volume['availableBytes'])
                        available=volume['availableBytes']
                        delta=available-previous[identity] if identity in previous else None
                        row['volumes'].append(dict(roles=volume['roles'],availableBytes=available,
                                                   changeBytes=delta,reportedCapacityBytes=identity[1]))
                    row.update(state='verified' if volumes else 'unavailable',
                               checkedAt=at.astimezone(TZ).isoformat(),manifestSha256=sha(folder/'manifest.json'))
            except (OSError, ValueError, KeyError, TypeError):
                row.update(state='unverified',volumes=[])
        previous={(tuple(sorted(v['roles'])),v['reportedCapacityBytes']):v['availableBytes'] for v in row['volumes']}
        days.append(row)
    return dict(sampleTime=STORAGE_HISTORY_TIME.isoformat(),days=days)


def health_view(root, observed):
    path=root/'site/health_status.json'
    if not path.is_file():
        return dict(state='waiting',checkedAt=None,issues=[],jobs={})
    pointer=read(path)
    bundle=inside(root,pointer['observation'])
    verify_bundle(bundle)
    if read(bundle/'result.json')!=pointer:
        raise ValueError('Independent health snapshot differs from its seal')
    report=pointer.get('independent_study')
    if report is None:
        return dict(state='waiting',checkedAt=None,issues=[],jobs={})
    age=observed-instant(report['checkedAt'])
    if age < -TRIGGER_GRACE:
        raise ValueError('Independent health timestamp is ahead of the current time')
    result = dict(report,state='stale' if age>STALE else report['state'])
    if 'storage' in report:
        result['storageHistory'] = storage_history(root,min(observed,instant(report['checkedAt'])))
    return result
