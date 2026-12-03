"""Capture, verify, mirror and restore sealed project evidence."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import argparse, json, sys
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'src'))
from etf_research.evidence_archive import (
    capture, compare, existing_directory, mirror_destination, mirror_preflight, mirror_snapshot,
    publish_archive_bytes, read_archive_manifest, restore, restore_preflight, safe_path, snapshot_delta, verify,
)
from etf_research.publication import encoded, read, sha

MIRROR_FAILED = 3


def mirror_receipt_dir(store, snapshot):
    return safe_path(store, f'mirror-receipts/{snapshot}')


def mirror_captured(store, snapshot, destination):
    manifest, _, _ = read_archive_manifest(store, snapshot)
    receipt = dict(schema_version=1, snapshot=snapshot, source_manifest_sha256=sha(manifest),
                   started_at_utc=datetime.now(timezone.utc).isoformat())
    try:
        source, target = mirror_destination(store, destination)
        if source.stat().st_dev == existing_directory(target).stat().st_dev:
            raise ValueError('Scheduled mirror requires a different filesystem')
        receipt.update(status='verified', result=mirror_snapshot(source, snapshot, target))
    except (OSError, ValueError) as error:
        receipt.update(status='failed', error_type=type(error).__name__, error=str(error))
    receipt['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
    body = encoded(receipt)
    identity = sha256(body).hexdigest()
    path = mirror_receipt_dir(store, snapshot)/f'{identity}.json'
    try:
        publish_archive_bytes(path, body)
    except OSError as error:
        return dict(receipt, receipt_error_type=type(error).__name__, receipt_error=str(error))
    return dict(receipt, receipt_sha256=identity)


def mirror_status(store, snapshot):
    manifest, _, _ = read_archive_manifest(store, snapshot)
    manifest_hash = sha(manifest)
    receipts = []
    for candidate in mirror_receipt_dir(store, snapshot).glob('*.json'):
        path = safe_path(store, f'mirror-receipts/{snapshot}/{candidate.name}')
        value = read(path)
        if (sha(path) != path.stem or value['schema_version'] != 1 or value['snapshot'] != snapshot
                or value['source_manifest_sha256'] != manifest_hash or value['status'] not in ('verified','failed')
                or (value['status'] == 'verified' and value['result']['snapshot'] != snapshot)):
            raise ValueError('Mirror receipt differs from its captured snapshot')
        receipts.append(dict(value, receipt_sha256=path.stem))
    return max(receipts, key=lambda row:row['finished_at_utc'],
               default=dict(snapshot=snapshot, status='no_scheduled_mirror_receipt'))

def main():
    p=argparse.ArgumentParser(); p.add_argument('action', choices=['capture','verify','restore','restore-preflight','compare','mirror','mirror-preflight','mirror-status','delta'])
    p.add_argument('--store', type=Path, required=True); p.add_argument('--snapshot'); p.add_argument('--destination', type=Path)
    p.add_argument('--baseline',help='Earlier verified snapshot for delta')
    p.add_argument('--compress-manifest',action='store_true',help='Store a new archive manifest as gzip')
    p.add_argument('--mirror-store',type=Path,help='Mirror the new capture onto a separate filesystem')
    a=p.parse_args()
    if (a.action=='delta') != (a.baseline is not None): p.error('--baseline is required only for delta')
    if a.compress_manifest and a.action!='capture': p.error('--compress-manifest is only valid for capture')
    if a.mirror_store is not None and a.action!='capture': p.error('--mirror-store is only valid for capture')
    code = 0
    if a.action=='capture':
        result=capture(ROOT,a.store,compress_manifest=a.compress_manifest)
        if a.mirror_store is not None:
            try:
                result['mirror'] = mirror_captured(a.store,result['snapshot'],a.mirror_store)
            except (OSError,ValueError) as error:
                result['mirror'] = dict(snapshot=result['snapshot'],status='failed',
                                        error_type=type(error).__name__,error=str(error))
            if result['mirror']['status'] != 'verified' or 'receipt_sha256' not in result['mirror']:
                code = MIRROR_FAILED
    else:
        if not a.snapshot: p.error('--snapshot required')
        if a.action=='verify': result=dict(snapshot=a.snapshot,verified_files=len(verify(a.store,a.snapshot)['files']))
        elif a.action=='mirror-status':
            result=mirror_status(a.store,a.snapshot)
        elif a.action=='delta':
            result=snapshot_delta(a.store,a.baseline,a.snapshot)
        else:
            if not a.destination: p.error('--destination required')
            operation = {'restore': restore, 'restore-preflight': restore_preflight, 'compare': compare,
                         'mirror': mirror_snapshot, 'mirror-preflight': mirror_preflight}[a.action]
            result=operation(a.store,a.snapshot,a.destination)
    print(json.dumps(result,ensure_ascii=False))
    return code

if __name__=='__main__':raise SystemExit(main())
