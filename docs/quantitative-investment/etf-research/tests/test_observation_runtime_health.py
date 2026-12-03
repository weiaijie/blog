from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from etf_research.publication import create, read, seal
from etf_research.evidence_archive import MIN_ARCHIVE_FREE_BYTES, capture
from observation_runtime_health import (
    BACKUP_SERVICE, EXPORT_SERVICE, JOBS, archive_mirror_view, configuration, health_view,
    independent_backup_view, job_status, observe, parse_units,
    storage_history, storage_status,
)

NOW=datetime.fromisoformat('2026-11-28T09:00:00+08:00')
UNIT='etf-research-observation'


def clock(local):
    return '@'+str(int(datetime.fromisoformat(local+'+08:00').timestamp()))


class ObservationRuntimeHealthTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform=='linux','Ubuntu archive locks')
    def test_primary_receipt_remains_visible_when_matching_mirror_is_delayed_or_failed(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory)
            root, store, target=(base/name for name in ('project','source','mirror'))
            create(root/'public.json',{'public':'evidence'})
            snapshot=capture(root,store,['public.json'])['snapshot']
            primary=read(root/'.runtime/archive_status.json')
            sealed=datetime.fromisoformat(primary['finished_at_utc'])
            awaiting=archive_mirror_view(root,store,target,sealed)
            self.assertEqual(awaiting['state'],'awaiting_mirror_receipt')
            self.assertEqual(awaiting['primary']['snapshot'],snapshot)
            failure=dict(status='failed',error_type='ValueError',receipt_sha256='1'*64,
                         started_at_utc=sealed.isoformat(),finished_at_utc=(sealed+timedelta(seconds=1)).isoformat())
            with patch('observation_runtime_health.mirror_status',return_value=failure):
                self.assertEqual(archive_mirror_view(root,store,target,sealed)['state'],'awaiting_mirror_receipt')
                failed=archive_mirror_view(root,store,target,sealed+timedelta(seconds=1))
            self.assertEqual(failed['state'],'mirror_failed')
            self.assertEqual(failed['primary'],awaiting['primary'])
            self.assertEqual(failed['mirror']['receiptSha256'],'1'*64)

    @unittest.skipUnless(sys.platform=='linux','Ubuntu archive locks')
    def test_independent_backup_requires_a_real_receipt_and_archive_manifest(self):
        with tempfile.TemporaryDirectory() as work:
            base=Path(work)
            root, store=base/'staged',base/'recovery'
            now=datetime.now(timezone.utc)
            started=now-timedelta(seconds=5)
            trigger=dict(unit=EXPORT_SERVICE,invocationId='1'*32,batchId='test-batch')
            create(root/'recovery.json',dict(cutoff=started.isoformat(), exportTrigger=trigger))
            archived=capture(root,store,['recovery.json'])
            finished=datetime.now(timezone.utc)
            times=dict(ExecMainStartTimestamp='@'+str(int(started.timestamp())),
                       ExecMainExitTimestamp='@'+str(int(finished.timestamp())))
            service=dict(LoadState='loaded',ActiveState='inactive',Result='success')
            exporter=dict(OnSuccess=BACKUP_SERVICE)
            job=dict(nextAt=NOW.isoformat())
            self.assertEqual(independent_backup_view(service,exporter,job,store,finished,journal=lambda:[])['state'],
                             'awaiting_first_backup')
            self.assertEqual(independent_backup_view(dict(service,ActiveState='activating',**times),
                                                     exporter,job,store,finished)['state'],'running')
            self.assertEqual(independent_backup_view(dict(service,ActiveState='failed'),exporter,job,
                                                     store,finished)['state'],'failed')
            def journal():
                received = datetime.now(timezone.utc)
                return [(dict(__REALTIME_TIMESTAMP=int(received.timestamp()*1_000_000)),
                         dict(archived,cutoff=started.isoformat(),exportTrigger=trigger))]
            observed=finished+timedelta(seconds=1)
            confirmed=independent_backup_view(dict(service,**times),exporter,job,store,observed,journal=journal)
            self.assertEqual(confirmed['state'],'backup_verified')
            self.assertEqual(confirmed['snapshot'],archived['snapshot'])
            self.assertEqual(confirmed['batchId'],trigger['batchId'])
            after_unload=independent_backup_view(service,exporter,job,store,observed,journal=journal)
            self.assertEqual(after_unload['state'],'backup_verified')
            self.assertEqual(after_unload['snapshot'],archived['snapshot'])
            absent=independent_backup_view(dict(service,**times),exporter,job,store,observed,journal=lambda:[])
            self.assertEqual(absent['state'],'backup_unverified')
            awaiting=independent_backup_view(dict(service,**times),exporter,
                        dict(job,finishedAt=observed.isoformat()),store,observed,journal=lambda:[])
            self.assertEqual(awaiting['state'],'awaiting_backup')

    def setUp(self):
        self.spec=configuration(ROOT,UNIT)
        self.timer=dict(LoadState='loaded',ActiveState='active',UnitFileState='enabled',
                        calendar=self.spec[0],Persistent='yes',
                        ActiveEnterTimestamp=clock('2026-11-27T08:00:00'),
                        LastTriggerUSec=clock('2026-11-28T08:34:00'),
                        NextElapseUSecRealtime=clock('2026-11-28T19:40:00'))
        self.service=dict(LoadState='loaded',ActiveState='inactive',Result='success',ExecMainStatus='0',
                          ExecMainStartTimestamp=clock('2026-11-28T08:34:00'),
                          ExecMainExitTimestamp=clock('2026-11-28T08:35:00'))

    def test_clock_and_actual_service_exit_never_conflate_missed_and_completed(self):
        def state(timer=None,service=None,observed=NOW):
            return job_status(dict(self.timer,**(timer or {})),dict(self.service,**(service or {})),self.spec,observed)['state']
        self.assertEqual(state(),'completed')
        early_timer = dict(LastTriggerUSec=clock('2026-11-28T08:25:00'),
                           NextElapseUSecRealtime=clock('2026-11-28T08:34:00'))
        early_run = dict(ExecMainStartTimestamp=clock('2026-11-28T08:25:00'),
                         ExecMainExitTimestamp=clock('2026-11-28T08:26:00'))
        self.assertEqual(state(early_timer,early_run,NOW.replace(hour=8,minute=30)),'completed')
        self.assertEqual(state(early_timer,early_run),'missed_schedule')
        self.assertEqual(state(dict(LastTriggerUSec=clock('2026-11-27T19:40:00'))),'missed_schedule')
        self.assertEqual(state(dict(LastTriggerUSec=clock('2026-11-28T08:45:00')),
                               dict(ExecMainStartTimestamp=clock('2026-11-28T08:45:00'),
                                    ExecMainExitTimestamp=clock('2026-11-28T08:46:00'))),'late_trigger')
        self.assertEqual(state(service=dict(ExecMainStatus='1',Result='exit-code')),'failed')
        self.assertEqual(state(service=dict(ExecMainStartTimestamp='')),'execution_unverified')
        self.assertEqual(state(service=dict(ActiveState='activating')),'stalled')
        self.assertEqual(state(dict(ActiveEnterTimestamp=clock('2026-11-28T08:45:00'))),'waiting')
        self.assertEqual(state(dict(UnitFileState='disabled')),'timer_inactive')
        self.assertEqual(state(dict(calendar=['changed'])),'timer_configuration_mismatch')

    def test_batch_parser_preserves_each_calendar_and_missing_units_are_visible(self):
        output=(
            'Id=etf-research-observation.timer\nLoadState=loaded\n'
            'TimersCalendar={ OnCalendar=*-*-* 19:40:00 Asia/Shanghai ; next_elapse=@1795866000 }\n'
            'TimersCalendar={ OnCalendar=*-*-* 08:34:00 Asia/Shanghai ; next_elapse=@1795826040 }\n'
            'TimersCalendar={ OnCalendar=*-*-* 08:25:00 Asia/Shanghai ; next_elapse=@1795825500 }\n\n'
            'Id=etf-research-observation.service\nResult=success\n'
        )
        parsed=parse_units(output)
        self.assertEqual(parsed[UNIT+'.timer']['calendar'],self.spec[0])
        self.assertEqual(parsed[UNIT+'.service']['Result'],'success')
        report=observe(ROOT,NOW,query=lambda:{UNIT+'.timer':self.timer,UNIT+'.service':self.service})
        self.assertEqual(set(report['jobs']),set(JOBS))
        self.assertEqual(report['jobs']['observation']['state'],'completed')
        self.assertEqual(report['jobs']['model']['state'],'unit_unavailable')
        self.assertIn('model',report['issues'])

    def test_calendar_watch_reports_waiting_missing_and_failed_from_its_own_slots(self):
        unit = 'etf-research-calendar-watch'
        calendar, *_ = configuration(ROOT, unit)
        timer = dict(self.timer, calendar=calendar, LastTriggerUSec='',
                     ActiveEnterTimestamp=clock('2026-11-28T08:00:00'),
                     NextElapseUSecRealtime=clock('2026-11-28T08:05:00'))
        service = dict(self.service, ExecMainStartTimestamp='', ExecMainExitTimestamp='')
        units = {unit+'.timer':timer, unit+'.service':service}

        before = observe(ROOT, NOW.replace(hour=8, minute=4), query=lambda:units)
        self.assertEqual(before['jobs']['calendar-watch']['state'], 'waiting')
        self.assertEqual(before['jobs']['calendar-watch']['nextAt'], '2026-11-28T08:05:00+08:00')
        missed = observe(ROOT, NOW.replace(hour=8, minute=7), query=lambda:units)
        self.assertEqual(missed['jobs']['calendar-watch']['state'], 'missed_schedule')
        self.assertIn('calendar-watch', missed['issues'])

        timer.update(LastTriggerUSec=clock('2026-11-28T08:05:00'),
                     NextElapseUSecRealtime=clock('2026-11-28T21:35:00'))
        service.update(ExecMainStartTimestamp=clock('2026-11-28T08:05:00'),
                       ExecMainExitTimestamp=clock('2026-11-28T08:05:18'),
                       Result='exit-code', ExecMainStatus='1')
        failed = observe(ROOT, NOW, query=lambda:units)
        self.assertEqual(failed['jobs']['calendar-watch']['state'], 'failed')
        self.assertEqual(failed['jobs']['calendar-watch']['nextAt'], '2026-11-28T21:35:00+08:00')
        self.assertIn('calendar-watch', failed['issues'])

    def test_agent_reads_exact_sealed_snapshot_and_marks_it_stale(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            self.assertEqual(health_view(root,NOW)['state'],'waiting')
            folder=root/'reports/health/example'
            payload=dict(observation='reports/health/example',
                        independent_study=observe(ROOT,NOW,query=lambda:{}))
            create(folder/'result.json',payload)
            seal(folder)
            pointer=root/'site/health_status.json'
            create(pointer,payload)
            self.assertEqual(health_view(root,NOW),payload['independent_study'])
            self.assertEqual(health_view(root,NOW+timedelta(minutes=31))['state'],'stale')
            pointer.write_text('{"observation":"reports/health/example"}',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'differs from its seal'):
                health_view(root,NOW)

    def test_storage_history_replays_contiguous_sealed_slot_receipts_only(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            def sample(day, available, roles=('full-archive',), size=100):
                path = f'reports/health/{day.replace("-", "")}T233001-{"a"*8}'
                folder = root/path
                payload = dict(observation=path, independent_study=dict(
                    checkedAt=day+'T23:30:01+08:00',state='current',issues=[],jobs={},
                    storage=dict(volumes=[dict(roles=list(roles),usedBytes=size-available,
                                               availableBytes=available,availableInodes=20)],unavailable=[])))
                create(folder/'result.json',payload)
                seal(folder)
                return folder,payload

            legacy = 'reports/health/20261127T233001-bbbbbbbb'
            create(root/legacy/'result.json',dict(observation=legacy,checked_at='2026-11-27T23:30:00+08:00'))
            seal(root/legacy)
            sample('2026-11-28',40)
            sample('2026-11-29',35)
            sample('2026-12-01',19)
            _,pointer = sample('2026-12-02',18,roles=('full-archive','project'))
            invalid,_ = sample('2026-12-03',10,roles=('full-archive','project'))
            (invalid/'result.json').write_text('{}',encoding='utf-8')
            create(root/'site/health_status.json',pointer)
            cutoff = datetime.fromisoformat('2026-12-03T23:35:00+08:00')
            daily = {row['date']:row for row in storage_history(root,cutoff)['days']}
            self.assertEqual(len(daily),7)
            self.assertEqual(daily['2026-11-27']['state'],'unavailable')
            self.assertEqual(daily['2026-11-29']['volumes'][0]['changeBytes'],-5)
            self.assertEqual(daily['2026-11-30']['state'],'missing')
            self.assertIsNone(daily['2026-12-01']['volumes'][0]['changeBytes'])
            self.assertIsNone(daily['2026-12-02']['volumes'][0]['changeBytes'])
            self.assertEqual(daily['2026-12-03']['state'],'unverified')
            view = health_view(root,cutoff)
            self.assertEqual(view['state'],'stale')
            self.assertEqual(view['storageHistory']['days'][-1]['date'],'2026-12-02')
            before = storage_history(root,datetime.fromisoformat('2026-12-02T23:30:00.999999+08:00'))
            self.assertEqual(before['days'][-1]['state'],'missing')

    def test_storage_uses_available_capacity_and_groups_directories_by_filesystem(self):
        paths = [('observation', 'runtime'), ('full-archive', 'archive'),
                 ('export-spool', 'spool'), ('project', 'project')]

        def probe(path):
            if path.name == 'project':
                raise FileNotFoundError(path)
            if path.name == 'spool':
                return 2, dict(usedBytes=12, availableBytes=1000, availableInodes=0)
            return 1, dict(usedBytes=12, availableBytes=MIN_ARCHIVE_FREE_BYTES-1, availableInodes=57)

        storage = storage_status(paths, query=probe)
        self.assertEqual(storage['unavailable'], ['project'])
        self.assertEqual([row['state'] for row in storage['volumes']], ['low_capacity', 'low_capacity'])
        self.assertEqual(storage['volumes'][0]['roles'], ['observation', 'full-archive'])
        volumes = storage_status(paths[:1], query=probe)['volumes']
        self.assertEqual(volumes[0]['state'], 'measured')
        self.assertNotIn('storage', observe(ROOT, NOW, query=lambda:{})['issues'])
        with patch('observation_runtime_health.storage_status', return_value=storage):
            report = observe(ROOT, NOW, query=lambda:{}, storage_paths=paths)
        self.assertIn('storage', report['issues'])
        self.assertEqual(report['storage'], storage)
