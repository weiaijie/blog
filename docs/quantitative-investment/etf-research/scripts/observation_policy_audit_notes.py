"""Verified policy discovery exceptions for display and point-in-time audit."""

from datetime import date, datetime
import re
from urllib.parse import quote, urlsplit

from policy_source_watch import Page, TITLE
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ, instant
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


def verify_source_capture(project, name, manifest_sha, sources, audited_at, *, title=None):
    snapshots = safe_path(project, 'data/snapshots')
    snapshot = safe_path(snapshots, name)
    if snapshot.parent != snapshots or sha(snapshot/'manifest.json') != manifest_sha:
        raise ValueError('Policy source snapshot differs from the published review')
    verify_bundle(snapshot)
    run = read(snapshot/'run.json')
    finished = instant(run['finishedAt'])
    receipts = read(snapshot/'requests.json')
    for source in sources:
        url = urlsplit(source['url'])
        request, = (row for row in receipts if row['url'] == source['url'])
        body = safe_path(snapshot, request['name'] + '.body')
        if (url.scheme != 'https' or url.netloc not in ('tfs.mof.gov.cn', 'www.mof.gov.cn')
                or request['final_url'] != source['url'] or request['status'] != 200 or request['curl_exit'] != 0
                or request['certificate_verification_enabled'] is not True or request['metrics']['ssl_verify_result'] != 0
                or request['receivedAt'] != source['receivedAt'] or request['sha256'] != source['sha256']
                or sha(body) != source['sha256']
                or not instant(run['startedAt']) <= instant(request['requested_at_utc'])
                <= instant(source['receivedAt']) <= finished <= audited_at):
            raise ValueError('Official policy response or receipt clock differs from the published review')
        if title is not None and (not title or title not in Page(body.read_bytes()).meta['articletitle']):
            raise ValueError('Registered title differs from the official policy document')


def review_report(project, item):
    bundle = safe_path(project, item['bundle'])
    verification = safe_path(bundle, 'verification.json')
    if (not bundle.is_relative_to(project.resolve()/'reports')
            or not re.fullmatch(r'[a-f0-9]{40}', item['publishedCommit'])
            or sha(verification) != item['verificationSha256']):
        raise ValueError('Policy source audit registration differs from the published review')
    report = read(verification)
    if report['schemaVersion'] != 1 or report['admittedToFrozenInput'] is not False:
        raise ValueError('Expected a diagnostic policy source review')
    evidence = quote(PROJECT_PATH + item['bundle'] + '/README.md')
    return report, GITHUB + item['publishedCommit'] + '/' + evidence


def verify_source_gap(project, item, recorded):
    report, evidence = review_report(project, item)
    order = report['order117']
    source = order['source']
    directories = report['ministryDirectoryScreen']
    registered = report['frozenDiscovery']
    audited_at = instant(report['asOf'])
    published = instant(order['publishedAt'])
    received = instant(source['receivedAt'])
    evidence_urls = [entry['url'] for entry in directories]
    if (order['classification'] != 'implementation_rule_candidate_outside_v1_sources'
            or registered['orderTitleMatches'] is not False
            or any(row['matchedIdentifiers'] for row in registered['priorDirectoryScreen'].values())
            or not published <= received <= audited_at <= recorded or date.fromisoformat(order['effectiveOn']) < published.date()
            or len(set(evidence_urls)) != 2 or len(evidence_urls) != 2
            or any(row['locatedOrderUrl'] != source['url'] or row['url'] in registered['registeredIndexes'].values()
                   or not received <= instant(row['receivedAt']) <= audited_at for row in directories)):
        raise ValueError('Policy source coverage or timing does not reconcile')
    source_snapshot, directory_snapshot = item['sourceSnapshot'], item['directorySnapshot']
    manifests = report['snapshotManifests']
    verify_source_capture(project, source_snapshot, manifests[source_snapshot], (source,), audited_at, title=item['title'])
    verify_source_capture(project, directory_snapshot, manifests[directory_snapshot], directories, audited_at)
    return dict(title=item['title'], sourceUrl=source['url'], publishedAt=published.isoformat(),
                bodyReceivedAt=received.isoformat(), recordedAt=recorded.isoformat(), effectiveOn=order['effectiveOn'],
                status='verified_source_coverage_gap', admittedToFrozenInput=False,
                evidenceUrl=evidence, sourceDirectoryUrls=evidence_urls)


def verify_csrc_receipt(snapshot, receipts, source, started, audited):
    request, = (row for row in receipts if row['url'] == source['url'])
    url = urlsplit(source['url'])
    body = safe_path(snapshot, request['name'] + '.body')
    if (url.scheme != 'https' or url.netloc != 'www.csrc.gov.cn' or request['status'] != 200
            or request['curl_exit'] != 0 or request['final_url'] != source['url']
            or request['certificate_verification_enabled'] is not True or request['metrics']['ssl_verify_result'] != 0
            or request['receivedAt'] != source['receivedAt'] or request['sha256'] != source['sha256']
            or sha(body) != source['sha256'] or not started <= instant(request['requested_at_utc'])
            <= instant(source['receivedAt']) <= audited):
        raise ValueError('CSRC original response or clock differs from the published review')
    return body


def verify_csrc_source_gaps(project, item, recorded):
    report, evidence = review_report(project, item)
    audited = instant(report['asOf'])
    snapshots = safe_path(project, 'data/snapshots')
    snapshot = safe_path(snapshots, item['sourceSnapshot'])
    if (snapshot.parent != snapshots or sha(snapshot/'manifest.json') != report['snapshotManifests'][snapshot.name]
            or audited > recorded):
        raise ValueError('CSRC source snapshot differs from the published review')
    verify_bundle(snapshot)
    run = read(snapshot/'run.json')
    if run['mode'] != 'manual_source_audit' or run['forwardEligible'] is not False:
        raise ValueError('Expected the independent CSRC source review')
    receipts = read(snapshot/'requests.json')
    started = instant(run['startedAt'])
    findings = []
    for name in ('governance', 'insider', 'nonpublic'):
        assessment = report['shadowAssessment'][name]
        is_consultation = name != 'governance'
        disposition = 'draft_consultation' if is_consultation else 'existing_initiative_progress'
        if assessment['disposition'] != disposition or assessment['independentEvent'] is not False:
            raise ValueError('CSRC diagnostic disposition was changed')
        source = assessment['source']
        body = verify_csrc_receipt(snapshot, receipts, source, started, audited)
        page = Page(body.read_bytes())
        title = page.meta['articletitle']
        published = datetime.strptime(page.meta['pubdate'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=TZ)
        received = instant(source['receivedAt'])
        if not title or TITLE.search(title) or published > received:
            raise ValueError('CSRC title or publication time differs from the discovery finding')
        finding = dict(title=title, sourceUrl=source['url'], publishedAt=published.isoformat(),
                       bodyReceivedAt=received.isoformat(), recordedAt=recorded.isoformat(), effectiveOn=None,
                       classification='public_consultation' if is_consultation else 'related_progress',
                       status='verified_source_coverage_gap', admittedToFrozenInput=False,
                       evidenceUrl=evidence, sourceDirectoryUrls=[])
        if is_consultation:
            verify_csrc_receipt(snapshot, receipts, assessment['draft'], started, audited)
            feedback = date.fromisoformat(assessment['consultationClosesOn'])
            if assessment['effectiveOn'] is not None or feedback < published.date():
                raise ValueError('CSRC draft dates differ from the reviewed consultation')
            finding['feedbackDeadline'] = feedback.isoformat()
        findings.append(finding)
    return findings


def policy_coverage_audit(project, observed):
    path = safe_path(project, REGISTRY)
    if not path.is_file():
        return dict(findings=[], invalidEvidence=0)
    registry = read(path)
    if registry['schemaVersion'] != 1 or not isinstance(registry['audits'], list):
        raise ValueError('Invalid policy discovery audit registry')
    result = dict(findings=[], invalidEvidence=0)
    for key, field, verify in (('audits', 'findings', verify_notice),
                               ('sourceAudits', 'sourceFindings', verify_source_gap)):
        if key not in registry:
            continue
        if not isinstance(registry[key], list):
            raise ValueError('Invalid policy discovery audit registry')
        result[field] = []
        for item in registry[key]:
            try:
                recorded = instant(item['recordedAt'])
                if recorded <= observed:
                    result[field].append(verify(project, item, recorded))
            except EVIDENCE_ERRORS:
                result['invalidEvidence'] += 1
    supplements = registry.get('csrcSourceAudits', [])
    if not isinstance(supplements, list):
        raise ValueError('Invalid CSRC discovery audit registry')
    for item in supplements:
        try:
            recorded = instant(item['recordedAt'])
            if recorded <= observed:
                findings = verify_csrc_source_gaps(project, item, recorded)
                result.setdefault('sourceFindings', []).extend(findings)
        except EVIDENCE_ERRORS:
            result['invalidEvidence'] += 1
    return result
