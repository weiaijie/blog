"""Exercise release verification against changes made only to an isolated copy."""

from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
from shutil import copy2, copytree
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from etf_research.evidence_archive import object_path
from etf_research.policy_events import instant
from etf_research.publication import inside, read, sha


PROJECT = Path(__file__).resolve().parents[2]
BATCH = '97eb644e8ce2c6b6d6e847f3fbb5505b718d72e8a2d2192d6e4f1de2705055b6'
OPEN_ARCHIVE = '92b48935137b11ecf29fb54a93a6dd5d8de5b42c3266c7bbde96b734a5b9ca41'


def copy_evidence(destination, catalog):
    seed = catalog['seed']['pack']
    copytree(inside(PROJECT,seed),inside(destination,seed))
    for row in catalog['batches']:
        pack, receipt = (inside(destination,row[key]) for key in ('pack','receipt'))
        copytree(inside(PROJECT,row['pack']),pack)
        receipt.parent.mkdir(parents=True,exist_ok=True)
        copy2(inside(PROJECT,row['receipt']),receipt)


def rejection(root, catalog, output, error_type, marker, **options):
    try:
        audit(root,catalog,destination=output,**options)
    except error_type as error:
        if marker not in str(error) or output.exists():
            raise ValueError('Evidence refusal did not match the expected stage') from error
        return dict(error=type(error).__name__, evidence=str(error).replace(str(root),'[isolated copy]'),
                    destinationCreated=False)
    raise ValueError('Invalid evidence unexpectedly passed release verification')


def reproduce():
    catalog = publication_catalog_at(PROJECT,read(PROJECT/CATALOG),BATCH)
    head = catalog['batches'][-1]
    archive = inside(PROJECT,head['pack'])/'archive'
    raw_manifest = read(archive/'snapshots'/f'{OPEN_ARCHIVE}.json')
    name, = [key for key in raw_manifest['files'] if key.endswith('/510300.body')]
    digest = raw_manifest['files'][name]['sha256']
    object_in_repo = object_path(archive,digest)
    receipt_in_repo = inside(PROJECT,head['receipt'])
    with TemporaryDirectory(prefix='etf-fail-closed-') as folder:
        root = Path(folder)/'copied'
        copy_evidence(root,catalog)
        original = audit(root,catalog,destination=Path(folder)/'intact')
        probes = {}
        copied = object_path(inside(root,head['pack'])/'archive',digest)
        body = copied.read_bytes()
        copied.write_bytes(bytes([body[0] ^ 1]) + body[1:])
        probes['changedOpeningResponse'] = rejection(
            root,catalog,Path(folder)/'rejected-body',ValueError,'failed verification',
        )
        copied.write_bytes(body)

        copied_receipt = inside(root,head['receipt'])
        parked = copied_receipt.with_suffix('.held')
        copied_receipt.rename(parked)
        probes['missingLastBatchReceipt'] = rejection(
            root,catalog,Path(folder)/'rejected-receipt',FileNotFoundError,'receipt.json',
        )
        parked.rename(copied_receipt)

        gapped = deepcopy(catalog)
        gapped['batches'].pop(-2)
        probes['omittedIntermediateBatch'] = rejection(
            root,gapped,Path(folder)/'rejected-chain',ValueError,'Broken export chain',
        )
        probes['laterThanVerifiedCutoff'] = rejection(
            root,catalog,Path(folder)/'rejected-future',ValueError,'later than verified public evidence',
            audit_as_of=instant(original['publishedThrough'])+timedelta(microseconds=1),
        )
        if audit(root,catalog)['publishedManifestSha256'] != BATCH:
            raise ValueError('Refilled copy did not reproduce the original public release')
    if sha(object_in_repo) != digest or sha(receipt_in_repo) != head['receiptSha256']:
        raise ValueError('Published source was unexpectedly changed')
    return dict(schemaVersion=1, publicManifestSha256=BATCH, intact=original, probes=probes,
                preservedSource=dict(openingPath=name, openingSha256=digest, receiptSha256=head['receiptSha256']))


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
