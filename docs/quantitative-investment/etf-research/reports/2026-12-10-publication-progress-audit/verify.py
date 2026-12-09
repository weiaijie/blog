"""Verify publication diagnostics against actual commits at each release stage."""

import argparse
import json
from pathlib import Path

from audit_publication_progress import audit
from etf_research.publication import read


PROJECT = Path(__file__).resolve().parents[2]
CURRENT = 'f64b8aa63a59cdfd5abf0e2ae2b71cf9be0edecd'
ACCOUNT = (
    ('9843142c66e4b6446d4adf88ddb0d73dcdbfbfc5', 'awaiting_publication'),
    ('f4d8c2923c8ef2ec5de56bfeaa83043c1c09c073', 'receipt_not_published'),
    ('6e031ead2af15cbd63587a5cf87cff1607d6e34f', 'verified'),
)
RESEARCH = (
    ('00dc292b0d6916066351bc822a7555266dc2e2a7', 'awaiting_publication'),
    ('ae99b464b7cefdf89c52e419f23ffe3827500fe0', 'receipt_not_published'),
    ('fcb1ba13626d2b06c35b6754789138d963d4209b', 'verified'),
)


def summary(row):
    return dict(status=row['status'], sourceFileCount=row['sourceFileCount'],
                missingFiles=len(row['missingFiles']), conflictingFiles=len(row['conflictingFiles']),
                receipt=row['receipt'])


def verify(inventory):
    pins = [commit for commit, _ in (*ACCOUNT, *RESEARCH)] + [CURRENT]
    evidence = audit(PROJECT, inventory, 'origin', pins)
    results = {row['commit']:row for row in evidence['results']}
    account, observations = [], []
    for commit, state in ACCOUNT:
        item, = [row for row in results[commit]['accounts'] if row['valuationThrough']=='2026-12-09']
        if item['status'] != state:
            raise ValueError('December 9 account publication stage differs at '+commit)
        account.append(dict(commit=commit, **summary(item)))
    for commit, state in RESEARCH:
        item = results[commit]['observations']
        if item['status'] != state:
            raise ValueError('Independent batch publication stage differs at '+commit)
        observations.append(dict(commit=commit, pendingBatchIds=item['pendingBatchIds'], **summary(item)))
    current = results[CURRENT]
    if (current['accountStates'] != dict(verified=23) or current['observations']['status'] != 'verified'
            or current['observations']['sealedBatchCount'] != 13):
        raise ValueError('Expected the original 23-account, 13-batch baseline inventory')
    return dict(schemaVersion=1, inventoryObservedAt=evidence['inventoryObservedAt'],
                comparedAt=evidence['comparedAt'], clockOrder=evidence['clockOrder'], fetchedTip=evidence['branchTip'],
                account=account, independent=observations,
                current=dict(commit=CURRENT, accountStates=current['accountStates'],
                             observations=summary(current['observations'])))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory',type=Path,help='Read-only Ubuntu inventory captured at the 13-batch baseline')
    print(json.dumps(verify(read(parser.parse_args().inventory)),ensure_ascii=False,indent=2))
