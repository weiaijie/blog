"""Replay the scheduled assessment and the previous one at their recorded cutoffs."""
from datetime import date, timedelta
import json
import os
from pathlib import Path
from shutil import copytree, ignore_patterns
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from audit_observation_assessment_progress import assessment_progress, completed_evaluation
from audit_observation_repository import CATALOG, audit, verify_published_evaluation
from build_observation_closeout import publication_catalog_at
from observation_label_run_audit import read_journal
from pack_observation_evidence import merge_packs, restore_ledger, verify
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import read, sha


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
LABEL = REPORT.parent/'2026-12-09-fourth-formal-label'
PINNED_REPLAY = """
import json
from pathlib import Path
import socket
import sys

def offline(*args, **kwargs):
    raise RuntimeError('Network disabled for archived-source replay')

socket.socket.connect = offline
socket.socket.connect_ex = offline
socket.create_connection = offline
from observation_out_of_sample import evaluate, midterm_review
from etf_research.policy_events import instant

root, store = map(Path, sys.argv[1:])
expected = json.load(sys.stdin)
observed = evaluate(root, store, instant(expected['asOf']))
if 'midtermReview' in expected:
    observed['midtermReview'] = midterm_review(root, store, observed)
print(json.dumps(observed, ensure_ascii=False, allow_nan=False))
"""


def unpack(archive, capture, output):
    if sha(archive) != capture['zipSha256']:
        raise ValueError('The evidence ZIP differs from its recorded extraction')
    with ZipFile(archive) as zipped:
        for member in zipped.infolist():
            path = safe_path(output, member.filename)
            if member.is_dir() or path.exists():
                raise ValueError('Unexpected or repeated ZIP object')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(zipped.read(member))
    if sha(output/'manifest.json') != capture['packManifestSha256'] or verify(output) != capture['pack']:
        raise ValueError('The recovered evidence interval differs from the captured proof')


def replay_pinned_sources(summary, archived, workspace, ledger, store):
    for folder in ('src', 'scripts'):
        copytree(PROJECT/folder, workspace/folder, ignore=ignore_patterns('__pycache__', '*.pyc'))
    sources = summary['evaluationSourceAudit']['files']
    for source in sources:
        original = safe_path(archived, source['path'])
        if sha(original) != source['archivedSha256']:
            raise ValueError('Recovered source differs from the assessment binding')
        target = safe_path(workspace, source['path'])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(original.read_bytes())
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str,(workspace/'src',workspace/'scripts'))),
               PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
    exact = subprocess.run([sys.executable,'-c',PINNED_REPLAY,str(ledger),str(store)],
                           input=json.dumps(summary['report']),capture_output=True,
                           text=True,encoding='utf-8',env=env,cwd=workspace,check=True)
    if json.loads(exact.stdout) != summary['report']:
        raise ValueError('The assessment did not reproduce with its bound source files')
    return dict(verifiedInputs=len(sources), identicalReport=True)


def reproduce():
    capture = read(REPORT/'capture.json')
    journal = REPORT/'journal.jsonl'
    if sha(journal) != capture['journalSha256'] or capture['mainExit'] != 0:
        raise ValueError('The journal or successful main-process proof differs from the capture')
    timing = completed_evaluation(date.fromisoformat(capture['day']), read_journal(journal), capture['managerClock'])
    ready = instant(timing['receipt']['archiveVerifiedAt'])
    if ready != instant(capture['pack']['asOf']):
        raise ValueError('Assessment interval does not close at archived readiness')
    label_capture = read(LABEL/'capture.json')
    if instant(capture['pack']['after']) != instant(label_capture['pack']['asOf']):
        raise ValueError('Assessment interval does not continue from the formal label')
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), capture['publicManifestSha256'])
    with TemporaryDirectory(prefix='etf-assessment-progress-') as temporary:
        work = Path(temporary)
        public = audit(PROJECT, catalog, destination=work/'public')
        if instant(public['publishedThrough']) != instant(label_capture['pack']['after']):
            raise ValueError('The formal label does not continue from the public chain')
        unpack(LABEL/'evidence.zip', label_capture, work/'label')
        unpack(REPORT/'evidence.zip', capture, work/'assessment')
        merged = work/'verified/pack'
        merge_packs([work/'public/pack', work/'label', work/'assessment'], merged)
        ledger = merged.parent/'ledger'
        restored = restore_ledger(merged, ledger)
        progression = assessment_progress(ledger, merged/'archive', timing)
        earlier = verify_published_evaluation(PROJECT, merged.parent, ready.isoformat(),
                                              as_of=ready-timedelta(microseconds=1), restore_to=work/'old-bound')
        latest = verify_published_evaluation(PROJECT, merged.parent, ready.isoformat(),
                                             archive=timing['receipt']['archiveSha256'], restore_to=work/'new-bound')
        if earlier['status'] != 'reproduced' or latest['status'] != 'reproduced':
            raise ValueError('One of the two archived assessments did not reproduce')
        pinned = {name:replay_pinned_sources(summary, work/(name+'-bound'), work/(name+'-code'),
                                            ledger, merged/'archive')
                  for name, summary in (('old', earlier), ('new', latest))}
    return dict(schemaVersion=1, timing=timing, restored=restored, progression=progression,
                previousReplay=earlier, currentReplay=latest, pinnedSourceReplays=pinned)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
