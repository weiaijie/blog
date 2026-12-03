"""Stage a verified scheduled account publication with its original price evidence."""
import argparse
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from check_session_transition import check_operation
from observation_price_inputs import admitted_operation
from etf_research.evidence_archive import safe_path
from etf_research.publication import create, inside, read, sha, verify_bundle

ROOT = Path(__file__).resolve().parents[1]
ACTIVE = 'config/active_run.json'


def copy_bundle(root, destination, folder, manifest_digest):
    verify_bundle(folder)
    folder_name = folder.relative_to(root).as_posix()
    manifest = folder / 'manifest.json'
    encoded = manifest.read_bytes()
    if sha256(encoded).hexdigest() != manifest_digest:
        raise ValueError('Publication manifest differs from its receipt: ' + folder_name)
    snapshot = {**json.loads(encoded), 'manifest.json': manifest_digest}
    for name, digest in snapshot.items():
        source = safe_path(folder, name)
        body = source.read_bytes()
        if sha256(body).hexdigest() != digest:
            raise ValueError('Publication input changed during staging: ' + name)
        target = safe_path(destination, f'{folder_name}/{name}')
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as output:
            output.write(body)
    verify_bundle(destination / folder_name)
    return {f'{folder_name}/{name}': digest for name, digest in snapshot.items()}


def prepare(root, output, session, observed, *, historical=False):
    root, output = root.resolve(), output.resolve()
    if output.is_relative_to(root) or root.is_relative_to(output):
        raise ValueError('Stage into a new directory separate from the live project')
    pointer_path = safe_path(root, ACTIVE)
    pointer_bytes = pointer_path.read_bytes()
    pointer = json.loads(pointer_bytes)
    active = date.fromisoformat(pointer['as_of'])
    if active < session:
        return dict(status='awaiting_publication', session=str(session), activeThrough=str(active))
    if active > session and not historical:
        raise ValueError('The requested session is older than the active checkpoint')
    is_current = active == session
    selected = admitted_operation(root, session, observed, require_account_binding=True, first=True)
    if selected is None:
        return dict(status='awaiting_publication_receipt', session=str(session), activeThrough=str(active))
    record, operation = selected
    operation_digest = sha(operation / 'manifest.json')
    transition = check_operation(operation, root=root)
    published_pointer = record['account_after']
    if (transition['status'] != 'timer_published_new_sessions'
            or (is_current and pointer != published_pointer)
            or str(session) not in transition['sessions_appended']):
        raise ValueError('Checkpoint lacks a matching scheduled extension')
    bundle = inside(root, published_pointer['bundle'])
    snapshots = root / 'data/snapshots'
    ready = read(bundle / 'ready.json')
    source_manifests = ready['input_sha256']
    folders = {operation: operation_digest, bundle: published_pointer['bundle_manifest_sha256']}
    for kind in ('prices', 'official'):
        snapshot = snapshots / transition[kind]
        manifest = (snapshot / 'manifest.json').relative_to(root).as_posix()
        folders[snapshot] = source_manifests[manifest]
    output.mkdir(parents=True, exist_ok=False)
    project = output / 'project'
    project.mkdir()
    files = {}
    for folder, digest in folders.items():
        files.update(copy_bundle(root, project, folder, digest))
    if pointer_path.read_bytes() != pointer_bytes:
        raise ValueError('Active checkpoint advanced during staging')
    if is_current:
        target = project / ACTIVE
        target.parent.mkdir()
        with target.open('xb') as stream:
            stream.write(pointer_bytes)
        files[ACTIVE] = sha(target)
    report = dict(status='prepared', session=str(session), previousPointerSha256=ready['previous_pointer_sha256'],
                  checkpointSha256=published_pointer['checkpoint_sha256'], publication=transition,
                  finishedAtUtc=record['finished_at_utc'], fileSha256=files)
    create(output / 'preparation.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT, help='Ubuntu production daily project')
    parser.add_argument('--session', type=date.fromisoformat, required=True)
    parser.add_argument('--output', type=Path, required=True, help='A new staging directory')
    parser.add_argument('--historical', action='store_true',
                        help='Allow an older receipt and stage its evidence without an active pointer')
    args = parser.parse_args()
    result = prepare(args.source, args.output, args.session, datetime.now(timezone.utc),
                     historical=args.historical)
    print(json.dumps({key: value for key, value in result.items() if key != 'fileSha256'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
