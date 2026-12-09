"""GitHub read-back proof for the public independent observation catalog."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import quote
from urllib.request import urlopen

from etf_research.evidence_archive import (
    PUBLIC_OBSERVATION_CATALOG as CATALOG, public_catalog_history, public_catalog_proof_path as proof_path, safe_path,
)
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha

PREFIX = 'docs/quantitative-investment/etf-research/'
GITHUB = 'weiaijie/blog'
COMMIT = re.compile(r'[0-9a-f]{40}')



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


def verify_public_readback(root, commit, live_spool):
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

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(compare, paths))
    catalog_hash = sha256(catalog_bytes).hexdigest()
    if sha(root/CATALOG) != catalog_hash:
        raise ValueError('Local catalog advanced during read-back')
    return dict(schemaVersion=1, commit=commit, verifiedAt=datetime.now(timezone.utc).isoformat(),
                through=receipt['asOf'], catalogSha256=catalog_hash,
                manifestSha256=catalog['head']['manifestSha256'], batchCount=len(catalog['batches']),
                batchId=catalog['head']['batchId'], filesReadBack=len(paths))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--live-spool', type=Path, help='Also compare the Ubuntu export spool')
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    proof = verify_public_readback(project, args.commit, args.live_spool)
    create(project/proof_path(proof['catalogSha256']), proof)
    print(json.dumps(proof))
