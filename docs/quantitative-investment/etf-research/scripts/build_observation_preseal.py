"""Reconcile a five-session window before its formal label is published."""
import argparse
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, verify_session
from build_observation_closeout import publication_catalog_at
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha
from observation_decision_status import decision_row
from observation_label_accounting_audit import audit_label_accounting, match_sealed_cases
from observation_label_readiness import input_readiness
from observation_label_status import label_row
from observation_labels import assemble_label


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = 'PROTOCOL_OBSERVATION_V1.md'
ENGINE = 'src/etf_research/observation_experiment.py'


def summarize_case(result, book, dates):
    terminal = book['daily'][-1]
    return dict(
        marks=dict(zip(dates, result['marks'], strict=True)),
        terminalReturn=result['terminalReturn'],
        maxDrawdown=result['maxDrawdown'],
        endingCashCny=terminal['cashCny'],
        availableCashCny=terminal['availableCashCny'],
        dividendReceivableCny=terminal['dividendReceivableCny'],
        commissionCny=book['commissionCny'],
        slippageCny=book['slippageCny'],
        orders=book['orders'],
    )


def verify_window(repository, project, destination, entry, observed, published):
    public_at = instant(published['publishedThrough'])
    if public_at > observed:
        raise ValueError('Select a public evidence version available by the market cutoff')
    proof = verify_session(project, destination, entry, published['publishedThrough'])
    result = dict(schemaVersion=2, entryDay=str(entry),
                  marketAsOf=observed.astimezone(TZ).isoformat(),
                  independentPublicCutoff=public_at.astimezone(TZ).isoformat(),
                  independentPublicManifestSha256=published['publishedManifestSha256'], cases={})
    if proof['status'] != 'eligible_inputs':
        return dict(result, status=proof['status'])
    label_proof = proof['label']
    if label_proof['receipt'] is not None:
        return dict(result, status='formal_label_already_visible',
                    scheduledLabelArchiveSha256=label_proof['receipt']['archiveSha256'])
    if label_proof.get('status') == 'calendar_unverified':
        return dict(result, status='calendar_unverified', decision=proof['decision'])

    root, store = destination/'ledger', destination/'pack/archive'
    options = dict(decision_folder=root/proof['decision']['decisionPath'], allow_catchup=True)
    candidate = assemble_label(project, root, store, entry, observed, **options)
    decision = decision_row(root, store, entry, public_at, planned=True)
    label = label_row(root, store, entry, observed, decision)
    readiness = input_readiness(project, root, store, entry, observed, decision, label)
    result.update(anchorDay=candidate['anchorDay'], holdingDays=candidate['sessions'],
                  notBefore=candidate['notBefore'], decision=proof['decision'],
                  scheduledLabelArchiveSha256=None, gaps=candidate['gaps'], readiness=readiness)
    if candidate['status'] != 'evidence_complete':
        return dict(result, status=candidate['status'])
    if (not readiness or readiness['versionConsistency']['status'] != 'consistent'
            or readiness['holdingClosesVerified'] != readiness['holdingClosesExpected']):
        raise ValueError('Daily price and dividend versions do not reconcile')

    available = max(instant(source['readyAt']) for source in candidate['prices'].values())
    before = assemble_label(project, root, store, entry, available-timedelta(microseconds=1), **options)
    independent = audit_label_accounting(project, root, store, entry, observed, decision,
                                         dict(label, receipt=None, reproducedPayload=None))
    matched = match_sealed_cases(independent['cases'], candidate['labels'])
    dates = ('initial_cash', *candidate['sessions'])
    cases = {allocation: {fee: summarize_case(values, independent['cases'][allocation][fee], dates)
                          for fee, values in scenarios.items()}
             for allocation, scenarios in candidate['labels'].items()}
    return dict(result, status='verified_preseal_comparison', cases=cases, matched=matched,
                beforePublication=dict(status=before['status'], gaps=before['gaps'], asOf=before['observedAt']),
                openingReceipts=candidate['openingEvidence'], marketEvidence=candidate['prices'],
                marketEvidenceAvailableAt=available.astimezone(TZ).isoformat(),
                protocolSha256=sha(repository/PROTOCOL), ledgerEngineSha256=sha(repository/ENGINE))


def run(repository, project, entry, observed, publication_manifest):
    catalog = publication_catalog_at(repository, read(repository/CATALOG), publication_manifest)
    with TemporaryDirectory(prefix='etf-label-preseal-') as temporary:
        destination = Path(temporary)/'verified'
        published = audit(repository, catalog, destination=destination)
        return verify_window(repository, project, destination, entry, observed, published)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--entry', type=date.fromisoformat, required=True)
    parser.add_argument('--market-as-of', type=instant, required=True)
    parser.add_argument('--publication-manifest', required=True)
    parser.add_argument('--price-project', type=Path, default=ROOT)
    args = parser.parse_args()
    result = run(ROOT, args.price_project.resolve(), args.entry, args.market_as_of, args.publication_manifest)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
