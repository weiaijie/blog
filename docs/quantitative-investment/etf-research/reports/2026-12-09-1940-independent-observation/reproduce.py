"""Replay the sealed evening observation and its earlier diagnostic comparison."""

from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from audit_observation_evening_sources import audit as compare_sources
from audit_observation_evening_timer import audit as audit_timer
from probe_exchange_etf_pcf import analyze as verify_pcf
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle
from pack_observation_evidence import restore_ledger, verify


REPORT = Path(__file__).resolve().parent
SNAPSHOTS = REPORT.parents[1]/'data/snapshots'
BASELINE_SSE = SNAPSHOTS/'20261209T103736Z-ff6d826f-sse-research-day'
BASELINE_POLICY = SNAPSHOTS/'20261209T103736Z-95db23a5-policy-etf-day'
ARTIFACTS = ('schemaVersion','day','asOf','scheduledAt','invocationId','activatedAt',
             'loggedAt','managerFinishedAt','managerResult','attempts','targetAttempt')
INTERIM = (
    ('20261209T103736Z-ca58c3a1-pcf','20261209T112456Z-66c9a1bf-pcf'),
    ('20261209T103736Z-16c7b1df-pcf','20261209T112456Z-f5643004-pcf'),
)


def unpack(package, digest, target):
    if sha(package) != digest:
        raise ValueError('Public evening evidence ZIP differs from the acceptance receipt')
    with ZipFile(package) as archive:
        for item in archive.infolist():
            path = safe_path(target,item.filename)
            if item.is_dir() or path.exists():
                raise ValueError('Unexpected or repeated ZIP entry')
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(archive.read(item))


def interim_checks(before_slot):
    evidence = {}
    for earlier, later in INTERIM:
        old, snapshot = SNAPSHOTS/earlier, SNAPSHOTS/later
        verify_bundle(snapshot)
        stored = read(snapshot/'result.json')
        previous = read(old/'result.json')
        if (verify_pcf(snapshot,instant(stored['checkedAt'])) != stored
                or previous['exchange']['sha256'] != stored['exchange']['sha256']
                or not instant(previous['checkedAt']) < instant(stored['checkedAt']) < before_slot):
            raise ValueError('Independent interim PCF differs from saved evidence')
        manager, = [row for row in read(snapshot/'requests.json') if row['name'] != 'exchange']
        evidence[stored['symbol']] = dict(result=stored, managerCurlExit=manager['curl_exit'],
                                         managerAttempts=manager['actual_requests'],
                                         manifestSha256=sha(snapshot/'manifest.json'))
    return evidence


def reproduce():
    archive = read(REPORT/'pack-verification.json')
    timer_path = REPORT/'timer-verification.json'
    journal_path = REPORT/'formal-journal.jsonl'
    clock = read(timer_path)
    if (sha(timer_path)!=archive['timerReportSha256']
            or sha(journal_path)!=clock['journalSha256']):
        raise ValueError('Published timer proof or selected journal bytes differ')
    raw = [json.loads(line) for line in journal_path.read_bytes().splitlines()]
    with TemporaryDirectory(prefix='etf-evening-observation-public-') as private:
        work = Path(private)
        pack = work/'pack'
        unpack(REPORT/'formal-evidence.zip',archive['packSha256'],pack)
        if verify(pack)!=archive['pack'] or sha(pack/'manifest.json')!=archive['packManifestSha256']:
            raise ValueError('Published evening package does not match the original extraction')
        root = work/'ledger'
        restored = restore_ledger(pack,root)
        replayed = audit_timer(root,pack/'archive',date.fromisoformat(clock['day']),instant(clock['asOf']),raw)
        if replayed != {key:clock[key] for key in ARTIFACTS}:
            raise ValueError('Offline evening invocation differs from the live audit')
        target, = [row for row in replayed['attempts'] if row['attempt']==replayed['targetAttempt']]
        comparison = None
        if 'coverage' in target:
            comparison = compare_sources(BASELINE_SSE,BASELINE_POLICY,root,pack/'archive',root/target['receiptPath'])
            if comparison != read(REPORT/'source-comparison.json'):
                raise ValueError('Offline same-day sources differ from the verified comparison')
    return dict(schemaVersion=1, day=clock['day'], invocationId=clock['invocationId'],
                archiveSha256=target['archiveSha256'], phase=target['phase'],
                forwardEligible=target['forwardEligible'], archiveVerifiedAt=target['archiveVerifiedAt'],
                packageVerified=True, comparisonVerified=comparison is not None,
                restoredFiles=restored['restoredArchiveFiles'], interim=interim_checks(instant(clock['scheduledAt'])))


if __name__ == '__main__':
    print(json.dumps(reproduce(),ensure_ascii=False,indent=2))
