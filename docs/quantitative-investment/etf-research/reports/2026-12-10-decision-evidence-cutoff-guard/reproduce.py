"""Recheck real published decision clocks with the shared strict receipt reader."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from seal_observation_decision import reproduce_decision
from etf_research.evidence_archive import safe_path
from etf_research.observation_decision_receipt import DECISIONS, PROBES, check_input_times, verify_decision
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle


PROJECT = Path(__file__).resolve().parents[2]
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'
COMPARISON = PROJECT/'reports/2026-12-09-original-cutoff-input-audit/verification.json'


def case(record, inputs, receipt):
    return dict(day=record['entryDay'], status=receipt['status'], archiveSha256=receipt['archiveSha256'],
                actualStartedAt=record['startedAt'], evidenceCutoff=inputs['evidenceCutoff'],
                deadline=inputs['deadline'], computedAt=inputs['computedAt'],
                nonempty=sum(cell is not None for cell in inputs['cells'].values()),
                missing=sum(cell is None for cell in inputs['cells'].values()))


def reproduce():
    catalog = publication_catalog_at(PROJECT,read(PROJECT/CATALOG),MANIFEST)
    expected = {row['day']:row for row in read(COMPARISON)['decisions']}
    formal = []
    with TemporaryDirectory(prefix='etf-receipt-cutoffs-') as directory:
        restored = Path(directory)/'verified'
        chain = audit(PROJECT,catalog,destination=restored)
        observed = instant(chain['publishedThrough'])
        root, store = restored/'ledger', restored/'pack/archive'
        for path in sorted((root/DECISIONS).glob('*/*/receipt.json')):
            folder = path.parent
            received = verify_decision(root,store,folder,observed=observed)
            replay = reproduce_decision(root,PROJECT,store,folder)
            record,inputs = (read(folder/'records'/name) for name in ('decision.json','inputs.json'))
            original = expected[record['entryDay']]
            row = case(record,inputs,received)
            if (received['status']!='eligible_inputs' or row['archiveSha256']!=original['decisionArchive']
                    or row['evidenceCutoff']!=original['evidenceCutoff']
                    or replay['reproducedFeatures']!=row['nonempty']
                    or replay['reproducedAtCutoff']!=row['evidenceCutoff']):
                raise ValueError('Real archived inputs differ from the previous source audit')
            formal.append(row)
    if [row['day'] for row in formal] != sorted(expected):
        raise ValueError('Decision inventory differs from the public cutoff audit')

    probes = []
    for path in sorted((PROJECT/PROBES).glob('*/*/receipt.json')):
        folder = safe_path(PROJECT,path.parent.relative_to(PROJECT).as_posix())
        records = folder/'records'
        verify_bundle(records)
        receipt, record, inputs = read(path), read(records/'decision.json'), read(records/'inputs.json')
        if (receipt['status']!='validation_only' or record['mode']!='probe'
                or sha(records/'manifest.json')!=receipt['recordManifestSha256']
                or sha(records/'inputs.json')!=record['inputSha256']):
            raise ValueError('Standalone probe no longer matches its retained record manifest')
        check_input_times(inputs,record)
        probes.append(case(record,inputs,receipt))
    if len(probes)!=2:
        raise ValueError('Expected the original early and late standalone probes')
    return dict(schemaVersion=1, publishedThrough=chain['publishedThrough'], publishedManifestSha256=MANIFEST,
                formalNonemptyCells=sum(row['nonempty'] for row in formal),
                formalUnknownCells=sum(row['missing'] for row in formal),
                formal=formal, standaloneProbeManifests=probes)


if __name__=='__main__':
    print(json.dumps(reproduce(),ensure_ascii=False,indent=2,allow_nan=False))
