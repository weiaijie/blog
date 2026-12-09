"""Audit the frozen forward-account publications and their actual historical clocks."""

import argparse
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from audit_forward_ledger import audit_forward_accounts
from forward_milestones import publication_report, reconcile_milestone, report
from forward_public_readback import public_summary
from observation_price_inputs import published_account_bundle
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha, verify_bundle


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
END = instant('2026-12-09T17:10:15.281450+08:00')
PRIMARY = 'monthly_50_50_base'
MICROSECOND = timedelta(microseconds=1)


def local(clock):
    return clock.astimezone(TZ).isoformat()


def operation_records(through):
    matches, unbound = [], []
    for path in (PROJECT/'reports/operations').glob('*/result.json'):
        result = read(path)
        output = result.get('result') or {}
        if result['phase'] != 'success' or result['exit_code'] != 0 or output.get('status') != 'published':
            continue
        ready = instant(result['finished_at_utc'])
        if ready > through:
            continue
        name = path.parent.relative_to(PROJECT).as_posix()
        if result.get('account_after') is None:
            unbound.append(dict(operation=name, mode=result['mode'], reportedDay=output['as_of'],
                                finishedAt=local(ready), resultSha256=sha(path)))
        else:
            matches.append((ready,path.parent,result))
    return sorted(matches), sorted(unbound,key=lambda row:row['finishedAt'])


def bundle_checkpoint(pointer):
    bundle = safe_path(PROJECT,pointer['bundle'])
    verify_bundle(bundle)
    path = safe_path(PROJECT,pointer['checkpoint'])
    state = read(path)
    if (path != bundle/'forward_checkpoint.json' or sha(bundle/'manifest.json') != pointer['bundle_manifest_sha256']
            or state['as_of'] != pointer['as_of'] or state['checkpoint_sha256'] != pointer['checkpoint_sha256']):
        raise ValueError('The initial pointer does not match its original bundle')
    return bundle, state


def confirm_boundary(ready, current, previous, state):
    earlier = publication_report(PROJECT,ready-MICROSECOND)
    expected = earlier['checkpointSha256'] if earlier else None
    latest = publication_report(PROJECT,ready)
    if (expected != previous or latest['checkpointSha256'] != state['checkpoint_sha256']
            or latest['publication']['operation'] != current.relative_to(PROJECT).as_posix()
            or instant(latest['publication']['availableAt']) != ready):
        raise ValueError(f'Formal publication changed before its recorded ready time on {state["as_of"]}')
    return latest


def account_audit(through):
    candidates, unbound = operation_records(through)
    first, _, first_record = candidates[0]
    seed_pointer = first_record['account_before']
    seed_bundle, seed = bundle_checkpoint(seed_pointer)
    initial = report(PROJECT,seed,first-MICROSECOND)
    previous_pointer, previous_state, previous_bound = seed_pointer, seed, None
    files = {seed_bundle/'manifest.json', seed_bundle/'forward_checkpoint.json'}
    releases = []
    for ready, folder, recorded in candidates:
        pointer, bundle, checked, _ = published_account_bundle(PROJECT,recorded,ready)
        state = read(bundle/'forward_checkpoint.json')
        if (recorded['account_before'] != previous_pointer or checked != ready
                or pointer['as_of'] <= previous_pointer['as_of']
                or not reconcile_milestone(state,previous_state)):
            raise ValueError(f'An actual prior account valuation was revised or an operation was skipped: {folder.name}')
        summary = confirm_boundary(ready,folder,previous_bound,state)
        original_days = previous_state['portfolios'][PRIMARY]['daily']
        current_days = state['portfolios'][PRIMARY]['daily']
        dates = [row['date'] for row in current_days[len(original_days):]]
        files.update(folder/name for name in ('manifest.json','started.json','result.json'))
        files.update(bundle/name for name in ('manifest.json','ready.json','forward_checkpoint.json'))
        releases.append(dict(valuationThrough=state['as_of'], checkedValuationDates=dates,
                             operation=summary['publication']['operation'], mode=recorded['mode'],
                             actualReadyAt=local(ready), originalBundle=pointer['bundle'],
                             beforeCheckpoint=previous_bound, expectedPredecessor=previous_pointer['checkpoint_sha256'],
                             afterCheckpoint=state['checkpoint_sha256'], accountValuations=18*len(current_days),
                             endCny=summary['progress'][PRIMARY]['endingCny']))
        previous_pointer, previous_state, previous_bound = pointer, state, state['checkpoint_sha256']

    closeout = audit_forward_accounts(PROJECT,through)
    last = publication_report(PROJECT,through)
    if (closeout['checkpointSha256'] != previous_bound or last['checkpointSha256'] != previous_bound or
            any(row['netAnnualized'] is not None for row in last['progress'].values()) or
            any(row['accounts'] is not None for row in last['milestones'])):
        raise ValueError('As-of audit differs from the original ledger or prematurely generated a milestone')
    files.add(PROJECT/'PROTOCOL_V1.md')
    files.update(safe_path(PROJECT,proof['path']) for proof in closeout['sourceEvidence'])
    manifest = {path.relative_to(PROJECT).as_posix():sha(path) for path in sorted(files)}
    summary = last['progress'][PRIMARY]
    return dict(schemaVersion=1, accountEvidenceThrough=local(through), seed={
                    key:initial[key] for key in ('anchorOn','asOf','valuationSessions','checkpointSha256')},
                unboundOperationalRecords=unbound, firstBoundPublication=releases[0], releases=releases,
                valuationSessions=closeout['valuationSessions'], returnIntervals=closeout['returnIntervals'],
                verifiedValuations=closeout['verifiedValuations'], totalSimulatedTrades=closeout['simulatedTrades'],
                primary=dict(account=PRIMARY,**summary), milestones=last['milestones'], inputManifest=manifest)

def verify_api(base,result):
    selected = [row for row in result['releases'] if row['valuationThrough'] in (
        '2026-11-09','2026-11-24','2026-11-25','2026-11-26','2026-12-09')]
    cases = []
    for row in selected:
        ready = instant(row['actualReadyAt'])
        for boundary, clock in (('before',ready-MICROSECOND),('at',ready)):
            expected = publication_report(PROJECT,clock)
            target = '/api/v1/research/forward-milestones?'+urlencode(dict(asOf=clock.isoformat()))
            try:
                with urlopen(base.rstrip('/')+target,timeout=30) as reply:
                    body, status = reply.read(), reply.status
            except HTTPError as reply:
                body, status = reply.read(), reply.code
            actual = json.loads(body)
            if expected is not None and 'githubReadback' in actual:
                expected['githubReadback'] = public_summary(PROJECT,clock)
            if (status != (200 if expected is not None else 404) or
                    (expected is not None and actual != expected)):
                raise ValueError(f'Live milestone API differs at {boundary} {row["valuationThrough"]}')
            cases.append(dict(valuationBoundary=row['valuationThrough'], boundary=boundary,
                              target=target, status=status, responseSha256=sha256(body).hexdigest(),
                              observedThrough=actual.get('asOf'), checkpointSha256=actual.get('checkpointSha256')))
    return cases


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', help='Also compare the running milestone API at the original receipt clocks')
    args = parser.parse_args()
    result = account_audit(END)
    if args.base:
        result = dict(accountEvidenceThrough=result['accountEvidenceThrough'], cases=verify_api(args.base,result))
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
