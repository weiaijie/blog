"""Prepare one checked release for daily accounts and independent research evidence."""
import argparse
from datetime import date, datetime, timezone
from hashlib import new as new_digest, sha256
import json
from os import fsdecode
from pathlib import Path
from subprocess import PIPE, run
from tempfile import TemporaryDirectory

from audit_observation_repository import (
    CATALOG, audit, compare_verified_preseal, verify_label_batch, verify_session, verify_session_label,
)
from check_session_transition import check_operation
from observation_decision_status import decision_row
from observation_label_run_audit import audit_run, read_journal
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import create, encoded, read, sha
from observation_price_inputs import admitted_operation, published_account_bundle
from pack_observation_evidence import put
from prepare_forward_failures import stage_failures
from prepare_forward_publication import ACTIVE, prepare as prepare_account
from prepare_observation_publication import prepare as prepare_observations

ROOT = Path(__file__).resolve().parents[1]
STATUS = 'site/operation_status.json'
POINTERS = {ACTIVE, CATALOG, STATUS}


def account_days(project, source, published, active, observed):
    if published['as_of'] > active['as_of']:
        raise ValueError('The production account is older than the published account')
    if published != active:
        selected = admitted_operation(project, date.fromisoformat(published['as_of']), observed,
                                      require_account_binding=True)
        if selected is None or published_account_bundle(project, selected[0], observed)[0] != published:
            raise ValueError('The published starting account does not verify')
    cursor, dates = active, []
    while cursor['as_of'] > published['as_of']:
        day = date.fromisoformat(cursor['as_of'])
        selected = admitted_operation(source, day, observed, require_account_binding=True, first=True)
        if selected is None or selected[0]['account_after'] != cursor:
            raise ValueError(f'Production account publication is unavailable or inconsistent for {day}')
        before = selected[0]['account_before']
        if not before or before['as_of'] >= cursor['as_of']:
            raise ValueError(f'Production account history does not advance at {day}')
        dates.append(day)
        cursor = before
    if cursor != published:
        raise ValueError('Production account history does not extend the published checkpoint')
    return reversed(dates)


def include_file(project, delta, source_file, name, digest, files):
    prior = safe_path(project, name)
    if prior.is_file():
        existing = sha(prior)
        if existing == digest:
            if name in files and files[name] != digest:
                raise ValueError(f'Conflicting prepared versions for {name}')
            return
        if name not in POINTERS:
            raise ValueError(f'Published immutable evidence differs for {name}')
    target = safe_path(delta, name)
    put(source_file, target, digest)
    files[name] = digest


def failure_days(source, earliest, observed):
    today = observed.astimezone(TZ).date()
    for stamp in sorted({path.parent.name.split('T', 1)[0]
                         for path in (source/'reports/operations').glob('*/result.json')}):
        try:
            day = datetime.strptime(stamp, '%Y%m%d').date()
        except ValueError:
            continue
        if earliest <= day <= today:
            yield day


def prepare(project, source, spool, output, observed, *, failure_since=None):
    project, source, spool, output = (path.resolve() for path in (project, source, spool, output))
    if output.exists() or any(output.is_relative_to(root) or root.is_relative_to(output)
                              for root in (project, source, spool)):
        raise ValueError('Prepare into a new directory outside the published and production trees')

    baseline_hashes = {name: sha(safe_path(project, name)) for name in (ACTIVE, CATALOG)}
    published, active = read(project/ACTIVE), read(source/ACTIVE)
    published_day = date.fromisoformat(published['as_of'])
    failure_from = min(failure_since or published_day, published_day)
    live_pointer_hash = sha(source/ACTIVE)
    dates = list(account_days(project, source, published, active, observed))
    results, failures, files = [], [], {}

    # The final rename publishes only a fully checked candidate. Temporary work stays on the
    # output volume and is never written into the running collectors or the Git checkout.
    with TemporaryDirectory(prefix='.etf-release-', dir=output.parent) as scratch:
        stage = Path(scratch)
        prepared = stage/'release'
        delta = prepared/'project'
        delta.mkdir(parents=True)
        expected = baseline_hashes[ACTIVE]
        for day in dates:
            candidate = stage/f'account-{day}'
            result = prepare_account(source, candidate, day, observed, historical=True)
            if result['status'] != 'prepared' or result['previousPointerSha256'] != expected:
                raise ValueError(f'Account publication does not extend the expected pointer for {day}')
            source_tree = candidate/'project'
            for name, digest in result['fileSha256'].items():
                include_file(project, delta, safe_path(source_tree, name), name, digest, files)
            receipt_name = f"reports/operations/{result['publication']['operation']}/result.json"
            receipt = read(safe_path(source_tree, receipt_name))
            expected = sha256(encoded(receipt['account_after'])).hexdigest()
            if day == dates[-1]:
                if expected != live_pointer_hash:
                    raise ValueError('Final prepared account does not match the production pointer bytes')
                include_file(project, delta, source_tree/receipt_name, STATUS, sha(source_tree/receipt_name), files)
            results.append(dict(session=str(day), checkpointSha256=result['checkpointSha256'],
                                finishedAt=result['finishedAtUtc']))

        for day in failure_days(source, failure_from, observed):
            candidate = stage/f'failure-{day}'
            failure = stage_failures(source, candidate, day, observed)
            source_tree = candidate/'project'
            for attempt in failure['attempts']:
                name = attempt['operation']+'/result.json'
                digest = failure['fileSha256'][name]
                if not (project/name).is_file() or sha(project/name) != digest:
                    failures.append(attempt)
            for name, digest in failure['fileSha256'].items():
                include_file(project, delta, safe_path(source_tree, name), name, digest, files)

        independent = stage/'independent'
        batches = prepare_observations(project, spool, independent, observed=observed)
        if batches['status'] == 'prepared':
            for path in sorted((independent/'reports').rglob('*')):
                if path.is_file():
                    name = path.relative_to(independent).as_posix()
                    include_file(project, delta, safe_path(independent, name), name, sha(path), files)
        if (batches['baseCatalogSha256'] != baseline_hashes[CATALOG]
                or any(sha(safe_path(project, name)) != digest for name, digest in baseline_hashes.items())
                or sha(source/ACTIVE) != live_pointer_hash):
            raise ValueError('Published or production pointers advanced during release preparation')

        report = dict(schemaVersion=1, status='prepared' if files else 'up_to_date',
                      observedAt=observed.isoformat(), baseSha256=baseline_hashes,
                      accountPublishedThrough=published['as_of'], accountPreparedThrough=active['as_of'],
                      accountDays=results, failedAttempts=failures, failureScanFrom=str(failure_from), observations=batches,
                      fileSha256=files)
        if files:
            create(prepared/'preparation.json', report)
            if output.exists():
                raise ValueError('Release destination appeared during preparation')
            prepared.rename(output)
    return report


def verify_prepared_accounts(project, report):
    observed = instant(report['observedAt'])
    expected = report['baseSha256'][ACTIVE]
    previous_day = report['accountPublishedThrough']
    verified = []
    for account in report['accountDays']:
        day = account['session']
        match = admitted_operation(project, date.fromisoformat(day), observed,
                                   require_account_binding=True, first=True)
        if match is None:
            raise ValueError(f'Prepared account publication is missing for {day}')
        receipt, operation = match
        replay = check_operation(operation, root=project)
        if (day <= previous_day or receipt['account_before']['as_of'] != previous_day
                or sha256(encoded(receipt['account_before'])).hexdigest() != expected
                or replay['status'] != 'timer_published_new_sessions' or day not in replay['sessions_appended']
                or replay['checkpoint'] != account['checkpointSha256']
                or instant(receipt['finished_at_utc']) != instant(account['finishedAt'])):
            raise ValueError(f'Prepared account chain does not reproduce for {day}')
        expected = sha256(encoded(receipt['account_after'])).hexdigest()
        previous_day = day
        verified.append(dict(account, operation=operation.name, accounts=replay['accounts']))
    pointer = safe_path(project, ACTIVE)
    if (sha(pointer) != expected or read(pointer)['as_of'] != previous_day
            or previous_day != report['accountPreparedThrough']):
        raise ValueError('Candidate account pointer does not match the prepared endpoint')
    return verified


def git_evidence_objects(project, revision):
    """Read the regular file objects at stage zero or in one pinned Git commit."""
    def git(*args):
        result = run(['git','-C',str(project),*args],stdout=PIPE,stderr=PIPE)
        if result.returncode:
            raise ValueError(f'Cannot read candidate Git evidence ({args[0]})')
        return result.stdout

    object_format = git('rev-parse','--show-object-format').decode('ascii').strip()
    commit = None
    if revision is None:
        listing = git('ls-files','--stage','-z','--','.')
    else:
        commit = git('rev-parse','--verify','--end-of-options',revision+'^{commit}').decode('ascii').strip()
        listing = git('ls-tree','-r','-z',commit,'--','.')
    objects = {}
    for row in listing.split(b'\0'):
        if not row:
            continue
        metadata, name = row.split(b'\t',1)
        mode, middle, end = metadata.split()
        if mode in (b'100644', b'100755'):
            if commit and middle == b'blob':
                objects[fsdecode(name)] = end.decode('ascii')
            elif commit is None and end == b'0':
                objects[fsdecode(name)] = middle.decode('ascii')
    return object_format, commit, objects


def preseal_public_prefix(project, destination, catalog, checked, expected, entry):
    """Bind a matching calculation to the earlier archive it claims to have used."""
    manifest = expected['independentPublicManifestSha256']
    cited_cutoff = instant(expected['independentPublicCutoff'])
    proof = dict(manifestSha256=manifest, citedCutoff=cited_cutoff.isoformat())
    batch = next((row for row in checked['batchTimeline'] if row['packManifestSha256'] == manifest), None)
    if batch is not None:
        proof.update(batchId=batch['batchId'], evidenceCutoff=batch['evidenceCutoffAt'], sealedAt=batch['sealedAt'])
    elif manifest == catalog['seed']['manifestSha256']:
        seed = safe_path(project, catalog['seed']['pack'])
        proof.update(batchId=None, evidenceCutoff=read(seed/'index.json')['asOf'], sealedAt=None)
    else:
        return dict(proof, status='preseal_public_prefix_unknown')
    if instant(proof['evidenceCutoff']) != cited_cutoff:
        return dict(proof, status='preseal_public_prefix_cutoff_mismatch')
    if proof['sealedAt'] is not None and instant(proof['sealedAt']) > instant(expected['marketAsOf']):
        return dict(proof, status='preseal_public_prefix_sealed_late')

    earlier = verify_session(project, destination, entry, proof['evidenceCutoff'])
    if earlier['status'] != 'eligible_inputs' or earlier['decision'] != expected['decision']:
        return dict(proof, status='preseal_public_prefix_decision_mismatch')
    actual_opening = sorted(earlier['opening']['receipts'], key=lambda row: row['receipt'])
    if actual_opening != sorted(expected['openingReceipts'], key=lambda row: row['receipt']):
        return dict(proof, status='preseal_public_prefix_opening_mismatch')
    if earlier['label']['receipt'] is not None:
        return dict(proof, status='preseal_public_prefix_already_has_label')
    return dict(proof, status='verified')


def verify_prepared(project, report, *, spool=None, label_journal=None, preseal_expectation=None,
                    git_index=False, git_commit=None):
    """Check a candidate after the prepared raw-byte delta has been overlaid."""
    project = project.resolve()
    files = report['fileSha256']
    if report['schemaVersion'] != 1 or report['status'] != 'prepared' or not files:
        raise ValueError('Use the preparation receipt of a nonempty release')
    git_check = git_index or git_commit is not None
    if git_check:
        object_format, commit, objects = git_evidence_objects(project, git_commit)
    for name, digest in files.items():
        path = safe_path(project, name)
        if not path.is_file():
            raise ValueError(f'Candidate file differs from the prepared delta: {name}')
        body = path.read_bytes()
        if sha256(body).hexdigest() != digest:
            raise ValueError(f'Candidate file differs from the prepared delta: {name}')
        if git_check:
            header = f'blob {len(body)}\0'.encode('ascii')
            git_digest = new_digest(object_format, header)
            git_digest.update(body)
            if objects.get(name) != git_digest.hexdigest():
                raise ValueError(f'Candidate Git object differs from the prepared delta: {name}')

    observed = instant(report['observedAt'])
    accounts = verify_prepared_accounts(project, report)
    failed = []
    for failure in report['failedAttempts']:
        folder = safe_path(project, failure['operation'])
        replay = check_operation(folder, root=project)
        receipt = read(folder/'result.json')
        finished = instant(receipt['finished_at_utc'])
        if (replay['status'] != 'failed' or finished != instant(failure['finishedAt'])
                or finished > observed or receipt['account_through'] != failure['accountThrough']):
            raise ValueError(f"Prepared failure receipt does not match: {failure['operation']}")
        for name, digest in failure['manifestSha256'].items():
            if sha(safe_path(project, name)) != digest:
                raise ValueError(f'Prepared failure manifest differs: {name}')
        failed.append(folder.name)

    observation = report['observations']
    pending = observation['unpublishedBatchIds']
    path = safe_path(project, CATALOG)
    catalog = read(path)
    expected_catalog = observation.get('preparedCatalogSha256', observation['baseCatalogSha256'])
    if (sha(path) != expected_catalog or observation['baseCatalogSha256'] != report['baseSha256'][CATALOG]
            or (pending and [batch['batchId'] for batch in catalog['batches'][-len(pending):]] != pending)):
        raise ValueError('Candidate independent catalog does not match preparation')
    result = dict(schemaVersion=1, status='verified', candidateFiles=len(files),
                  accountThrough=report['accountPreparedThrough'], verifiedAccountDays=accounts,
                  verifiedFailedOperations=failed)
    with TemporaryDirectory(prefix='etf-release-check-') as temporary:
        destination = Path(temporary)/'evidence' if pending or preseal_expectation is not None else None
        checked = audit(project, catalog, live_spool=spool, destination=destination, include_batch_timeline=True)
        if (instant(checked['publishedThrough']) > observed or
                any(instant(batch['sealedAt']) > observed for batch in checked['batchTimeline'])):
            raise ValueError('Candidate includes independent evidence sealed after the release observation time')
        expected_cutoff = observation.get('preparedThrough', observation['currentlyPublishedThrough'])
        if (instant(checked['publishedThrough']) != instant(expected_cutoff)
                or (pending and checked['publishedManifestSha256'] != observation['preparedManifestSha256'])):
            raise ValueError('Candidate evidence chain does not match the prepared cutoff')
        labels = [verify_label_batch(project, destination, catalog, batch) for batch in pending]
        if label_journal is not None and labels:
            entries = read_journal(label_journal)
            for label in labels:
                label['labelRunAudit'] = audit_run(label, entries)
        if preseal_expectation is not None:
            body = preseal_expectation.read_bytes()
            expected = json.loads(body)
            entry = date.fromisoformat(expected['entryDay'])
            cutoff = instant(checked['publishedThrough'])
            root, store = destination/'ledger', destination/'pack/archive'
            decision = decision_row(root, store, entry, cutoff, planned=True)
            formal = verify_session_label(project, root, store, entry, cutoff, decision)
            comparison = compare_verified_preseal(root, expected, formal, cutoff)
            if comparison['status'] == 'matched' and expected.get('schemaVersion') == 2:
                prefix = preseal_public_prefix(project, destination, catalog, checked, expected, entry)
                comparison['publicPrefix'] = prefix
                if prefix['status'] != 'verified':
                    comparison['status'] = prefix['status']
            result['presealComparison'] = dict(comparison, expectationSha256=sha256(body).hexdigest())
    result.update(publishedEvidence=checked, labelBatches=labels)
    if git_check:
        result['gitEvidence'] = dict(source='commit' if commit else 'index', commit=commit, files=len(files))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=ROOT, help='Published checkout or overlaid candidate')
    parser.add_argument('--source', type=Path, help='Running Ubuntu account project')
    parser.add_argument('--spool', type=Path, help='Sealed independent exports')
    parser.add_argument('--output', type=Path, help='New directory for the checked delta')
    parser.add_argument('--failure-since', type=date.fromisoformat,
                        help='Also prepare omitted scheduled failures from this earlier exchange date')
    parser.add_argument('--verify-prepared', type=Path, metavar='PREPARATION_JSON',
                        help='Verify the overlaid candidate against this preparation receipt')
    parser.add_argument('--label-journal', type=Path,
                        help='Reconcile saved systemd label results with each candidate export batch')
    parser.add_argument('--preseal-expectation', type=Path,
                        help='Compare the formal label at the candidate cutoff with earlier independent accounting')
    parser.add_argument('--require-preseal-match', action='store_true',
                        help='Require that comparison to match, keeping the JSON diagnostics on failure')
    git_options = parser.add_mutually_exclusive_group()
    git_options.add_argument('--git-index', action='store_true', help='Check the same evidence bytes in the Git index')
    git_options.add_argument('--git-commit', metavar='REVISION', help='Check the same bytes in a pinned Git commit')
    args = parser.parse_args()
    if args.label_journal is not None and args.verify_prepared is None:
        parser.error('--label-journal requires --verify-prepared')
    if args.preseal_expectation is not None and args.verify_prepared is None:
        parser.error('--preseal-expectation requires --verify-prepared')
    if args.require_preseal_match and args.preseal_expectation is None:
        parser.error('--require-preseal-match requires --preseal-expectation')
    if (args.git_index or args.git_commit is not None) and args.verify_prepared is None:
        parser.error('Git evidence checks require --verify-prepared')
    try:
        if args.verify_prepared:
            if args.source or args.output or args.failure_since:
                parser.error('--source, --output and --failure-since are for release preparation')
            summary = verify_prepared(args.project, read(args.verify_prepared), spool=args.spool,
                                      label_journal=args.label_journal, preseal_expectation=args.preseal_expectation,
                                      git_index=args.git_index,
                                      git_commit=args.git_commit)
        else:
            if not all((args.source, args.spool, args.output)):
                parser.error('Release preparation requires --source, --spool and --output')
            result = prepare(args.project, args.source, args.spool, args.output,
                             datetime.now(timezone.utc), failure_since=args.failure_since)
            summary = dict(status=result['status'], accountPreparedThrough=result['accountPreparedThrough'],
                           accountDays=len(result['accountDays']), failedAttempts=len(result['failedAttempts']),
                           failureScanFrom=result['failureScanFrom'],
                           batches=result['observations']['unpublishedBatchIds'],
                           deferredBatches=result['observations']['deferredBatchIds'],
                           files=len(result['fileSha256']))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, str(error)+'\n')
    if args.require_preseal_match and summary['presealComparison']['status'] != 'matched':
        summary['status'] = 'preseal_check_failed'
    print(json.dumps(summary, ensure_ascii=False, allow_nan=False))
    return 2 if summary['status'] == 'preseal_check_failed' else 0


if __name__ == '__main__':
    raise SystemExit(main())
