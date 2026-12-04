"""Keep a restorable cross-volume copy of the live independent research evidence."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from etf_research.evidence_archive import (
    capture, existing_directory, mirror_destination, object_path, restore, restore_capacity,
    restore_destination, safe_path, verify,
)
from etf_research.policy_events import instant
from etf_research.publication import create, lock, read, sha
from pack_observation_evidence import export, ledger_archive_files, put, restore_ledger, verify as verify_pack
from run_observation_export import PUBLISHED, chain


def require_separate_volume(target, sources):
    for source in sources:
        source, destination = mirror_destination(source, target)
        if source.stat().st_dev == existing_directory(destination).stat().st_dev:
            raise ValueError('Independent recovery requires a different filesystem from the live sources')


def copy_pack(source, target):
    manifest = source/'manifest.json'
    for name, digest in read(manifest).items():
        put(safe_path(source,name), safe_path(target,name), digest)
    put(manifest, target/'manifest.json', sha(manifest))


def export_completion(unit, environ):
    invocation = environ.get('MONITOR_INVOCATION_ID', '')
    if (environ.get('MONITOR_UNIT') != unit or environ.get('MONITOR_SERVICE_RESULT') != 'success'
            or environ.get('MONITOR_EXIT_CODE') != 'exited' or environ.get('MONITOR_EXIT_STATUS') != '0'
            or not re.fullmatch('[a-f0-9]{32}', invocation)):
        raise ValueError('Backup requires a successful systemd export invocation')
    return dict(unit=unit, invocationId=invocation)


def copy_exports(seed, seed_hash, spool, staging, trigger):
    with lock(spool/'export.lock'):
        source = chain(seed, seed_hash, spool, full=True)
        linked = None
        if trigger is not None:
            latest = source['latest']
            if latest is None or latest['trigger']['invocationId'] != trigger['invocationId']:
                raise ValueError('The successful export invocation did not seal the current batch')
            linked = dict(trigger, batchId=latest['batchId'])
        copy_pack(seed, staging/'seed')
        for batch in sorted((spool/'batches').glob('*')):
            target = staging/'exports/batches'/batch.name
            copy_pack(batch/'pack', target/'pack')
            for name in ('started.json','receipt.json'):
                put(batch/name, target/name, sha(batch/name))
            registered = spool/PUBLISHED/(batch.name+'.json')
            if registered.is_file():
                put(registered, staging/'exports'/PUBLISHED/registered.name, sha(registered))
        copied = chain(staging/'seed', seed_hash, staging/'exports', full=True)
        keys = ('batchCount','registeredBatchCount','through','manifestSha256')
        if any(copied[key] != source[key] for key in keys):
            raise ValueError('Recovery copy differs from the verified night export chain')
        return {key:copied[key] for key in keys}, linked


def verify_night_receipts(live_pack, seed, spool):
    """Require the restored ledger to include each previously sealed night receipt."""
    live = {row['receipt']: row for row in read(live_pack/'index.json')['receipts']}
    seen = set()
    label_count = 0
    batches = sorted((spool/'batches').glob('*/pack'))
    for pack in (seed, *batches):
        for row in read(pack/'index.json')['receipts']:
            name = row['receipt']
            if name in seen:
                raise ValueError('Night export receipt repeated across batches: '+name)
            if name not in live:
                raise ValueError('Night export receipt missing from the live pack: '+name)
            if live[name] != row:
                raise ValueError('Night export receipt differs from the live pack: '+name)
            seen.add(name)
            label_count += row['kind'] == 'labels'
    return dict(nightReceipts=len(seen), liveOnlyReceipts=len(live)-len(seen),
                nightLabelReceipts=label_count)


def backup(project, archive, spool, seed, seed_hash, target, observed, *, trigger=None):
    if observed.tzinfo is None or observed > datetime.now(timezone.utc):
        raise ValueError('Backup cutoff requires a current or past explicit time')
    require_separate_volume(target, (project,archive,spool,seed))
    target = target.resolve()
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix='.etf-independent-stage-', dir=target.parent) as temporary:
        stage = Path(temporary)
        exports, linked = copy_exports(seed, seed_hash, spool, stage, trigger)
        if instant(exports['through']) > observed:
            raise ValueError('The copied export chain extends past the backup cutoff')
        current = export(project, archive, stage/'live-pack', observed)
        coverage = verify_night_receipts(stage/'live-pack', stage/'seed', stage/'exports')
        receipt = dict(schemaVersion=1, cutoff=observed.isoformat(), seedManifestSha256=seed_hash,
                       livePackManifestSha256=sha(stage/'live-pack/manifest.json'), livePack=current,
                       nightExports=exports, nightReceiptCoverage=coverage)
        if linked is not None:
            receipt['exportTrigger'] = linked
        create(stage/'recovery.json',receipt)
        files = sorted(path.relative_to(stage).as_posix() for path in stage.rglob('*') if path.is_file())
        archived = capture(stage, target, files, compress_manifest=True)
    verified = verify(target, archived['snapshot'])
    if set(verified['files']) != set(files):
        raise ValueError('Recovery manifest inventory changed')
    return dict(archived, **receipt)


def recovery_preflight(store, snapshot, destination):
    """Count the sealed tree and expanded ledger before creating either."""
    destination = restore_destination(store,destination)
    sealed = verify(store,snapshot)['files']

    def read_member(name):
        return read(object_path(store,sealed[name]['sha256']))

    index = read_member('live-pack/index.json')
    mapped = ledger_archive_files(index,lambda identity: read_member(f'live-pack/archive/snapshots/{identity}.json'))
    ledger = {}
    for name,digest in mapped.items():
        entry = sealed[f'live-pack/archive/objects/{digest[:2]}/{digest}']
        if entry['sha256'] != digest:
            raise ValueError('Ledger object differs from the archived pack')
        ledger[name] = entry
    prefix = 'live-pack/receipts/'
    for name,entry in sealed.items():
        if name.startswith(prefix) and ledger.setdefault(name.removeprefix(prefix),entry) != entry:
            raise ValueError('Restored ledger receipt would conflict with an archive file')
    if any(name=='ledger' or name.startswith('ledger/') for name in sealed):
        raise ValueError('Independent backup already contains a restored ledger')
    files = {name:entry['bytes'] for name,entry in sealed.items()}
    files.update({f'ledger/{name}':entry['bytes'] for name,entry in ledger.items()})
    capacity = restore_capacity(destination,files)
    block = capacity['block_bytes']
    estimated_total = None
    if block is not None:
        directories = capacity['required_inodes']-len(files)
        estimated_total = capacity['estimated_file_bytes']+directories*block
        capacity['fits_reported_bytes'] = estimated_total<=capacity['available_bytes']
    return dict(snapshot=snapshot,snapshotFiles=len(sealed),ledgerFiles=len(ledger),
                ledgerLogicalBytes=sum(entry['bytes'] for entry in ledger.values()),
                estimated_bytes_with_directory_blocks=estimated_total,
                **capacity,writes_performed=0,activates_services=False)


def recover(store, snapshot, destination):
    plan = recovery_preflight(store,snapshot,destination)
    if not plan['fits_reported_bytes']:
        raise ValueError('Insufficient free space for backup and ledger restore')
    if plan['fits_reported_inodes'] is False:
        raise ValueError('Insufficient free inodes for backup and ledger restore')
    restore(store, snapshot, destination)
    summary = read(destination/'recovery.json')
    pack = destination/'live-pack'
    checked = verify_pack(pack)
    if (summary['schemaVersion'] != 1 or sha(pack/'manifest.json') != summary['livePackManifestSha256']
            or checked != summary['livePack'] or instant(checked['asOf']) != instant(summary['cutoff'])):
        raise ValueError('Restored live package differs from the backup receipt')
    exports = chain(destination/'seed', summary['seedManifestSha256'], destination/'exports', full=True)
    if any(exports[key] != value for key,value in summary['nightExports'].items()):
        raise ValueError('Restored night exports differ from the backup receipt')
    trigger = summary.get('exportTrigger')
    if trigger is not None and (exports['latest'] is None or exports['latest']['batchId'] != trigger['batchId']
                               or exports['latest']['trigger']['invocationId'] != trigger['invocationId']):
        raise ValueError('Restored export invocation differs from the backup receipt')
    coverage = verify_night_receipts(pack, destination/'seed', destination/'exports')
    if summary.get('nightReceiptCoverage', coverage) != coverage:
        raise ValueError('Restored night receipt coverage differs from the backup receipt')
    restored = restore_ledger(pack, destination/'ledger')
    result = dict(snapshot=snapshot, cutoff=summary['cutoff'], nightExports=summary['nightExports'],
                  nightReceiptCoverage=coverage, restored=restored)
    if trigger is not None:
        result['exportTrigger'] = trigger
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action',required=True)
    writer = commands.add_parser('backup',help='Save verified live evidence and the immutable export chain')
    for flag in ('root','archive','spool','seed','store'):
        writer.add_argument('--'+flag, required=True, type=Path)
    writer.add_argument('--seed-manifest-sha256', required=True)
    writer.add_argument('--as-of', type=instant)
    writer.add_argument('--after-export-unit', help='Require this successful systemd exporter and its exact batch')
    for action,help_text in (
        ('restore','Recover the live ledger and original sealed exports'),
        ('restore-preflight','Verify the backup and measure space for the restored ledger and exports'),
    ):
        reader = commands.add_parser(action,help=help_text)
        reader.add_argument('--store',required=True,type=Path)
        reader.add_argument('--snapshot',required=True)
        reader.add_argument('--destination',required=True,type=Path)
    args = parser.parse_args()
    try:
        if args.action == 'backup':
            trigger = export_completion(args.after_export_unit, os.environ) if args.after_export_unit else None
            result = backup(args.root,args.archive,args.spool,args.seed,args.seed_manifest_sha256,args.store,
                            args.as_of or datetime.now(timezone.utc), trigger=trigger)
        else:
            query = recovery_preflight if args.action=='restore-preflight' else recover
            result = query(args.store,args.snapshot,args.destination)
    except (OSError,ValueError,TypeError,KeyError) as error:
        parser.exit(2,str(error)+'\n')
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))


if __name__ == '__main__':
    main()
