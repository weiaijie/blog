"""Compare public source values and underlying response windows at two verified cutoffs."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, verified_cutoff
from build_observation_closeout import publication_catalog_at
from observation_source_versions import audit_source_versions
from etf_research.policy_events import instant
from etf_research.publication import inside, read, sha


PROJECT = Path(__file__).resolve().parents[2]
BATCH = '97eb644e8ce2c6b6d6e847f3fbb5505b718d72e8a2d2192d6e4f1de2705055b6'
PRIOR = instant('2026-12-03T22:20:00.673760+08:00')
LATEST = instant('2026-12-08T22:20:00.656876+08:00')


def series_id(row):
    return row['valuationDay'], row['field'], row['symbol']


def counts(report):
    summary = {name:report[name] for name in (
        'asOf', 'verifiedCaptureAttempts', 'attemptsWithoutCoverage', 'changedSeries', 'valueChanges',
    )}
    states = Counter(row['state'] for series in report['series'] for row in series['observations'])
    return dict(summary, series=len(report['series']), observations=sum(states.values()), byState=dict(states))


def compare_response_windows(ledger, series, rows_key, date_key):
    observations = series['observations']
    changed = next(index for index, row in enumerate(observations) if row['state'] == 'same_value_different_response')
    samples = []
    for row in observations[changed-1:changed+1]:
        path = inside(ledger, row['responsePath'])
        if sha(path) != row['responseSha256']:
            raise ValueError('Source response does not match its recorded digest')
        dates = [value[date_key] for value in read(path)[rows_key]]
        samples.append(dict(row, returnedDates=dates))
    return dict(valuationDay=series['valuationDay'], field=series['field'], symbol=series['symbol'], samples=samples)


def reproduce():
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), BATCH)
    with TemporaryDirectory(prefix='etf-versions-reconcile-') as directory:
        restored = Path(directory)/'restored'
        publication = audit(PROJECT, catalog, destination=restored)
        latest_cutoff = verified_cutoff(instant(publication['publishedThrough']), LATEST)
        previous, current = (audit_source_versions(restored, cutoff) for cutoff in (PRIOR, latest_cutoff))
        index = {series_id(row):row for row in current['series']}
        for old in previous['series']:
            at_prior = [row for row in index[series_id(old)]['observations'] if instant(row['archivedAt']) <= PRIOR]
            if at_prior != old['observations']:
                raise ValueError(f'Earlier version history does not reconcile for {series_id(old)}')
        ledger = restored/'ledger'
        examples = [compare_response_windows(ledger, index[key], rows, named_date) for key, rows, named_date in (
            (('2026-12-04', 'financingBalanceCny', 'SSE'), 'result', 'opDate'),
            (('2026-12-07', 'unitNavCny', '510300'), 'dataList', 'date'),
        )]
    return dict(schemaVersion=1, publicManifestSha256=BATCH, prior=counts(previous), latest=counts(current),
                priorObservationsUnchanged=True,
                latestValuationDay=[row for row in current['series'] if row['valuationDay']=='2026-12-08'],
                changes=[row for row in current['series'] if row['valueChanges']], examples=examples)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
