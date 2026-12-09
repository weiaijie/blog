"""Reproduce recorded GitHub cutoffs for November coverage and December accounts."""

import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_forward_ledger import audit_forward_accounts
from audit_observation_repository import audit, verify_midterm_review
from build_observation_closeout import from_evidence, forward_publication_at, read_forward_publication
from observation_evaluation_status import latest_evaluation
from observation_public_readback import public_readback_selection
from seal_observation_monthly import monthly_research_view
from etf_research.policy_events import instant


PROJECT = Path(__file__).resolve().parents[2]
ONE_MICROSECOND = timedelta(microseconds=1)
MONTH_READBACK = instant('2026-12-04T13:41:17.120360+08:00')
INDEPENDENT_READBACK = instant('2026-12-09T22:26:16.488898+08:00')
DECEMBER_9_ACCOUNT = instant('2026-12-10T00:26:02.168744+08:00')
DECEMBER_8_ACCOUNT = instant('2026-12-10T00:26:28.276681+08:00')


def reproduce():
    month_before, empty = public_readback_selection(PROJECT, MONTH_READBACK - ONE_MICROSECOND)
    month_proof, month_catalog = public_readback_selection(PROJECT, MONTH_READBACK)
    if empty is not None or month_before['status'] != 'awaiting_readback' or month_proof['batchCount'] != 7:
        raise ValueError('November availability does not match the original GitHub read-back')
    independent_proof, catalog = public_readback_selection(PROJECT, INDEPENDENT_READBACK)
    if independent_proof['batchCount'] != 13:
        raise ValueError('Expected the original December 9 public batch')

    with TemporaryDirectory(prefix='etf-closeout-readback-') as directory:
        month_root = Path(directory) / 'month'
        month_chain = audit(PROJECT, month_catalog, destination=month_root)
        month_at = instant(month_chain['publishedThrough'])
        ledger, store = month_root / 'ledger', month_root / 'pack/archive'
        monthly = monthly_research_view(ledger, store, '2026-11', month_at)
        midterm = verify_midterm_review(PROJECT, ledger, store, month_at)
        if monthly['sourceCoverageReproduced'] is not True or midterm['status'] != 'awaiting_midterm':
            raise ValueError('November or six-month review at the known public time differs')

        restored = Path(directory) / 'independent'
        chain = audit(PROJECT, catalog, destination=restored)
        root, store = restored / 'ledger', restored / 'pack/archive'
        clocks = (
            INDEPENDENT_READBACK,
            DECEMBER_9_ACCOUNT - ONE_MICROSECOND,
            DECEMBER_9_ACCOUNT,
        )
        reports = [
            from_evidence(PROJECT, root, store, chain, public_readback_as_of=clock) for clock in clocks
        ]
        if any(report['status'] != 'observation_in_progress' for report in reports):
            raise ValueError('A premature closeout was produced')
        accounts = [report['forwardPublicReadback'] for report in reports]
        if [row['status'] for row in accounts] != ['awaiting_readback', 'awaiting_readback', 'verified']:
            raise ValueError('December 9 account crossed its public boundary')
        newest = accounts[-1]
        cutoff = instant(newest['hostReadyThrough'])
        public_report = read_forward_publication(PROJECT, newest, cutoff, clocks[-1])
        accounting = audit_forward_accounts(PROJECT, instant(newest['hostReadyAt']),
                                            milestones=public_report['milestones'])
        if (public_report['asOf'] != '2026-12-09' or accounting['verifiedValuations'] != 450
                or accounting['checkpointSha256'] != newest['checkpointSha256']
                or accounting['operation'] != newest['operation']):
            raise ValueError('Account ledger should reproduce all 450 valuations on the selected receipt')

        (_, evaluation), issues = latest_evaluation(root, store, instant('2026-12-08T22:20:00+08:00'))
        older_cutoff = instant(evaluation['asOf'])
        older_before = forward_publication_at(PROJECT, older_cutoff, DECEMBER_8_ACCOUNT - ONE_MICROSECOND)
        older_at = forward_publication_at(PROJECT, older_cutoff, DECEMBER_8_ACCOUNT)
        if (issues['unverified'] or older_before['status'] != 'awaiting_readback'
                or older_at['valuationThrough'] != '2026-12-08'):
            raise ValueError('Historical evaluation should only select the December 8 account once read back')

    return dict(schemaVersion=1, november=dict(before=month_before, selectedCatalog=month_proof,
                coverage={key:monthly['report'][key] for key in ('asOf','expected','qualified')},
                archive=monthly['archive'], studyProgress=monthly['studyProgress'],
                midtermStatus=midterm['status'], midtermCutoff=midterm['cutoffAt']),
                independentCatalog=independent_proof, december9=accounts,
                december9VerifiedValuations=accounting['verifiedValuations'],
                december8=dict(before=older_before, at=older_at))


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
