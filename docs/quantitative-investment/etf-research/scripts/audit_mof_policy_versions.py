"""Audit archived Ministry of Finance candidate versions at an evidence cutoff."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from collect_mof_policy_shadow import verify
from observation_policy_audit_notes import REGISTRY, review_report, verify_source_gap
from etf_research.policy_events import instant
from etf_research.publication import read, sha


def source_reviews(project, as_of):
    registry = read(project / REGISTRY)
    if registry['schemaVersion'] != 1:
        raise ValueError('Unsupported policy audit registry version')
    reviews = {}
    for item in sorted(registry['sourceAudits'], key=lambda row: instant(row['recordedAt'])):
        recorded = instant(item['recordedAt'])
        if recorded > as_of:
            continue
        proof = verify_source_gap(project, item, recorded)
        report, _ = review_report(project, item)
        source = report['order117']['source']
        reviews.setdefault((source['url'], source['sha256']), []).append(proof)
    return reviews


def verified_capture(folder, receipt_path, receipt):
    saved = verify(folder)
    manifest = folder / 'manifest.json'
    manifest_sha = sha(manifest)
    restored = receipt['restoration']
    if (receipt['schemaVersion'] != 1 or receipt['scope'] != 'mof_policy_shadow'
            or receipt['admittedToFrozenInput'] is not False
            or receipt['completeEvidenceRestored'] is not True
            or receipt['collectionManifestSha256'] != manifest_sha
            or not re.fullmatch(r'[0-9a-f]{64}', receipt['snapshot'])
            or not re.fullmatch(r'[0-9a-f]{64}', receipt['mirrorReceiptSha256'])
            or restored['snapshot'] != receipt['snapshot']
            or restored['verified_files'] != len(read(manifest)) + 1
            or restored['destination_was_new'] is not True or restored['activates_services'] is not False
            or not instant(saved['checkedAt']) <= instant(receipt['mirrorVerifiedAt'])
                <= instant(receipt['agreementVerifiedAt'])):
        raise ValueError(f'Ministry archive receipt differs from its collected evidence: {folder.name}')
    summary = dict(snapshot=folder.name, manifestSha256=manifest_sha, archiveSha256=receipt['snapshot'],
                   archiveReceiptSha256=sha(receipt_path), checkedAt=saved['checkedAt'],
                   mirrorVerifiedAt=receipt['mirrorVerifiedAt'], availableAt=receipt['agreementVerifiedAt'],
                   status=saved['status'], directories=saved['directories'],
                   candidateAttempts=saved['candidates'])
    return summary


def audit(project, inputs, as_of):
    captures = []
    manifests = set()
    for folder, receipt_path in inputs:
        receipt = read(receipt_path)
        if instant(receipt['agreementVerifiedAt']) > as_of:
            continue
        capture = verified_capture(folder, receipt_path, receipt)
        manifest = capture['manifestSha256']
        if manifest in manifests:
            raise ValueError('Duplicate Ministry collection manifest')
        captures.append(capture)
        manifests.add(manifest)
    captures.sort(key=lambda row: (instant(row['availableAt']), row['manifestSha256']))

    reviews = source_reviews(project, as_of) if captures else {}
    documents = {}
    for capture in captures:
        for row in capture['candidateAttempts']:
            document = documents.setdefault(row['url'], dict(url=row['url'], versions={}, unresolvedAttempts=[]))
            if not row['reviewEligible']:
                document['unresolvedAttempts'].append(dict(snapshot=capture['snapshot'],
                    availableAt=capture['availableAt'], status=row['status']))
                continue
            version_reviews = reviews.get((row['url'], row['bodySha256']), [])
            version = document['versions'].setdefault(row['revisionKey'], dict(
                revisionKey=row['revisionKey'], bodySha256=row['bodySha256'], title=row['title'],
                publishedAt=row['publishedAt'], publishedAtPrecision=row['publishedAtPrecision'],
                firstArchiveAvailableAt=capture['availableAt'],
                reviewStatus='reviewed_diagnostic' if version_reviews else 'pending_review',
                reviews=version_reviews, receipts=[]))
            version['receipts'].append(dict(snapshot=capture['snapshot'], bodyReceivedAt=row['bodyReceivedAt'],
                                           checkedAt=capture['checkedAt'], availableAt=capture['availableAt']))
    for document in documents.values():
        document['versions'] = list(document['versions'].values())
        for version in document['versions']:
            received = [row['bodyReceivedAt'] for row in version['receipts']]
            version['firstBodyReceivedAt'] = min(received, key=instant)
            version['latestBodyReceivedAt'] = max(received, key=instant)
    return dict(schemaVersion=1, asOf=as_of.isoformat(), scope='mof_policy_shadow',
                admittedToFrozenInput=False, captures=captures, documents=list(documents.values()),
                distinctVersions=sum(len(row['versions']) for row in documents.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--capture', nargs=2, action='append', type=Path, required=True,
                        metavar=('SNAPSHOT_DIR', 'ARCHIVE_RECEIPT'))
    parser.add_argument('--as-of', type=instant, required=True)
    args = parser.parse_args()
    if args.as_of > datetime.now(timezone.utc):
        parser.error('The evidence cutoff cannot be in the future')
    print(json.dumps(audit(args.project, args.capture, args.as_of), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
