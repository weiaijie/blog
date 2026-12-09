"""Verify the formal night release from public bytes and the original service logs."""
import argparse
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_night_release import interim_receipt_audit, matching_files, verify_night_jobs
from audit_observation_repository import CATALOG, audit, verify_published_evaluation, verify_session
from collect_policy_etf_day import verify as verify_funds
from collect_sse_research_day import verify as verify_market
from observation_label_run_audit import read_journal
from observation_sample_ledger import sample_ledger
from prepare_research_release import verify_prepared
from seal_observation_monthly import monthly_research_view
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import read, sha


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
DAY = date(2026,12,9)
PRESEAL = PROJECT/'reports/2026-12-09-forward-publication/preseal.json'
LABEL_JOURNAL = REPORT.parent/'2026-12-09-fourth-formal-label/formal-journal.jsonl'


def late_diagnostic():
    path = REPORT/'late-diagnostic.json'
    if not path.is_file():
        return None
    proof = read(path)
    if proof['forwardEligible'] is not False:
        raise ValueError('Late diagnostic has an unexpected admission flag')
    results = {}
    for key, verify in (('funds',verify_funds),('market',verify_market)):
        binding = proof[key]
        folder = safe_path(PROJECT,binding['path'])
        if sha(folder/'manifest.json') != binding['manifestSha256']:
            raise ValueError('Late diagnostic changed after capture')
        results[key] = verify(folder)
    return results


def compare_recovery(public, expected, restored):
    manifest = read(restored/'recovery.json')
    if (manifest['exportTrigger']!=expected['exportTrigger']
            or manifest['nightExports']!=expected['nightExports']
            or manifest['nightReceiptCoverage']!=expected['nightReceiptCoverage']):
        raise ValueError('Second disk recovery does not belong to the verified night batch')
    return dict(ledger=matching_files(public/'ledger',restored/'ledger'),
                archive=matching_files(public/'pack/archive',restored/'live-pack/archive'))


def reproduce(recovered=None, live_spool=None, git_check=False):
    prepared = read(REPORT/'preparation.json')
    candidate = verify_prepared(PROJECT,prepared,spool=live_spool,label_journal=LABEL_JOURNAL,
                                preseal_expectation=PRESEAL,git_index=git_check)
    if candidate['presealComparison']['status']!='matched':
        raise ValueError('Fourth label differs from the independent accounting')
    catalog = read(PROJECT/CATALOG)
    row, = [row for row in catalog['batches'] if row['batchId'] in prepared['observations']['unpublishedBatchIds']]
    receipt = read(PROJECT/row['receipt'])
    pack = PROJECT/row['pack']
    jobs = verify_night_jobs(DAY,read_journal(REPORT/'export-journal.jsonl'),
                            read_journal(REPORT/'backup-journal.jsonl'),receipt)
    known = interim_receipt_audit(PROJECT,pack,receipt)
    cutoff = instant(receipt['asOf'])
    with TemporaryDirectory(prefix='etf-night-verification-') as temporary:
        restored = Path(temporary)/'evidence'
        recovery = audit(PROJECT,catalog,destination=restored)
        root, store = restored/'ledger', restored/'pack/archive'
        session = verify_session(PROJECT,restored,DAY,recovery['publishedThrough'])
        assessment = verify_published_evaluation(PROJECT,restored,recovery['publishedThrough'])
        if (session['decision'] is None or len(session['opening']['receipts'])!=2
                or session['opening']['issues'] or assessment['status']!='reproduced'):
            raise ValueError('Night recovery did not reproduce the sealed decision, openings or evaluation')
        monthly = monthly_research_view(root,store,'2026-12',cutoff)
        ledger = sample_ledger(root,store,cutoff)
        compared = compare_recovery(restored,jobs['backup']['summary'],recovered) if recovered is not None else None
    calendar = [row for row in read(pack/'index.json')['receipts'] if row['kind']=='calendar-watch']
    return dict(schemaVersion=1, jobs=jobs, interimReceipts=known, candidate=candidate, lateDiagnostic=late_diagnostic(),
                session=session, assessment=assessment, calendar=calendar,
                monthly=dict(sources=monthly['report']['sources'],qualified=monthly['report']['qualified'],
                             expected=monthly['report']['expected'],study=monthly['studyProgress']),
                outOfSamplePairs=ledger['assessments'], comparedBackupFiles=compared)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recovered',type=Path)
    parser.add_argument('--live-spool',type=Path)
    parser.add_argument('--git-index',action='store_true')
    args=parser.parse_args()
    result=reproduce(args.recovered,args.live_spool,args.git_index)
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
