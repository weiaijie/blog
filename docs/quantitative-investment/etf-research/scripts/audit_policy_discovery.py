"""Compare sealed policy discovery evidence with original announcement times."""
import argparse
from collections import Counter
from datetime import date, datetime
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit

from audit_observation_repository import CATALOG, ROOT, audit
from collect_policy_etf_day import usable
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha, verify_bundle
from policy_source_watch import INDEXES, Page, article_url, candidate, index_candidates
from review_policy_observations import reviews_as_of


def manual_capture(folder):
    verify_bundle(folder)
    source = read(folder/'run.json')
    if source['mode'] != 'manual_source_audit' or source['forwardEligible'] is not False:
        raise ValueError('Expected a diagnostic-only source capture')
    requests = read(folder/'requests.json')
    for request in requests:
        raw = safe_path(folder, request['name']+'.body')
        if sha(raw) != request['sha256'] or not usable(request):
            raise ValueError(f'Diagnostic response does not verify: {request["name"]}')
        if not instant(source['startedAt']) <= instant(request['receivedAt']):
            raise ValueError('Diagnostic response precedes its capture')
    return {request['name']: request for request in requests}


def compare_csrc_home(previous, current):
    """Compare the captured homepage links and its registered discovery candidates."""
    def snapshot(folder):
        request = manual_capture(folder)['csrc_home']
        if request['url']!=INDEXES['csrc_home']:
            raise ValueError('Expected a captured CSRC homepage')
        body = (folder/'csrc_home.body').read_bytes()
        received = instant(request['receivedAt'])
        links = set()
        for href,title in Page(body).links:
            url = urljoin(request['url'],href)
            parts = urlsplit(url)
            if (title and parts.scheme=='https' and parts.netloc=='www.csrc.gov.cn'
                    and not (parts.query or parts.fragment)
                    and re.fullmatch(r'/[a-z]+/c\d+/c\d+/content\.shtml',parts.path)):
                links.add((url,title))
        candidates = index_candidates('csrc_home',body,received.astimezone(TZ).date())
        return request,links,{(url,row['title']) for url,row in candidates.items()}

    first, old_links, old_candidates = snapshot(previous)
    second, new_links, new_candidates = snapshot(current)
    if instant(first['receivedAt']) > instant(second['receivedAt']):
        raise ValueError('CSRC comparison captures must follow receipt order')

    def changed(rows):
        return [dict(url=url,title=title) for url,title in sorted(rows)]

    return dict(previous=dict(receivedAt=first['receivedAt'],sha256=first['sha256']),
                current=dict(receivedAt=second['receivedAt'],sha256=second['sha256']),
                addedHomepageLinks=changed(new_links-old_links), removedHomepageLinks=changed(old_links-new_links),
                addedRegisteredCandidates=changed(new_candidates-old_candidates),
                removedRegisteredCandidates=changed(old_candidates-new_candidates))


def archived_reviews(ledger, store, cutoff):
    out = {}
    for receipt, review in reviews_as_of(ledger, store, cutoff):
        for row in review['entries']:
            source = row['source']
            proof = dict(publication=source['published_at'], capturedAt=source['receivedAt'],
                         sourceSha256=source['sha256'], disposition=row['decision']['disposition'],
                         reviewedAt=review['sealedAt'], reviewReceipt=receipt.relative_to(ledger).as_posix())
            out.setdefault((source['url'], source['sha256']), proof)
    return out


def article_evidence(folder, request, discovery, reviewed):
    received = instant(request['receivedAt'])
    proof = candidate((folder/(request['name']+'.body')).read_bytes(),discovery,received,received)
    return dict(publishedAt=proof['published_at'],publishedAtPrecision=proof['published_at_precision'],
                receivedAt=proof['receivedAt'],sha256=proof['sha256'],
                exactArchivedReview=reviewed.get((proof['url'],proof['sha256'])))


def reconcile(index, detail, articles, start, reviewed):
    sources = manual_capture(index)
    feed = manual_capture(detail)['csrc_news_feed']
    originals = manual_capture(articles)
    discovered, combined = {}, {}
    for name in INDEXES:
        request = sources[name]
        found = index_candidates(name, (index/(name+'.body')).read_bytes(),
                                 instant(request['receivedAt']).astimezone(TZ).date())
        discovered[name] = len(found)
        combined.update(found)
    gov = read(index/'gov_list.body')
    recent_gov = Counter(row['DOCRELPUBTIME'] for row in gov if date.fromisoformat(row['DOCRELPUBTIME']) >= start)
    posts = read(detail/'csrc_news_feed.body')['data']['results']
    bodies = {request['url']: request for request in originals.values()}
    registered, counts = [], Counter()
    reviewed_urls = {url for url,_ in reviewed}
    for url, discovery in sorted(combined.items()):
        request = bodies.get(url)
        proof, status = None, 'not_captured'
        if request is not None:
            proof = article_evidence(articles,request,discovery,reviewed)
            if proof['exactArchivedReview'] is not None:
                status = 'exact_review'
            else:
                status = 'changed_version' if url in reviewed_urls else 'unreviewed_url'
        registered.append(dict(**discovery,status=status,article=proof))
        counts[status] += 1
    result, offsets = [], Counter()
    for post in posts:
        listed = datetime.strptime(post['publishedTimeStr'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=TZ)
        numeric = datetime.fromtimestamp(post['publishedTime']/1000, TZ)
        offset = int((listed - numeric).total_seconds())
        offsets[offset] += 1
        if listed.date() < start:
            continue
        url = article_url('csrc_home', post['url'])
        if not url:
            raise ValueError('Unexpected URL in the CSRC news list')
        request = bodies.get(url)
        item = dict(url=url, title=post['title'], listTime=listed.isoformat(),
                    listEpochTimeShanghai=numeric.isoformat(), listTimeMinusEpochSeconds=offset,
                    registeredDiscovery=url in combined, article=None)
        if request:
            discovery = dict(index='csrc_home', url=url, title=post['title'], indexDate=None)
            proof = article_evidence(articles,request,discovery,reviewed)
            difference = None
            if proof['publishedAtPrecision'] != 'date':
                difference = int((instant(proof['publishedAt']) - listed).total_seconds())
            item['article'] = dict(**proof,secondsAfterList=difference)
        result.append(item)
    return dict(forwardEligible=False, fromDate=str(start), manualNewsListReceivedAt=feed['receivedAt'],
                registeredIndexCandidates=discovered, registeredArticleCoverage=dict(counts),
                registeredArticles=registered, governmentItemsPerDate=dict(sorted(recent_gov.items())), governmentNewest=max(
                    row['DOCRELPUBTIME'] for row in gov), csrcNewsPageRows=len(posts),
                csrcListTimeOffsets=dict(sorted(offsets.items())), csrcNews=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('index', type=Path, help='Sealed registered index captures')
    parser.add_argument('detail', type=Path, help='Sealed CSRC news list capture')
    parser.add_argument('articles', type=Path, help='Sealed CSRC article captures')
    parser.add_argument('--previous-index', type=Path, help='Compare with an earlier sealed CSRC homepage')
    parser.add_argument('--as-of', type=instant, help='Cutoff for matching published policy reviews')
    args = parser.parse_args()
    with TemporaryDirectory(prefix='etf-policy-discovery-') as temp:
        restored = Path(temp)/'evidence'
        public = audit(ROOT, read(ROOT/CATALOG), destination=restored)
        through = instant(public['publishedThrough'])
        cutoff = args.as_of or through
        if cutoff > through:
            parser.error('Review cutoff is later than verified public evidence')
        ledger = restored/'ledger'
        start = date.fromisoformat(read(ledger/'config/research_observation.json')['observationEarliestDate'])
        reviewed = archived_reviews(ledger, restored/'pack/archive', cutoff)
        result = reconcile(args.index, args.detail, args.articles, start, reviewed)
    if args.previous_index is not None:
        result['csrcHomepageComparison'] = compare_csrc_home(args.previous_index,args.index)
    print(json.dumps(dict(reviewCutoff=cutoff.isoformat(), **result), ensure_ascii=False))


if __name__ == '__main__':
    main()
