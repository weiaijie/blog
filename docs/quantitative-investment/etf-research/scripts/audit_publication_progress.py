"""Compare an Ubuntu publication inventory with the fetched GitHub branch."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from etf_research.publication import read
from etf_research.policy_events import instant
from observation_public_readback import (
    CATALOG, COMMIT, PREFIX, fetch_public_tip, git_blob_hashes, proof_path, require_public_ancestor,
)


ROOT = Path(__file__).resolve().parents[1]


def classify(files, hashes, receipt, local, *, catalog_pending=False):
    missing = [name for name in files if hashes[name] is None]
    conflicts = [name for name,digest in files.items() if hashes[name] not in (None,digest)]
    proof = hashes.get(receipt)
    if proof and local and proof != local:
        conflicts.append(receipt)
    if conflicts:
        state = 'evidence_conflict'
    elif missing or catalog_pending:
        state = 'awaiting_publication'
    elif not proof:
        state = 'receipt_not_published' if local else 'awaiting_readback'
    elif not local:
        state = 'remote_receipt_not_installed'
    else:
        state = 'verified'
    return dict(status=state, sourceFileCount=len(files), missingFiles=sorted(missing),
                conflictingFiles=sorted(conflicts), receipt=receipt, localReceiptSha256=local,
                remoteReceiptSha256=proof)


def expected_batch(batch):
    receipt = batch['receipt']
    return dict(batchId=batch['batchId'], pack=batch['pack'], receipt=receipt,
                receiptSha256=batch['files'][receipt])


def independent_catalog(project, commit, catalog_hash, seed, batches):
    expected = [expected_batch(batch) for batch in batches]
    if catalog_hash is None:
        return dict(status='catalog_not_published', publishedBatchCount=0,
                    pendingBatchIds=[row['batchId'] for row in expected])
    raw = subprocess.check_output(['git','cat-file','blob',f'{commit}:{PREFIX}{CATALOG}'],cwd=project)
    try:
        catalog = json.loads(raw)
        rows, head = catalog['batches'], catalog['head']
        if not isinstance(rows,list):
            raise ValueError('Batch list is invalid')
        remote_seed, version = catalog['seed'], catalog['schemaVersion']
    except (KeyError,TypeError,ValueError):
        return dict(status='catalog_conflict', publishedBatchCount=None)
    expected_seed = {key:seed[key] for key in ('pack','manifestSha256')}
    if (sha256(raw).hexdigest()!=catalog_hash or version!=1
            or remote_seed!=expected_seed or rows[:len(expected)]!=expected[:len(rows)]):
        return dict(status='catalog_conflict', publishedBatchCount=len(rows))
    if len(rows)>len(expected):
        return dict(status='host_inventory_behind', publishedBatchCount=len(rows))
    expected_head = (dict(batchId=batches[len(rows)-1]['batchId'],manifestSha256=batches[len(rows)-1]['manifestSha256'])
                     if rows else dict(batchId=None,manifestSha256=seed['manifestSha256']))
    if head!=expected_head:
        return dict(status='catalog_conflict', publishedBatchCount=len(rows))
    return dict(status='prefix_verified', publishedBatchCount=len(rows),
                pendingBatchIds=[row['batchId'] for row in expected[len(rows):]])


def audit_commit(project, captured, commit):
    if captured['schemaVersion'] != 1:
        raise ValueError('Unknown Ubuntu publication inventory version')
    seed, batches, local = (captured[name] for name in ('seed','batches','localReceipts'))
    independent = dict(seed['files'])
    for batch in batches:
        independent.update(batch['files'])
    accounts = captured['accounts']
    paths = set(independent) | {CATALOG}
    for account in accounts:
        paths.update(account['files'])
        paths.add(account['receipt'])
    hashes = git_blob_hashes(project,commit,sorted(paths))
    catalog_hash = hashes[CATALOG]
    catalog = independent_catalog(project,commit,catalog_hash,seed,batches)
    if catalog['status'] in ('prefix_verified','catalog_not_published'):
        receipt = proof_path(catalog_hash) if catalog_hash is not None else None
        if receipt is not None:
            hashes.update(git_blob_hashes(project,commit,[receipt]))
        outcome = classify(independent,hashes,receipt,local.get(receipt),
                           catalog_pending=catalog_hash is None or bool(catalog['pendingBatchIds']))
        catalog['status'] = outcome.pop('status')
        catalog.update(outcome)
    catalog.update(catalogSha256=catalog_hash, sealedBatchCount=len(batches))
    rows = []
    for account in accounts:
        name = account['receipt']
        row = classify(account['files'],hashes,name,local.get(name))
        rows.append(dict(row,operation=account['operation'],valuationThrough=account['valuationThrough'],
                         checkpointSha256=account['checkpointSha256']))
    return dict(commit=commit,observations=catalog, accounts=rows,
                accountStates=dict(sorted(Counter(row['status'] for row in rows).items())))


def audit(project, captured, remote, commits=()):
    tip = fetch_public_tip(project,remote)
    results = []
    for commit in commits or [tip]:
        if not COMMIT.fullmatch(commit):
            raise ValueError('Use a full GitHub commit SHA')
        require_public_ancestor(project,commit,tip)
        results.append(audit_commit(project,captured,commit))
    compared = datetime.now(timezone.utc)
    clock_order = ('inventory_clock_ahead' if instant(captured['observedAt'])>compared else 'not_inverted')
    return dict(schemaVersion=1,inventoryObservedAt=captured['observedAt'],
                branchTip=tip,comparedAt=compared.isoformat(),clockOrder=clock_order,results=results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory',required=True,type=Path,help='JSON captured on Ubuntu')
    parser.add_argument('--git-remote',default='origin')
    parser.add_argument('--commit',action='append',default=[],help='Compare a historical commit on the same branch')
    args = parser.parse_args()
    print(json.dumps(audit(ROOT,read(args.inventory),args.git_remote,args.commit),
                     ensure_ascii=False,indent=2,allow_nan=False))
