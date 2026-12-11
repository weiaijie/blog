"""Verify the two scheduled nightly releases and their independently recovered evidence."""
import argparse
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_night_backup import receipt_coverage
from audit_observation_night_release import matching_files, verify_night_jobs
from audit_observation_repository import CATALOG, audit, verify_session
from etf_research.publication import read
from observation_label_run_audit import read_journal
from prepare_research_release import verify_prepared

REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
DAYS = (date(2026, 12, 10), date(2026, 12, 11))


def reproduce(recovered=None, recovery_result=None, spool=None):
    prepared = read(REPORT / 'preparation.json')
    candidate = verify_prepared(PROJECT, prepared, spool=spool, label_journal=REPORT / 'label-journal.jsonl')
    catalog = read(PROJECT / CATALOG)
    expected = prepared['observations']['unpublishedBatchIds']
    published = [row for row in catalog['batches'] if row['batchId'] in expected]
    if len(published) != len(DAYS):
        raise ValueError('The published catalog does not contain exactly the two scheduled night batches')
    jobs = {}
    for day, row in zip(DAYS, published, strict=True):
        jobs[str(day)] = verify_night_jobs(
            day, read_journal(REPORT / f'{day}-export.jsonl'), read_journal(REPORT / f'{day}-backup.jsonl'),
            read(PROJECT / row['receipt']),
        )
    with TemporaryDirectory(prefix='etf-d11-public-recovery-') as scratch:
        public = Path(scratch) / 'recovery'
        verified = audit(PROJECT, catalog, destination=public)
        sessions = {str(day): verify_session(PROJECT, public, day, verified['publishedThrough']) for day in DAYS}
        second_disk = None
        if recovered is not None:
            original = jobs[str(DAYS[-1])]['backup']['summary']
            actual = read(recovery_result)
            for field in ('snapshot', 'cutoff', 'nightExports', 'nightReceiptCoverage', 'exportTrigger'):
                if actual[field] != original[field]:
                    raise ValueError('The recovered independent archive belongs to another backup: ' + field)
            bundle = read(recovered / 'recovery.json')
            for field in ('nightExports', 'nightReceiptCoverage', 'exportTrigger'):
                if bundle[field] != original[field]:
                    raise ValueError('The recovered directory differs from the backup result: ' + field)
            coverage = receipt_coverage(read(public / 'pack/index.json'), read(recovered / 'live-pack/index.json'))
            if coverage['readyButAbsentFromExport']:
                raise ValueError('The restored backup contains timely receipts missing from public export')
            second_disk = dict(
                snapshot=actual['snapshot'], receipts=coverage,
                ledgerFiles=matching_files(public / 'ledger', recovered / 'ledger'),
                archiveFiles=matching_files(public / 'pack/archive', recovered / 'live-pack/archive'),
            )
    return dict(candidate=candidate, jobs=jobs, sessions=sessions, secondDisk=second_disk)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recovered', type=Path, help='An already verified restore from the independent disk')
    parser.add_argument('--recovery-result', type=Path, help='Original restore command result for that copy')
    parser.add_argument('--spool', type=Path, help='The original sealed exporter spool')
    args = parser.parse_args()
    if bool(args.recovered) != bool(args.recovery_result):
        parser.error('--recovered and --recovery-result must be used together')
    print(json.dumps(reproduce(args.recovered, args.recovery_result, args.spool), ensure_ascii=False, allow_nan=False))
