"""Stage original receipts and snapshots from scheduled forward runs that did not publish."""
import argparse
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from check_session_transition import check_operation
from prepare_forward_publication import copy_bundle
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import create, read, sha

ROOT = Path(__file__).resolve().parents[1]


def matched_failures(root, session, observed):
    prefix = session.strftime('%Y%m%dT')
    for path in sorted((root / 'reports/operations').glob(f'{prefix}*/result.json')):
        path = safe_path(root, path.relative_to(root).as_posix())
        receipt = read(path)
        result = receipt.get('result') or {}
        trigger = receipt.get('systemd_trigger') or {}
        if (receipt['phase'] != 'failed' or receipt['mode'] != 'scheduled'
                or not receipt.get('exit_code')
                or result.get('status') != 'blocked' or not result.get('bundle')
                or trigger.get('daily_timer') is not True or not trigger.get('invocation_id')):
            continue
        finished = instant(receipt['finished_at_utc'])
        if finished > observed:
            continue
        operation = path.parent
        bundle = safe_path(root, result['bundle'])
        if bundle.parent != root / 'reports/daily':
            raise ValueError('Unexpected failed daily evidence path')
        started = read(bundle / 'started.json')
        through = date.fromisoformat(started['through'])
        if through != session:
            continue
        replay = check_operation(operation, root=root)
        failure = read(bundle / 'failure.json')
        when = instant(started['created_at_shanghai'])
        if (replay['status'] != 'failed'
                or not instant(receipt['started_at_utc']) <= when <= finished
                or when.astimezone(TZ).date() != session
                or started['offline_replay'] is not False
                or receipt['account_changed'] is not False
                or receipt.get('account_before') is None
                or receipt.get('account_before') != receipt.get('account_after')
                or failure.get('account_published') is not False
                or result != dict(status='blocked', bundle=result['bundle'], **failure)):
            raise ValueError('Inconsistent scheduled failure or account evidence: ' + operation.name)
        yield operation, bundle, receipt, started, failure


def stage_failures(root, output, session, observed):
    root, output = root.resolve(), output.resolve()
    if output.is_relative_to(root) or root.is_relative_to(output):
        raise ValueError('Stage into a new directory separate from the live project')
    attempts = list(matched_failures(root, session, observed))
    report = dict(status='no_failed_daily_receipts', session=str(session),
                  asOf=observed.isoformat(), attempts=[], fileSha256={})
    if not attempts:
        return report
    output.mkdir()
    project = output / 'project'
    project.mkdir()
    for operation, bundle, receipt, started, failure in attempts:
        source_manifests = {}
        snapshots = [safe_path(root, f'data/snapshots/{bundle.name}-{kind}')
                     for kind in ('prices', 'official')]
        for source in [operation, *snapshots]:
            if not source.exists():
                continue
            manifest = source / 'manifest.json'
            digest = sha(manifest)
            report['fileSha256'].update(copy_bundle(root, project, source, digest))
            source_manifests[manifest.relative_to(root).as_posix()] = digest
        # The operation seals its failure result. A blocked daily directory has no publication manifest.
        for file in sorted(bundle.rglob('*')):
            name = file.relative_to(root).as_posix()
            if not safe_path(root, name).is_file():
                continue
            body = file.read_bytes()
            target = safe_path(project, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as handle:
                handle.write(body)
            report['fileSha256'][name] = sha256(body).hexdigest()
        staged_bundle = project / bundle.relative_to(root)
        if (read(project / operation.relative_to(root) / 'result.json') != receipt
                or read(staged_bundle / 'started.json') != started
                or read(staged_bundle / 'failure.json') != failure):
            raise ValueError('Scheduled failure evidence changed during staging')
        report['attempts'].append(dict(operation=operation.relative_to(root).as_posix(),
                                       bundle=bundle.relative_to(root).as_posix(),
                                       finishedAt=receipt['finished_at_utc'],
                                       accountThrough=receipt['account_through'],
                                       error=receipt['result']['error'],
                                       manifestSha256=source_manifests))
    report['status'] = 'prepared'
    create(output / 'preparation.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT)
    parser.add_argument('--session', type=date.fromisoformat, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = stage_failures(args.source, args.output, args.session, datetime.now(timezone.utc))
    print(json.dumps({key: value for key, value in report.items() if key != 'fileSha256'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
