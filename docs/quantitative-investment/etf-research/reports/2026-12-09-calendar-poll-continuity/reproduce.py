"""Restore the calendar checks and trace any unresolved cross-year dependency."""
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from audit_observation_calendar_polls import completed_calendar_poll, poll_continuity
from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from discover_exchange_calendar import verify as verify_discovery
from observation_calendar_status import calendar_report
from observation_label_run_audit import read_journal
from observation_training_coverage import training_coverage
from pack_observation_evidence import merge_packs, restore_ledger, verify
from etf_research.evidence_archive import safe_path
from etf_research.exchange_calendar import calendar_at, verify_annual
from etf_research.policy_events import instant
from etf_research.publication import read, sha


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
CONTROL = PROJECT/'data/snapshots/20261209T131026Z-exchange-calendar-discovery-2026'
INTERVALS = ('2026-12-09-fourth-formal-label','2026-12-09-assessment-progress',REPORT.name)


def verified_interval(directory, output, preceding):
    identity = read(directory/'capture.json')
    package = directory/'evidence.zip'
    if sha(package) != identity['zipSha256'] or instant(identity['pack']['after']) != preceding:
        raise ValueError('Calendar evidence interval does not continue the preceding archive')
    with ZipFile(package) as zipped:
        for member in zipped.infolist():
            path = safe_path(output, member.filename)
            if path.exists() or member.is_dir():
                raise ValueError('Unexpected or repeated ZIP object')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(zipped.read(member))
    if sha(output/'manifest.json') != identity['packManifestSha256'] or verify(output) != identity['pack']:
        raise ValueError('Verified evidence differs from its capture receipt')
    return instant(identity['pack']['asOf'])


def compare_agent(offline, agent):
    views = {}
    for key in ('before','ready'):
        expected, online = offline[key],agent[key]['result']
        fields = set(expected)|set(online)
        differences = sorted(name for name in fields if expected.get(name)!=online.get(name))
        if differences not in ([],['latestManual']):
            raise ValueError('The online and recovered scheduled calendar states differ')
        manual = None
        if differences:
            remote = online['latestManual']
            local = expected['latestManual']
            if remote is None or local is None:
                raise ValueError('The different manual calendar snapshots could not both be verified')
            for record in (remote,local):
                folder = safe_path(PROJECT,record['snapshot'])
                verified = verify_discovery(folder)
                if (dict(verified,snapshot=record['snapshot'],manifestSha256=sha(folder/'manifest.json')) != record
                        or instant(record['checkedAt']) > instant(expected['asOf'])):
                    raise ValueError('A manual calendar snapshot differs from its original response')
            if ({name: source['sha256'] for name,source in remote['sources'].items()}
                    != {name: source['sha256'] for name,source in local['sources'].items()}):
                raise ValueError('The manual calendar snapshots contain different source responses')
            manual = dict(onlineSnapshot=remote['snapshot'],repositorySnapshot=local['snapshot'],
                          identicalSourceResponses=True)
        views[key] = dict(scheduleAndAdmissionMatch=True, manualSnapshotDifference=manual)
    if offline['capacity']!=agent['trainingCapacity']['result']:
        raise ValueError('The online and recovered first-fold calendar capacities differ')
    return dict(views=views, trainingCapacityMatches=True)


def reproduce():
    identity = read(REPORT/'capture.json')
    journal_path = REPORT/'journal.jsonl'
    if sha(journal_path) != identity['journalSha256'] or identity['mainExit'] != 0:
        raise ValueError('The calendar job proof or journal has changed')
    journal = read_journal(journal_path)
    latest = completed_calendar_poll(date.fromisoformat(identity['day']),journal,identity['managerClock'])
    receipt = latest['result']['receipt']
    ready = instant(receipt['archiveVerifiedAt'])
    before = ready-timedelta(microseconds=1)
    finished = instant(latest['managerFinishedAt'])
    catalog = publication_catalog_at(PROJECT,read(PROJECT/CATALOG),identity['publicManifestSha256'])
    with TemporaryDirectory(prefix='etf-calendar-poll-audit-') as temporary:
        work = Path(temporary)
        chain = audit(PROJECT,catalog,destination=work/'public')
        preceding = instant(chain['publishedThrough'])
        paths = [work/'public/pack']
        for name in INTERVALS:
            pack = work/name
            preceding = verified_interval(REPORT.parent/name,pack,preceding)
            paths.append(pack)
        if ready != preceding:
            raise ValueError('Calendar interval ends outside archived readiness')
        merged = work/'merged'
        merge_packs(paths,merged)
        root,store = work/'ledger',merged/'archive'
        restored = restore_ledger(merged,root)
        old,new = (calendar_report(PROJECT,root,store,observed,year=receipt['year']) for observed in (before,ready))
        if (new['verifiedScheduledChecks']!=old['verifiedScheduledChecks']+1
                or new['latestScheduled']['archiveSha256']!=receipt['archiveSha256']):
            raise ValueError('The calendar archive did not become readable at the verified time')
        history = poll_continuity(PROJECT,root,store,date.fromisoformat(identity['firstScheduledDay']),
                                  receipt['year'],finished,journal)
        capacity = training_coverage(root,store,ready,include_calendar_capacity=True)['calendarCapacity']
        control = verify_discovery(CONTROL)
        annual = verify_annual(CONTROL/'annual')
        if control['status']!='annual_pair_verified' or annual['holidayRanges']!=calendar_at(root,ready).ranges['2026']:
            raise ValueError('The two 2026 control responses did not reproduce the verified year')
    comparison = compare_agent(dict(before=old,ready=new,capacity=capacity),read(REPORT/'agent.json'))
    return dict(schemaVersion=1, latest=latest, before=old, ready=new, history=history, capacity=capacity,
                control=dict(result=control, annual=annual, manifestSha256=sha(CONTROL/'manifest.json')),
                agentComparison=comparison, restored=restored)


if __name__=='__main__':
    print(json.dumps(reproduce(),ensure_ascii=False,indent=2,allow_nan=False))
