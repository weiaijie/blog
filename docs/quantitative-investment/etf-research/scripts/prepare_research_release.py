"""Prepare one checked release for daily accounts and independent research evidence."""
import argparse
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ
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


def prepare(project, source, spool, output, observed):
    project, source, spool, output = (path.resolve() for path in (project, source, spool, output))
    if output.exists() or any(output.is_relative_to(root) or root.is_relative_to(output)
                              for root in (project, source, spool)):
        raise ValueError('Prepare into a new directory outside the published and production trees')

    baseline_hashes = {name: sha(safe_path(project, name)) for name in (ACTIVE, CATALOG)}
    published, active = read(project/ACTIVE), read(source/ACTIVE)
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

        for day in failure_days(source, date.fromisoformat(published['as_of']), observed):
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
        batches = prepare_observations(project, spool, independent)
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
                      accountDays=results, failedAttempts=failures, observations=batches,
                      fileSha256=files)
        if files:
            create(prepared/'preparation.json', report)
            if output.exists():
                raise ValueError('Release destination appeared during preparation')
            prepared.rename(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=ROOT, help='Published Git checkout')
    parser.add_argument('--source', type=Path, required=True, help='Running Ubuntu account project')
    parser.add_argument('--spool', type=Path, required=True, help='Sealed independent exports')
    parser.add_argument('--output', type=Path, required=True, help='New directory for the checked delta')
    args = parser.parse_args()
    try:
        result = prepare(args.project, args.source, args.spool, args.output, datetime.now(timezone.utc))
    except (OSError, ValueError) as error:
        parser.exit(2, str(error)+'\n')
    summary = dict(status=result['status'], accountPreparedThrough=result['accountPreparedThrough'],
                   accountDays=len(result['accountDays']), failedAttempts=len(result['failedAttempts']),
                   batches=result['observations']['unpublishedBatchIds'], files=len(result['fileSha256']))
    print(json.dumps(summary, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
