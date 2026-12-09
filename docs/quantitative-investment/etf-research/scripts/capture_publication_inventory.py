"""Inventory the Ubuntu publication evidence without modifying the live study."""
import sys

if __name__ == '__main__':
    sys.dont_write_bytecode = True

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from forward_public_readback import account_evidence, checked_receipt, receipt_path
from observation_public_readback import checked_readback
from run_observation_export import chain
from etf_research.evidence_archive import (
    PUBLIC_OBSERVATION_CATALOG, PUBLIC_OBSERVATION_DIR, PUBLIC_OBSERVATION_SEED,
    forward_readback_files, public_catalog_history, public_catalog_proof_path, safe_path,
)
from etf_research.policy_events import instant
from etf_research.publication import read, sha


SEED_MANIFEST = 'a9a3076a7140b7b67bd1d0bf0a22f654cd27924b13d557b7d716cfeb42beb22d'


def batch_folders(spool):
    directory = safe_path(spool,'batches')
    return sorted(directory.iterdir()) if directory.is_dir() else ()


def publication_boundary(root, spool):
    pointer = sha(safe_path(root,'config/active_run.json'))
    catalog = safe_path(root,PUBLIC_OBSERVATION_CATALOG)
    batches = tuple((folder.name,sha(safe_path(spool,f'batches/{folder.name}/receipt.json')),
                     sha(safe_path(spool,f'batches/{folder.name}/pack/manifest.json')))
                    for folder in batch_folders(spool))
    independent_proofs = safe_path(root,PUBLIC_OBSERVATION_DIR+'/readbacks')
    names = set(forward_readback_files(root))
    names.update(path.relative_to(root).as_posix() for path in independent_proofs.glob('*.json'))
    readbacks = tuple((name,sha(safe_path(root,name))) for name in sorted(names))
    return pointer, sha(catalog) if catalog.is_file() else None, batches, readbacks


def pack_files(folder, public_path, manifest_sha):
    raw = (folder/'manifest.json').read_bytes()
    if sha256(raw).hexdigest()!=manifest_sha:
        raise ValueError('Publication pack changed during inventory: '+public_path)
    files = {public_path+'/'+name:digest for name,digest in json.loads(raw).items()}
    files[public_path+'/manifest.json'] = manifest_sha
    return files


def batch_inventory(root, spool, verified):
    folders = batch_folders(spool)
    catalog_path = safe_path(root,PUBLIC_OBSERVATION_CATALOG)
    catalog = read(catalog_path)['batches'] if catalog_path.is_file() else ()
    if len(catalog)>len(folders):
        raise ValueError('Local publication catalog extends beyond the verified spool')
    batches = []
    previous = verified['seedManifestSha256']
    cutoff = instant(verified['seedAsOf'])
    for index,folder in enumerate(folders):
        name = folder.name
        receipt_path = folder/'receipt.json'
        raw = receipt_path.read_bytes()
        digest = sha256(raw).hexdigest()
        receipt = json.loads(raw)
        manifest = receipt['packManifestSha256']
        through = instant(receipt['asOf'])
        if (receipt['batchId']!=name or receipt['previousManifestSha256']!=previous
                or instant(receipt['after'])!=cutoff):
            raise ValueError('Publication chain changed during inventory')
        if index<len(catalog):
            published = catalog[index]
            if published['batchId']!=name or published['receiptSha256']!=digest:
                raise ValueError('Local publication catalog does not match the verified spool')
            pack_name, receipt_name = published['pack'], published['receipt']
            for path in (pack_name,receipt_name):
                if safe_path(root,path).relative_to(root).as_posix()!=path:
                    raise ValueError('Invalid path in the local publication catalog')
        else:
            public = f'{PUBLIC_OBSERVATION_DIR}/batches/{name}'
            pack_name, receipt_name = public+'/pack', public+'/receipt.json'
        files = pack_files(folder/'pack',pack_name,manifest)
        files[receipt_name] = digest
        batches.append(dict(batchId=name,through=through.isoformat(),manifestSha256=manifest,
                            pack=pack_name,receipt=receipt_name,files=files))
        previous, cutoff = manifest, through
    if (len(batches)!=verified['verifiedBatchCount'] or previous!=verified['manifestSha256']
            or cutoff!=instant(verified['through'])):
        raise ValueError('Recheck the publication spool after its current export finishes')
    return batches


def account_inventory(root, observed):
    accounts = []
    for path in sorted(safe_path(root,'reports/operations').glob('*/result.json')):
        record = read(path)
        if (record['phase']!='success' or record['exit_code']!=0 or record.get('account_changed') is not True
                or not record.get('account_before') or not record.get('account_after')
                or (record.get('result') or {}).get('status')!='published'
                or instant(record['finished_at_utc'])>observed):
            continue
        operation = path.parent.relative_to(root).as_posix()
        evidence = account_evidence(root,operation)
        if sha(safe_path(root,'PROTOCOL_V1.md'))!=evidence['files']['PROTOCOL_V1.md']:
            raise ValueError('Account archive points to different frozen protocol bytes')
        accounts.append(dict(operation=operation,valuationThrough=evidence['valuationThrough'],
                             checkpointSha256=evidence['checkpointSha256'],receipt=receipt_path(evidence),
                             files=evidence['files']))
    return sorted(accounts,key=lambda item:(item['valuationThrough'],item['operation']))


def local_receipts(root, observed):
    receipts = {}
    for name in forward_readback_files(root):
        path = safe_path(root,name)
        raw = path.read_bytes()
        proof = checked_receipt(root,name,json.loads(raw))
        if instant(proof['verifiedAt'])<=observed:
            receipts[name] = sha256(raw).hexdigest()

    catalog_path = safe_path(root,PUBLIC_OBSERVATION_CATALOG)
    if not catalog_path.is_file():
        return receipts
    raw = catalog_path.read_bytes()
    catalog = json.loads(raw)
    candidates = [(sha256(raw).hexdigest(),catalog)]
    candidates.extend((digest,version) for digest,_,version in public_catalog_history(root,catalog))
    for digest,version in candidates:
        name = public_catalog_proof_path(digest)
        path = safe_path(root,name)
        if not path.is_file():
            continue
        record = checked_readback(root,version,digest,observed)
        if record['status']=='unverified':
            raise ValueError('Invalid local public catalog receipt: '+name)
        if record['status']=='verified':
            receipts[name] = sha(path)
    return receipts


def capture_inventory(root, spool):
    if spool.is_symlink() or not spool.is_dir():
        raise ValueError('Expected an existing publication spool directory without a symlink')
    root, spool = root.resolve(), spool.resolve()
    if root.is_relative_to(spool) or spool.is_relative_to(root):
        raise ValueError('Publication spool must be separate from the production project')
    beginning = publication_boundary(root,spool)
    seed = safe_path(root,PUBLIC_OBSERVATION_SEED)
    verified = chain(seed,SEED_MANIFEST,spool,full=True)
    observed = datetime.now(timezone.utc)
    result = dict(schemaVersion=1,observedAt=observed.isoformat(),
                  seed=dict(pack=PUBLIC_OBSERVATION_SEED,manifestSha256=verified['seedManifestSha256'],
                            files=pack_files(seed,PUBLIC_OBSERVATION_SEED,verified['seedManifestSha256'])),
                  batches=batch_inventory(root,spool,verified),accounts=account_inventory(root,observed),
                  localReceipts=local_receipts(root,observed))
    if publication_boundary(root,spool)!=beginning:
        raise ValueError('Publication evidence changed during inventory. Retry after the current run finishes.')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True,help='Existing Ubuntu price and workbench project')
    parser.add_argument('--spool',type=Path,required=True,help='Existing Ubuntu observation export spool')
    args = parser.parse_args()
    print(json.dumps(capture_inventory(args.root,args.spool),ensure_ascii=False,allow_nan=False,sort_keys=True))


if __name__ == '__main__':
    main()
