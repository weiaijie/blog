"""Replay three actual evidence cases from the 13th published batch."""

from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from observation_source_timing import variant_readiness
from etf_research.policy_events import instant
from etf_research.publication import read


PROJECT = Path(__file__).resolve().parents[2]
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'
SESSIONS = ('2026-11-30', '2026-12-07', '2026-12-10')


def verify():
    catalog = publication_catalog_at(PROJECT, read(PROJECT / CATALOG), MANIFEST)
    with TemporaryDirectory(prefix='etf-variant-readiness-') as directory:
        restored = Path(directory) / 'verified'
        proof = audit(PROJECT, catalog, destination=restored)
        checked = instant(proof['publishedThrough'])
        rows = {
            day: variant_readiness(PROJECT, restored / 'ledger', restored / 'pack/archive',
                                   date.fromisoformat(day), checked)
            for day in SESSIONS
        }
    first = rows['2026-11-30']
    margin_only = [
        row for row in first['archiveBoundaries']
        if row['at']['availableVariants']['baseline'] and row['at']['availableVariants']['etf']
        and not row['at']['availableVariants']['margin']
        and row['at']['missingFeatures'].get('stockFinancingBuyShare') == 'matched_margin_basis_missing'
    ]
    if not margin_only or not first['formalDecision']['availableVariants']['margin']:
        raise ValueError('November 27 partial and rebuilt margin groups differ from the original')
    shares, = [row for row in margin_only if row['archiveSha256'].startswith('ad2e807d')]
    if shares['before']['availableVariants']['etf'] or shares['forwardEligible']:
        raise ValueError('The late fund evidence must enter at the partial archive boundary')

    retry = rows['2026-12-07']
    fallback, = [row for row in retry['archiveBoundaries'] if row['archiveSha256'].startswith('cfbaece7')]
    if (not fallback['at']['availableVariants']['etf']
            or not fallback['at']['transportRecoveries']['2026-12-04']['510300']['failedRequests']):
        raise ValueError('The December 4 transport fallback no longer reproduces')

    current = rows['2026-12-10']
    if (current['formalDecision'] is not None or current['cutoffReplay']['availableVariants']
            != dict(baseline=True, policy=False, etf=False, margin=False, combined=False)):
        raise ValueError('December 9 sealed sources should still only permit the baseline at the published cutoff')
    turnover, = [row for row in current['archiveBoundaries'] if row['archiveSha256'].startswith('d9cf6b8c')]
    if turnover['before']['availableVariants']['baseline'] or not turnover['at']['availableVariants']['baseline']:
        raise ValueError('The baseline should become available at the December 9 turnover archive boundary')
    return dict(schemaVersion=1, publishedThrough=proof['publishedThrough'], publishedManifestSha256=MANIFEST,
                comparisons=rows)


if __name__ == '__main__':
    print(json.dumps(verify(), ensure_ascii=False, indent=2, allow_nan=False))
