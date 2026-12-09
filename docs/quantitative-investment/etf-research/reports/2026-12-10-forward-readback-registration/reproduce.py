"""Reproduce account read-back visibility and restore the new receipts off-host."""

from datetime import timedelta
import json
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory

from forward_public_readback import status
from etf_research.evidence_archive import capture, forward_readback_files, restore, safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import create, read, sha


PROJECT = Path(__file__).resolve().parents[2]
OPERATIONS = (
    'reports/operations/20261209T091000Z-80e3068f',
    'reports/operations/20261208T091000Z-da54dd0c',
    'reports/operations/20261127T063503Z-65cc26fb',
)
EPSILON = timedelta(microseconds=1)


def scopes(root, begin, late):
    rows = []
    for label, time in (('beforeFirst', begin-EPSILON), ('atFirst',begin),
                        ('afterFirst',begin+EPSILON), ('afterOlderReceipts',late+EPSILON)):
        found = status(root,time)
        expected = 'awaiting_readback' if label=='beforeFirst' else 'verified'
        if found['status'] != expected or found['invalidReceipts']:
            raise ValueError('Unexpected account receipt state at '+label)
        evidence = found.get('proof',{})
        if expected=='verified' and evidence['valuationThrough']!='2026-12-09':
            raise ValueError('Registering an older checkpoint moved the available account date back')
        rows.append(dict(boundary=label, observedAt=time.astimezone(TZ).isoformat(),status=found['status'],
                         accountDay=evidence.get('valuationThrough'), checkpointSha256=evidence.get('checkpointSha256'),
                         receipt=found.get('receipt')))
    return rows


def reproduce():
    selected = {}
    for name in forward_readback_files(PROJECT):
        proof = read(PROJECT/name)
        if proof['operation'] in OPERATIONS:
            selected[name] = proof
    if {row['operation'] for row in selected.values()} != set(OPERATIONS):
        raise ValueError('The three original registration receipts are required')
    latest, = [row for row in selected.values() if row['operation']==OPERATIONS[0]]
    begin = instant(latest['verifiedAt'])
    late = max(instant(row['verifiedAt']) for row in selected.values())
    if any(instant(row['verifiedAt'])<=begin for row in selected.values() if row!=latest):
        raise ValueError('Expected the two older account dates to have later read-backs')
    evidence_paths = set(selected)
    for receipt in selected.values():
        evidence_paths.update(receipt['files'])

    with TemporaryDirectory(prefix='etf-account-readback-restore-') as directory:
        workspace = Path(directory)
        scoped = workspace/'project'
        for name in sorted(evidence_paths):
            target = safe_path(scoped,name)
            target.parent.mkdir(parents=True,exist_ok=True)
            copy2(safe_path(PROJECT,name),target)
        create(scoped/'config/archive_inventory.json',dict(files=sorted(evidence_paths)))
        before = scopes(scoped,begin,late)
        snapshot = capture(scoped,workspace/'store')
        output = workspace/'restored'
        restored = restore(workspace/'store',snapshot['snapshot'],output)
        if scopes(output,begin,late) != before or any(sha(output/name)!=sha(scoped/name) for name in evidence_paths):
            raise ValueError('Restored receipt or bound evidence differs from its original')
    return dict(schemaVersion=1, caseCount=len(before), cases=before,
                checkedFiles=len(evidence_paths), restoredFiles=restored['verified_files'],
                receipts={name:{key:proof[key] for key in ('operation','verifiedAt','valuationThrough','commit')}
                          for name,proof in sorted(selected.items())})


if __name__ == '__main__':
    print(json.dumps(reproduce(),ensure_ascii=False,indent=2,allow_nan=False))
