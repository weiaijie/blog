"""Verify both opening receipts and their daily-price admission boundaries."""

from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, verified_cutoff
from build_observation_closeout import publication_catalog_at
from observation_labels import check_opens
from observation_opening_audit import audit_openings, compare_opening
from etf_research.policy_events import instant
from etf_research.publication import read


PROJECT = Path(__file__).resolve().parents[2]
BATCH = '97eb644e8ce2c6b6d6e847f3fbb5505b718d72e8a2d2192d6e4f1de2705055b6'
CUTOFF = instant('2026-12-08T22:20:00.656876+08:00')
EPSILON = timedelta(microseconds=1)


def verify_boundaries(restored, row):
    session = date.fromisoformat(row['day'])
    ledger, store = restored/'ledger', restored/'pack/archive'
    attempts = row['attempts']
    close = row['closeCrosscheck']
    if row['issues'] or len(attempts) != 2 or close['status'] != 'opening_matched':
        raise ValueError(f'Opening and daily price verification is incomplete for {session}')

    boundary = []
    for expected, evidence in enumerate(attempts, start=1):
        ready = instant(evidence['readyAt'])
        _, earlier, before_issues = check_opens(ledger, store, session, ready-EPSILON)
        _, visible, after_issues = check_opens(ledger, store, session, ready)
        if before_issues or after_issues or len(earlier) != expected-1 or len(visible) != expected:
            raise ValueError(f'Archive receipt visibility differs at the opening slot for {session}')
        boundary.append(dict(readyAt=ready.isoformat(), receiptsBefore=len(earlier), receiptsAt=len(visible)))

    if any(attempts[0]['responseSha256'][code] == attempts[1]['responseSha256'][code] for code in close['prices']):
        raise ValueError(f'Both opening receipts reuse the same raw response for {session}')
    ready = instant(close['readyAt'])
    quotes, _, _ = check_opens(ledger, store, session, ready)
    earlier = compare_opening(PROJECT, session, ready-EPSILON, quotes)
    current = compare_opening(PROJECT, session, ready, quotes)
    if earlier['status'] != 'awaiting_admitted_close' or current != close:
        raise ValueError(f'Daily price data does not reproduce at the publication boundary for {session}')
    return dict(row, receiptBoundaries=boundary, dailyPriceBoundary=dict(readyAt=ready.isoformat(),
                statusBefore=earlier['status'], statusAt=current['status']))


def reproduce():
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), BATCH)
    with TemporaryDirectory(prefix='etf-opening-reconcile-') as directory:
        restored = Path(directory)/'restored'
        publication = audit(PROJECT, catalog, destination=restored)
        observed = verified_cutoff(instant(publication['publishedThrough']), CUTOFF)
        report = audit_openings(PROJECT, restored, observed)
        days = [verify_boundaries(restored,row) for row in report['days']]
    return dict(schemaVersion=1, publicManifestSha256=BATCH, asOf=observed.isoformat(),
                sessions=len(days), scheduledReceipts=sum(len(row['attempts']) for row in days), days=days)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
