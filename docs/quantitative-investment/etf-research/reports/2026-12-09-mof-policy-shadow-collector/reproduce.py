"""Replay the first Ministry order capture and verify the known revision."""

from datetime import timedelta
import json
from pathlib import Path

from collect_mof_policy_shadow import as_of, verify
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle


REPORT = Path(__file__).resolve().parent
SNAPSHOTS = REPORT.parents[1]/'data/snapshots'
SOURCE = SNAPSHOTS/'20261209T110718Z-1d0c9c60-mof-shadow-policy'
PRIOR_BODY = SNAPSHOTS/'20261209T104004Z-mof-social-security-order'
PRIOR_DIRECTORIES = SNAPSHOTS/'20261209T104407Z-mof-order-directories'


def reproduce():
    result = verify(SOURCE)
    order, = result['candidates']
    verify_bundle(PRIOR_BODY)
    verify_bundle(PRIOR_DIRECTORIES)
    earlier, = [row for row in read(PRIOR_BODY/'requests.json') if row['name'] == 'mof_order_117']
    earlier_dirs = {row['url']:row for row in read(PRIOR_DIRECTORIES/'requests.json')}
    if (earlier['url'] != order['url'] or earlier['status'] != 200
            or earlier['sha256'] != sha(PRIOR_BODY/'mof_order_117.body')
            or earlier['sha256'] != order['bodySha256']
            or not instant(earlier['receivedAt']) < instant(order['bodyReceivedAt'])):
        raise ValueError('Current official body differs from the earlier distinct receipt')
    for directory in result['directories'].values():
        first = earlier_dirs[directory['url']]
        if (first['sha256'] != directory['responseSha256'] or first['status'] != 200
                or not instant(first['receivedAt']) < instant(directory['receivedAt'])):
            raise ValueError('Directory changed from the earlier direct evidence')
    archive = read(REPORT/'archive-receipt.json')
    cutoff = instant(result['checkedAt'])
    if (archive['collectionManifestSha256'] != sha(SOURCE/'manifest.json')
            or archive['restoration']['snapshot'] != archive['snapshot']
            or archive['restoration']['verified_files'] != len(list(SOURCE.iterdir()))
            or archive['admittedToFrozenInput'] is not False
            or not archive['completeEvidenceRestored']
            or not cutoff <= instant(archive['mirrorVerifiedAt']) <= instant(archive['agreementVerifiedAt'])):
        raise ValueError('Actual mirror and isolated restoration proof is inconsistent')
    before = as_of(SOURCE,cutoff-timedelta(microseconds=1))
    if before['candidates'] or as_of(SOURCE,cutoff) != result:
        raise ValueError('Independent snapshot is visible before its evidence cutoff')
    return dict(schemaVersion=1, scope=result['scope'], admittedToFrozenInput=False,
                snapshotManifestSha256=sha(SOURCE/'manifest.json'), archiveReceiptSha256=sha(REPORT/'archive-receipt.json'),
                distinctListedUrls=len(result['listings']), matchedOrderDirectoryCount=len(order['listings']),
                previousBodyReceivedAt=earlier['receivedAt'], currentBodyReceivedAt=order['bodyReceivedAt'],
                bodySha256=order['bodySha256'], revisionKey=order['revisionKey'],
                confirmedBodyVersion='same_as_prior_receipt', cutoff=before,
                atCutoff=dict(state=result['status'], candidates=len(result['candidates'])),
                mirrorVerifiedAt=archive['mirrorVerifiedAt'])


if __name__ == '__main__':
    print(json.dumps(reproduce(),ensure_ascii=False,indent=2))
