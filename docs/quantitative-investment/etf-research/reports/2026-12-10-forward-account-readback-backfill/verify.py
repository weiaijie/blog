"""Recover the 23 account registrations and verify their recorded cutoff boundaries."""

import argparse
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from forward_public_readback import checked_receipt, status
from etf_research.evidence_archive import capture, restore, safe_path
from etf_research.policy_events import instant
from etf_research.publication import read, sha


REPORT = Path(__file__).resolve().parent
MICROSECOND = timedelta(microseconds=1)


def verify(root):
    report = read(REPORT / 'registration.json')
    new, retained = report['newRegistrations'], report['retainedRegistrations']
    files, operations = {}, set()
    names = set()
    for entry in (*new, *retained):
        name = entry['receipt']
        path = safe_path(root, name)
        proof = checked_receipt(root, name, read(path))
        if (sha(path) != entry['sha256'] or name in names or proof['operation'] in operations
                or proof['verifiedAt'] != entry['verifiedAt']):
            raise ValueError('Account registration differs: ' + name)
        names.add(name)
        operations.add(proof['operation'])
        for file, digest in proof['files'].items():
            if files.setdefault(file, digest) != digest:
                raise ValueError('Conflicting account file: ' + file)

    with TemporaryDirectory(prefix='etf-forward-account-backfill-') as directory:
        work = Path(directory)
        snapshot = capture(root, work / 'store', sorted(set(files) | names))
        recovered = work / 'restored'
        restoration = restore(work / 'store', snapshot['snapshot'], recovered)
        cases = []
        for entry in new:
            ready = instant(entry['verifiedAt'])
            operation = entry['operation']
            before = status(recovered, ready - MICROSECOND, operation=operation)
            at = status(recovered, ready, operation=operation)
            excluded = status(recovered, ready, operation=operation,
                              host_ready_through=instant(entry['hostReadyAt']) - MICROSECOND)
            if (before['status'] != 'awaiting_readback' or at.get('receipt') != entry['receipt']
                    or at['status'] != 'verified' or at['proof']['checkpointSha256'] != entry['checkpointSha256']
                    or excluded['status'] != 'awaiting_readback'):
                raise ValueError('Account time boundary differs: ' + operation)
            cases.append(dict(session=entry['valuationThrough'], before=before['status'],
                              at=at['status'], beforeHostReady=excluded['status']))
        latest = status(recovered, instant(report['lastNewReadbackAt']))
        if (latest['status'] != 'verified' or latest['invalidReceipts']
                or latest['proof']['valuationThrough'] != '2026-12-09'
                or restoration['verified_files'] != len(set(files) | names)):
            raise ValueError('Restoration or latest account registration differs')

    return dict(schemaVersion=1, verifiedRegistrations=len(names), verifiedFiles=restoration['verified_files'],
                uniqueAccountSources=len(files), latestValuation=latest['proof']['valuationThrough'], cases=cases)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=REPORT.parents[1])
    print(json.dumps(verify(parser.parse_args().root), ensure_ascii=False, indent=2))
