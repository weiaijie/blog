"""Verified policy discovery exceptions for display and point-in-time audit."""

import re
from urllib.parse import quote, urlsplit

from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle


REGISTRY = 'config/observation_policy_audits.json'
GITHUB = 'https://github.com/weiaijie/blog/blob/'
PROJECT_PATH = 'docs/quantitative-investment/etf-research/'
EVIDENCE_ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, StopIteration)


def verify_notice(project, item, recorded):
    bundle = safe_path(project, item['bundle'])
    if (not bundle.is_relative_to(project.resolve()/'reports')
            or not re.fullmatch(r'[a-f0-9]{40}', item['publishedCommit'])
            or sha(bundle/'manifest.json') != item['manifestSha256']):
        raise ValueError('Policy discovery audit registration differs from evidence')
    verify_bundle(bundle)
    discovery = read(bundle/'discovery-gap.json')
    first = min(discovery, key=lambda row: instant(row['archiveVerifiedAt']))
    url = first['matchedIndexRow']['URL']
    source = next(row for row in read(bundle/'source-capture.json') if row['url'] == url)
    decision = next(row for row in read(bundle/'verification.json')['rows']
                    if row['entryDay'] == item['decisionDay'])
    cutoff = instant(decision['evidenceCutoff'])
    index_ready = instant(first['archiveVerifiedAt'])
    received = instant(source['receivedAt'])
    if (urlsplit(url).scheme != 'https' or urlsplit(url).netloc != 'www.gov.cn'
            or first['matchedTitle'] is not False or first['archivedArticle'] is not False
            or source['status'] != 200 or source['finalUrl'] != url or source['containsRelevantText'] is not True
            or sha(safe_path(bundle, source['filename'])) != source['sha256']
            or decision['eventCount'] != 0 or not index_ready <= cutoff < received <= recorded):
        raise ValueError('Policy discovery audit times or source do not reconcile')
    evidence = quote(PROJECT_PATH + item['bundle'] + '/README.md')
    return dict(decisionDay=item['decisionDay'], title=first['matchedIndexRow']['TITLE'],
                sourceUrl=url, catalogArchivedAt=index_ready.isoformat(), bodyReceivedAt=received.isoformat(),
                recordedAt=recorded.isoformat(), sealedPolicyEventCount=decision['eventCount'],
                status='verified_title_filter_miss', admittedToFrozenInput=False,
                evidenceUrl=GITHUB + item['publishedCommit'] + '/' + evidence)


def policy_coverage_audit(project, observed):
    path = safe_path(project, REGISTRY)
    if not path.is_file():
        return dict(findings=[], invalidEvidence=0)
    registry = read(path)
    if registry['schemaVersion'] != 1 or not isinstance(registry['audits'], list):
        raise ValueError('Invalid policy discovery audit registry')
    findings, invalid = [], 0
    for item in registry['audits']:
        try:
            recorded = instant(item['recordedAt'])
            if recorded <= observed:
                findings.append(verify_notice(project, item, recorded))
        except EVIDENCE_ERRORS:
            invalid += 1
    return dict(findings=findings, invalidEvidence=invalid)
