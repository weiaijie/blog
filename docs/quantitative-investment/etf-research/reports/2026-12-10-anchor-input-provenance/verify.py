"""Compare decision input provenance against the public raw-evidence audit."""

import argparse
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import urlopen

from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from observation_sample_ledger import ANCHOR_INPUTS, sample_ledger
from etf_research.policy_events import instant
from etf_research.publication import read


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
ENDPOINT = '/api/v1/research/observation/sample-ledger'
CHRONOLOGY = REPORT.parent/'2026-12-09-margin-input-chronology/verification.json'
ORIGINAL_INPUTS = REPORT.parent/'2026-12-09-original-cutoff-input-audit/verification.json'


def fetched(base, entry, clock, expected):
    path = ENDPOINT+'?'+urlencode(dict(day=entry, asOf=clock.isoformat()))
    with urlopen(base.rstrip('/')+path, timeout=45) as response:
        body = response.read()
        if response.status != 200 or json.loads(body) != expected:
            raise ValueError(f'Live Agent response differs from the evidence reconstruction: {entry}')
    return dict(target=path, sha256=sha256(body).hexdigest())


def compare_row(payload, original, clock):
    row, = payload['rows']
    sources = row['anchorInputSources']
    if (payload['status'] != 'verified' or row['anchorDay'] != original['anchorDay'] or
            row['inputClock']['evidenceCutoff'] != original['evidenceCutoff'] or set(sources) != set(ANCHOR_INPUTS)):
        raise ValueError(f'Incomplete reconstructed decision: {row["day"]}')
    for key, source in sources.items():
        cell = original['cells'][key]
        archive, = [ref['sha256'] for ref in cell['evidence'] if ref['root'] == 'archive']
        if (source['status'] != 'verified' or source['usedArchive']['archiveSha256'] != archive or
                source['receivedAt'] != cell['receivedAt'] or source['retryArchive'] is not None or
                instant(source['usedArchive']['archivedAt']) not in map(instant, cell['dependencyReadyAt']) or
                not instant(source['receivedAt']) <= instant(source['usedArchive']['archivedAt'])
                <= instant(original['evidenceCutoff']) <= clock):
            raise ValueError(f'The archived source differs from the original input for {key} on {row["day"]}')
    return row, sources


def verify(base=None):
    history, originals = map(read, (CHRONOLOGY, ORIGINAL_INPUTS))
    manifest = history['publishedManifestSha256']
    if manifest != originals['publishedManifestSha256']:
        raise ValueError('Expected the same evidence batch in the two independent audits')
    chronology = {row['entryDay']: row for row in history['days']}
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), manifest)
    checked, boundary = [], {}
    with TemporaryDirectory(prefix='etf-input-source-ledger-') as directory:
        destination = Path(directory)/'restored'
        chain = audit(PROJECT, catalog, destination=destination)
        root, store = destination/'ledger', destination/'pack/archive'
        cutoff = instant(chain['publishedThrough'])
        for original in originals['decisions']:
            entry = original['day']
            payload = sample_ledger(root, store, cutoff, selected_day=date.fromisoformat(entry))
            row, sources = compare_row(payload, original, cutoff)
            first = row['anchorQualification']['firstQualified']
            timing = chronology[entry]
            if (first['archiveSha256'] != timing['firstScheduledArchive']['archiveSha256'] or
                    sources['stockFinancingBuyShare']['usedArchive']['archiveSha256'] != timing['source']['archiveSha256']):
                raise ValueError(f'Original input clock audit differs for {entry}')
            proof = dict(entryDay=entry, anchorDay=row['anchorDay'], firstQualified={
                         key:first[key] for key in ('archivedAt', 'archiveSha256')}, sources=sources)
            if base:
                proof['liveResponse'] = fetched(base, entry, cutoff, payload)
            checked.append(proof)

        original = originals['decisions'][0]
        entry = original['day']
        sealed = instant(original['archivedAt'])
        for kind, clock in (('beforeSeal', sealed-timedelta(microseconds=1)), ('atSeal', sealed)):
            payload = sample_ledger(root, store, clock, selected_day=date.fromisoformat(entry))
            row, = payload['rows']
            if bool(row['anchorInputSources']) != (kind=='atSeal'):
                raise ValueError('The time boundary disclosed source provenance early or omitted it at sealing')
            if kind == 'atSeal':
                compare_row(payload, original, clock)
            boundary[kind] = dict(asOf=clock.isoformat(), status=row['decision']['status'],
                                  sourceCount=len(row['anchorInputSources']))
            if base:
                boundary[kind]['liveResponse'] = fetched(base, entry, clock, payload)
    return dict(schemaVersion=1, publishedThrough=chain['publishedThrough'], publishedManifestSha256=manifest,
                sourceCount=sum(len(item['sources']) for item in checked), days=checked, boundary=boundary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', help='Also compare the running shared Agent and workbench API')
    args = parser.parse_args()
    print(json.dumps(verify(args.base), ensure_ascii=False, indent=2, allow_nan=False))
