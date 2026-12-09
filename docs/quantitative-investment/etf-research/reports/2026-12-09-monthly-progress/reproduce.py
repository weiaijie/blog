"""Rebuild the pre-close monthly progress and identify changes from the prior night."""
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from audit_observation_monthly_progress import completed_monthly_check, dated_coverage_changes
from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from observation_label_run_audit import read_journal
from observation_sample_ledger import sample_ledger
from pack_observation_evidence import merge_packs, restore_ledger, verify
from seal_observation_monthly import monthly_research_view
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import read, sha


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
INTERVALS = ('2026-12-09-fourth-formal-label', '2026-12-09-assessment-progress', REPORT.name)


def verified_interval(directory, output, preceding):
    capture = read(directory/'capture.json')
    package = directory/'evidence.zip'
    if sha(package) != capture['zipSha256'] or instant(capture['pack']['after']) != preceding:
        raise ValueError('Evidence archive did not continue the preceding verified cutoff')
    with ZipFile(package) as zipped:
        for member in zipped.infolist():
            path = safe_path(output, member.filename)
            if member.is_dir() or path.exists():
                raise ValueError('Unexpected or repeated evidence ZIP entry')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(zipped.read(member))
    if sha(output/'manifest.json') != capture['packManifestSha256'] or verify(output) != capture['pack']:
        raise ValueError('The evidence interval differs from its recorded extraction')
    return instant(capture['pack']['asOf'])


def reproduce():
    capture = read(REPORT/'capture.json')
    journal = REPORT/'journal.jsonl'
    if sha(journal) != capture['journalSha256'] or capture['mainExit'] != 0:
        raise ValueError('The monthly process or journal did not verify')
    check = completed_monthly_check(date.fromisoformat(capture['day']), read_journal(journal), capture['managerClock'])
    observed = instant(check['output']['observedAt'])
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), capture['publicManifestSha256'])
    with TemporaryDirectory(prefix='etf-monthly-progress-') as temporary:
        work = Path(temporary)
        public = audit(PROJECT, catalog, destination=work/'public')
        published = instant(public['publishedThrough'])
        paths = [work/'public/pack']
        through = published
        for name in INTERVALS:
            target = work/name
            through = verified_interval(REPORT.parent/name, target, through)
            paths.append(target)
        if through != observed:
            raise ValueError('Monthly coverage sources end at a different cutoff')
        merged = work/'merged'
        merge_packs(paths, merged)
        ledger, store = work/'ledger', merged/'archive'
        restored = restore_ledger(merged, ledger)
        before = monthly_research_view(ledger, store, '2026-12', published)
        december = monthly_research_view(ledger, store, '2026-12', observed)
        november = monthly_research_view(ledger, store, '2026-11', observed)
        previous_november = monthly_research_view(ledger, store, '2026-11', published)
        if (november['archive'] != previous_november['archive']
                or november['report'] != previous_november['report']):
            raise ValueError('The closed November report differs from the previously verified month')
        changes = dated_coverage_changes(before['report'], december['report'], observed)
        active = sample_ledger(ledger, store, observed)
        labels = []
        for day in active['rows']:
            label = day.get('label', {})
            if label.get('status') == 'evidence_complete':
                labels.append(dict(entryDay=day['day'], lastSession=label['sessions'][-1],
                                   readyAt=label['readyAt'], archive=label['latest']['archiveSha256']))
        for month, view in (('2026-11',november),('2026-12',december)):
            cutoff = instant(view['report']['asOf'])
            count = sum(row['entryDay'].startswith(month) and instant(row['readyAt'])<=cutoff for row in labels)
            if count != view['studyProgress']['completedLabels']:
                raise ValueError('The monthly label total differs from its chronology')
    return dict(schemaVersion=1, check=check, restored=restored, publicThrough=public['publishedThrough'],
                previousDecember=before, december=december, november=november, coverageDelta=changes,
                rollingFormalLabels=labels)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
