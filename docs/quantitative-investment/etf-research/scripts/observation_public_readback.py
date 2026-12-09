"""GitHub read-back proof for the public independent observation catalog."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import quote
from urllib.request import urlopen

from etf_research.evidence_archive import (
    PUBLIC_OBSERVATION_CATALOG as CATALOG, public_catalog_history, public_catalog_history_path,
    public_catalog_proof_path as proof_path, safe_path,
)
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha

PREFIX = 'docs/quantitative-investment/etf-research/'
GITHUB = 'weiaijie/blog'
COMMIT = re.compile(r'[0-9a-f]{40}')
BRANCH_REF = 'refs/heads/redesign-pc'



def checked_readback(root, catalog, catalog_hash, observed):
    try:
        proof = read(safe_path(root, proof_path(catalog_hash)))
    except FileNotFoundError:
        return dict(status='awaiting_readback')
    except (OSError, ValueError):
        return dict(status='unverified')
    try:
        head = catalog['batches'][-1]
        receipt_path = safe_path(root, head['receipt'])
        receipt_bytes = receipt_path.read_bytes()
        receipt = json.loads(receipt_bytes)
        pack_manifest = safe_path(root, head['pack']+'/manifest.json')
        if (catalog['schemaVersion'] != 1 or proof['schemaVersion'] != 1
                or not COMMIT.fullmatch(proof['commit']) or proof['catalogSha256'] != catalog_hash
                or proof['batchCount'] != len(catalog['batches'])
                or proof['batchId'] != head['batchId'] or proof['batchId'] != receipt['batchId']
                or proof['batchId'] != catalog['head']['batchId']
                or head['receiptSha256'] != sha256(receipt_bytes).hexdigest()
                or proof['manifestSha256'] != catalog['head']['manifestSha256']
                or proof['manifestSha256'] != receipt['packManifestSha256']
                or proof['manifestSha256'] != sha(pack_manifest)
                or instant(proof['through']) != instant(receipt['asOf'])
                or not instant(proof['through']) <= instant(receipt['sealedAt']) <= instant(proof['verifiedAt'])):
            return dict(status='unverified')
        if instant(proof['verifiedAt']) > observed:
            return dict(status='awaiting_readback')
        result = {key: proof[key] for key in ('through', 'verifiedAt', 'batchCount', 'batchId',
                                             'commit', 'catalogSha256', 'manifestSha256')}
        return dict(status='verified', **result,
                    catalogUrl=f"https://github.com/{GITHUB}/blob/{proof['commit']}/{PREFIX}{CATALOG}")
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return dict(status='unverified')



def public_evidence(root, observed):
    if root is None:
        return dict(status='unavailable')
    try:
        raw = safe_path(root, CATALOG).read_bytes()
        digest = sha256(raw).hexdigest()
        current = json.loads(raw)
        result = checked_readback(root, current, digest, observed)
        if result['status'] == 'verified':
            return result
        verified = []
        for key, _, previous in public_catalog_history(root, current):
            if key == digest:
                continue
            past = checked_readback(root, previous, key, observed)
            if past['status'] == 'verified':
                verified.append(past)
        return max(verified, key=lambda item: (item['batchCount'], instant(item['verifiedAt'])), default=result)
    except FileNotFoundError:
        return dict(status='awaiting_readback')
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return dict(status='unverified')


def public_readback_selection(project, observed):
    """Load the exact catalog already verified from GitHub at the requested time."""
    proof = public_evidence(project, observed)
    if proof['status'] != 'verified':
        return proof, None
    expected = proof['catalogSha256']
    raw = safe_path(project,CATALOG).read_bytes()
    if sha256(raw).hexdigest() != expected:
        raw = safe_path(project,public_catalog_history_path(expected)).read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError('Selected public read-back catalog bytes differ')
    catalog = json.loads(raw)
    if (catalog['head']['manifestSha256'] != proof['manifestSha256'] or
            len(catalog['batches']) != proof['batchCount']):
        raise ValueError('Selected public catalog differs from its read-back proof')
    return proof, catalog


def verify_fetched_objects(root, commit, paths, remote, *, expected_hashes=None):
    """Read exact blobs from a commit reached through the public GitHub branch."""
    def git(*arguments):
        return subprocess.check_output(['git', *arguments],cwd=root)

    url = git('remote','get-url','--',remote).decode('utf-8').strip()
    if url not in (f'https://github.com/{GITHUB}.git',f'https://github.com/{GITHUB}',
                   f'git@github.com:{GITHUB}.git',f'ssh://git@github.com/{GITHUB}.git'):
        raise ValueError('Read-back remote must resolve to the configured public GitHub repository')
    git('fetch','--no-tags','--no-recurse-submodules','--',remote,BRANCH_REF)
    branch_tip = git('rev-parse','--verify','FETCH_HEAD').decode('ascii').strip()
    contains = subprocess.run(['git','merge-base','--is-ancestor',commit,branch_tip],cwd=root,check=False)
    if contains.returncode:
        raise ValueError('Requested commit is not in the fetched GitHub publication branch')
    for name in paths:
        blob = git('cat-file','blob',f'{commit}:{PREFIX}{name}')
        matches = (blob == safe_path(root,name).read_bytes() if expected_hashes is None
                   else sha256(blob).hexdigest() == expected_hashes[name])
        if not matches:
            raise ValueError('GitHub read-back differs: '+name)
    return dict(readbackTransport='git',readbackBranchTip=branch_tip)


def verify_public_readback(root, commit, live_spool, *, git_remote=None):
    if not COMMIT.fullmatch(commit):
        raise ValueError('A full GitHub commit SHA is required')
    catalog_bytes = (root/CATALOG).read_bytes()
    catalog = json.loads(catalog_bytes)
    if live_spool is not None:
        from audit_observation_repository import audit
        audit(root, catalog, live_spool=live_spool)
    head = catalog['batches'][-1]
    receipt = read(safe_path(root, head['receipt']))
    paths = [CATALOG]
    for pack in [catalog['seed']['pack'], *(batch['pack'] for batch in catalog['batches'])]:
        paths.extend((pack+'/manifest.json', pack+'/index.json'))
    paths.extend(batch['receipt'] for batch in catalog['batches'])
    base = f'https://raw.githubusercontent.com/{GITHUB}/{commit}/{PREFIX}'

    def compare(name):
        with urlopen(base+quote(name), timeout=20) as response:
            value = response.read()
        expected = catalog_bytes if name == CATALOG else safe_path(root, name).read_bytes()
        if value != expected:
            raise ValueError('GitHub read-back differs: '+name)

    if git_remote is None:
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(compare, paths))
        transport = {}
    else:
        transport = verify_fetched_objects(root,commit,paths,git_remote)
    catalog_hash = sha256(catalog_bytes).hexdigest()
    if sha(root/CATALOG) != catalog_hash:
        raise ValueError('Local catalog advanced during read-back')
    return dict(schemaVersion=1, commit=commit, verifiedAt=datetime.now(timezone.utc).isoformat(),
                through=receipt['asOf'], catalogSha256=catalog_hash,
                manifestSha256=catalog['head']['manifestSha256'], batchCount=len(catalog['batches']),
                batchId=catalog['head']['batchId'], filesReadBack=len(paths), **transport)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--live-spool', type=Path, help='Also compare the Ubuntu export spool')
    parser.add_argument('--git-remote', help='Fetch the verified GitHub branch and compare its Git blobs')
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    proof = verify_public_readback(project, args.commit, args.live_spool, git_remote=args.git_remote)
    create(project/proof_path(proof['catalogSha256']), proof)
    print(json.dumps(proof))
