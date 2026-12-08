"""Bound first-fold training capacity using the known exchange calendar and sealed decisions."""

from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, verified_cutoff
from build_observation_closeout import publication_catalog_at
from observation_calendar_window_audit import window_counts
from observation_decision_status import decision_row
from observation_status import expected_days
from observation_training_coverage import training_coverage
from etf_research.observation_experiment import HORIZON
from etf_research.policy_events import instant
from etf_research.publication import read


PROJECT = Path(__file__).resolve().parents[2]
BATCH = '97eb644e8ce2c6b6d6e847f3fbb5505b718d72e8a2d2192d6e4f1de2705055b6'
CUTOFF = instant('2026-12-08T22:20:00.656876+08:00')


def summarize_capacity(ledger, store, observed):
    preview = training_coverage(ledger, store, observed)
    origin = date.fromisoformat(preview['studyOrigin']['date'])
    fold = date.fromisoformat(preview['firstFoldStart'])
    calendar = window_counts(ledger,origin,observed)[0]
    sessions, unknown = expected_days(ledger, origin, fold-timedelta(days=1), observed=observed)
    full_windows = list(sessions[:max(0,len(sessions)-HORIZON+1)])
    if len(full_windows) != calendar['withinRangeWindows'] or unknown != calendar['calendarMissingYear']:
        raise ValueError('Training window count disagrees with the calendar evidence')

    ready_rows = {row['entryDay']:row['available'] for row in preview['rows'] if row['reason'] is None}
    sealed = {}
    for entry in full_windows:
        result = decision_row(ledger,store,entry,observed,planned=True)
        if result['status'] == 'eligible_inputs':
            latest = result['latest']
            sealed[str(entry)] = dict(archiveSha256=latest['archiveSha256'],
                                      availableVariants=latest['availableVariants'])

    groups = {}
    minimum = preview['minimumTrainingDays']
    for name, progress in preview['comparisons'].items():
        ready = [str(day) for day in full_windows if name in ready_rows.get(str(day),[])]
        excluded = [str(day) for day in full_windows if str(day) in sealed
                    and not sealed[str(day)]['availableVariants'][name]]
        if len(ready) != progress['readyTrainingDays'] or set(ready).intersection(excluded):
            raise ValueError(f'First-fold training preview does not reconcile for {name}')
        waiting = [str(day) for day in full_windows if str(day) not in ready and str(day) not in excluded]
        known_upper_bound = len(ready) + len(waiting)
        groups[name] = dict(ready=ready, sealedInputExclusions=excluded, remainingKnownWindows=waiting,
                            maximumFromKnownWindows=known_upper_bound,
                            minimumNeededFromCalendarNotYetVerified=max(0,minimum-known_upper_bound))
    return dict(firstFoldStart=preview['firstFoldStart'], minimumTrainingDays=minimum, calendar=calendar,
                groups=groups, sealedDecisionProof=sealed)


def reproduce():
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), BATCH)
    with TemporaryDirectory(prefix='etf-training-calendar-') as directory:
        restored = Path(directory)/'restored'
        chain = audit(PROJECT,catalog,destination=restored)
        observed = verified_cutoff(instant(chain['publishedThrough']), CUTOFF)
        result = summarize_capacity(restored/'ledger',restored/'pack/archive',observed)
    return dict(schemaVersion=1, publicManifestSha256=BATCH, asOf=observed.isoformat(), **result)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
