"""Append GitHub-verified observation batches to the Ubuntu workbench catalog."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import audit
from etf_research.evidence_archive import (
    PUBLIC_OBSERVATION_LOCK, public_catalog_extends, public_catalog_history, public_catalog_history_path, safe_path,
)
from etf_research.policy_events import instant
from etf_research.publication import lock, read, sha, sync_dir
from observation_public_readback import (
    CATALOG, checked_readback, proof_path, public_readback_selection, verify_readback_inventory,
)
from pack_observation_evidence import put
from run_observation_export import BATCH, verify_batch

ROOT = Path(__file__).resolve().parents[1]
PUBLICATION = Path(CATALOG).parent


def stage_batch(project, stage, row):
    batch = row['batchId']
    relative = (PUBLICATION/'batches'/batch).as_posix()
    if not BATCH.fullmatch(batch) or row['pack'] != relative+'/pack' or row['receipt'] != relative+'/receipt.json':
        raise ValueError('Unexpected paths for added batch: '+batch)
    source = safe_path(project, row['pack'])
    manifest = safe_path(source, 'manifest.json')
    target = safe_path(stage, row['pack'])
    for name, digest in read(manifest).items():
        put(safe_path(source, name), safe_path(target, name), digest)
    put(manifest, target/'manifest.json', sha(manifest))
    receipt = safe_path(stage, row['receipt'])
    put(safe_path(project, row['receipt']), receipt, row['receiptSha256'])
    verify_batch(target, read(receipt))
    for folder, _, names in os.walk(receipt.parent, topdown=False):
        for name in names:
            with (Path(folder)/name).open('rb') as file:
                os.fsync(file.fileno())
        sync_dir(folder)
    return relative


def stage_pointer(stage, name, body):
    path = stage/name
    with path.open('xb') as file:
        file.write(body)
        file.flush()
        os.fsync(file.fileno())
    return path


def sync(project, runtime, *, spool=None):
    project, runtime = project.resolve(), runtime.resolve()
    if runtime.is_relative_to(project) or project.is_relative_to(runtime):
        raise ValueError('Use separate verified source and workbench project trees')
    now = datetime.now(timezone.utc)
    source_catalog = safe_path(project, CATALOG)
    body = source_catalog.read_bytes()
    digest = sha256(body).hexdigest()
    proof, new = public_readback_selection(project, now)
    if proof['status'] != 'verified' or proof['catalogSha256'] != digest:
        raise ValueError('The source catalog has no matching GitHub read-back proof')
    proof_name = proof_path(digest)
    proof_bytes = safe_path(project, proof_name).read_bytes()
    destination = safe_path(runtime, CATALOG)

    installed_history = []
    with lock(safe_path(runtime, PUBLIC_OBSERVATION_LOCK)):
        old_body = destination.read_bytes()
        old = json.loads(old_body)
        count = len(old['batches'])
        if not public_catalog_extends(old, new):
            raise ValueError('The source catalog does not extend the workbench catalog')

        proof_destination = safe_path(runtime, proof_name)
        if proof_destination.exists() and proof_destination.read_bytes() != proof_bytes:
            raise ValueError('The existing read-back proof differs from this copy')

        history = {}
        for key, raw, past in public_catalog_history(project, new):
            history[public_catalog_history_path(key)] = raw
            name = proof_path(key)
            prior_proof = safe_path(project, name)
            if not prior_proof.exists():
                continue
            historical = checked_readback(project, past, key, now)
            if historical['status'] != 'verified':
                raise ValueError('Unverified historical read-back: ' + key)
            prior_bytes = prior_proof.read_bytes()
            existing = safe_path(runtime, name)
            if existing.exists():
                if existing.read_bytes() != prior_bytes:
                    raise ValueError('Public read-back history differs: ' + name)
            else:
                verify_readback_inventory(project,past,historical)
            history[name] = prior_bytes

        installed, adopted = [], []
        with TemporaryDirectory(prefix='.workbench-publication-', dir=destination.parent) as directory:
            stage = Path(directory)
            staged = [(row, stage_batch(project, stage, row)) for row in new['batches'][count:]]
            for row, relative in staged:
                target = safe_path(runtime, relative)
                if target.exists():
                    # The final audit revalidates its manifest, objects and receipt.
                    adopted.append(row['batchId'])
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    safe_path(stage, relative).rename(target)
                    sync_dir(target.parent)
                    installed.append(row['batchId'])

            verified = audit(runtime, new, live_spool=spool)
            if (instant(verified['publishedThrough']) != instant(proof['through'])
                    or verified['publishedManifestSha256'] != proof['manifestSha256']
                    or source_catalog.read_bytes() != body
                    or safe_path(project, proof_name).read_bytes() != proof_bytes
                    or destination.read_bytes() != old_body):
                raise ValueError('Evidence changed during workbench synchronization')

            old_hash = sha256(old_body).hexdigest()
            if old_body != body and safe_path(runtime, proof_path(old_hash)).is_file():
                history[public_catalog_history_path(old_hash)] = old_body
            for name, raw in history.items():
                target = safe_path(runtime, name)
                if target.exists():
                    if target.read_bytes() != raw:
                        raise ValueError('Public read-back history differs: ' + name)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    stage_pointer(stage, 'history.json', raw).replace(target)
                    sync_dir(target.parent)
                    installed_history.append(name)

            had_proof = proof_destination.exists()
            if not had_proof:
                proof_destination.parent.mkdir(parents=True, exist_ok=True)
                stage_pointer(stage, 'proof.json', proof_bytes).replace(proof_destination)
                sync_dir(proof_destination.parent)
            if old_body != body:
                stage_pointer(stage, 'catalog.json', body).replace(destination)
                sync_dir(destination.parent)

    details = {key:proof[key] for key in ('readbackScope','filesReadBack','inventorySha256') if key in proof}
    return dict(schemaVersion=1, status='up_to_date' if old_body == body and had_proof and not installed_history else 'synchronized',
                previousCatalogSha256=sha256(old_body).hexdigest(), catalogSha256=digest,
                installedBatchIds=installed, verifiedExistingBatchIds=adopted, installedHistoryFiles=installed_history,
                publishedThrough=verified['publishedThrough'], commit=proof['commit'],
                verifiedAt=proof['verifiedAt'], batchCount=verified['publishedBatchCount'], **details)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=ROOT, help='Source project with matching GitHub read-back proof')
    parser.add_argument('--runtime', type=Path, required=True, help='Ubuntu workbench project directory')
    parser.add_argument('--spool', type=Path, help='Also verify the exact prefix of the live sealed export spool')
    args = parser.parse_args()
    print(json.dumps(sync(args.project, args.runtime, spool=args.spool), ensure_ascii=False))
