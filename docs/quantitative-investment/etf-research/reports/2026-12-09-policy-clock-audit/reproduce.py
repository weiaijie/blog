"""Reconcile the December 9 sealed policy feature and its afternoon source checks."""

import argparse
from datetime import date
import json
from pathlib import Path
import re
from urllib.parse import quote, urljoin, urlsplit

from pypdf import PdfReader

from audit_policy_agenda_candidates import additional_candidates
from audit_policy_discovery import archived_reviews, manual_capture
from collect_policy_etf_day import discovery
from observation_policy_input_audit import audit_policy_input_from_archive
from policy_source_watch import Page, TITLE, article_url, candidate, normalized
from review_policy_observations import BodyText, compact
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha, verify_bundle


PROJECT = Path(__file__).resolve().parents[2]
SNAPSHOTS = PROJECT/'data/snapshots'
INDEXES = SNAPSHOTS/'20261209T094134Z-policy-dec09-crosscheck'
DOCUMENTS = SNAPSHOTS/'20261209T094334Z-csrc-dec09-documents'
PRIOR = PROJECT/'reports/2026-12-08-policy-coverage-audit'
ENTRY = date(2026, 12, 9)


def bound_article(folder, row, discovered):
    data = (folder/(row['name']+'.body')).read_bytes()
    if row['url'] != discovered['url']:
        raise ValueError('Official article and directory URL differ')
    received = instant(row['receivedAt'])
    return candidate(data, discovered, received, received)


def verify_pdf(folder, captures, name, notice):
    row = captures[name]
    page = Page((folder/(notice+'.body')).read_bytes())
    links = {quote(urljoin(captures[notice]['url'], href), safe=':/%') for href, _ in page.links}
    if row['url'] not in links:
        raise ValueError('PDF has no link on the archived official notice')
    document = PdfReader(folder/(name+'.body'))
    return dict(url=row['url'], receivedAt=row['receivedAt'], sha256=row['sha256'], pages=len(document.pages)), document


def review_documents(folder, captures, news):
    pages = {}
    for name in ('governance', 'insider_news', 'nonpublic_news'):
        row = captures[name]
        index_row = news[row['url']]
        topic = dict(index='csrc_home', url=row['url'], title=normalized(index_row['title']), indexDate=None)
        evidence = bound_article(folder, row, topic)
        pages[name] = dict(article=evidence, listedAt=index_row['publishedTimeStr'],
                           registeredTitleMatched=bool(TITLE.search(topic['title'])))

    body = compact(''.join(BodyText((folder/'governance.body').read_bytes()).parts))
    if '2026年4月以来' not in body or '11月27日，国务院常务会议' not in body:
        raise ValueError('Company governance progress has a different source context')
    pages['governance']['classification'] = 'existing_initiative_progress'

    for prefix in ('insider', 'nonpublic'):
        news_name, notice = prefix+'_news', prefix+'_notice'
        announcement = captures[notice]
        news_page = Page((folder/(news_name+'.body')).read_bytes())
        target = urlsplit(announcement['url'])
        linked_notice, = [link for href, _ in news_page.links
                          if (link := urlsplit(urljoin(captures[news_name]['url'], href))).scheme in ('http', 'https')
                          and link._replace(scheme='https') == target]
        notice_text = compact(''.join(BodyText((folder/(notice+'.body')).read_bytes()).parts))
        if '意见反馈截止时间为2027年1月4日' not in notice_text:
            raise ValueError('Consultation deadline differs from the archived notice')
        draft, pdf = verify_pdf(folder, captures, prefix+'_draft', notice)
        explanation, _ = verify_pdf(folder, captures, prefix+'_explanation', notice)
        tail = compact(pdf.pages[-1].extract_text())
        if not re.search(r'实施日期】本规则自X?年X?月X?日起施行', tail):
            raise ValueError('Draft effective-date placeholder changed')
        pages[news_name].update(classification='draft_consultation', consultationClosesOn='2027-01-04',
                                effectiveOn=None, noticeLink=linked_notice.geturl(), notice={key: announcement[key] for key in
                                                          ('url','receivedAt','sha256')},
                                draft=draft, explanation=explanation)
    return pages


def reproduce(root, store, index_folder, document_folder):
    indexes, documents = manual_capture(index_folder), manual_capture(document_folder)
    observed = max(instant(row['receivedAt']) for row in (*indexes.values(), *documents.values()))
    sealed = audit_policy_input_from_archive(PROJECT, root, store, ENTRY, observed)
    cutoff = instant(sealed['evidenceCutoff'])
    if (sealed['reproduction'] != 'sealed_decision' or sealed['eventCount'] != 0
            or sealed['coveredIntervals'] != 5 or set(sealed['statusCounts']) != {'complete'}
            or any(instant(row['receivedAt']) <= cutoff for row in (*indexes.values(), *documents.values()))):
        raise ValueError('Coverage or separation from the original feature cutoff changed')

    registered, issues = discovery(index_folder, indexes)
    if issues:
        raise ValueError(f'Official directory audit incomplete: {issues}')
    before = archived_reviews(root, store, cutoff)
    bodies = []
    for name, discovered in registered.items():
        proof = bound_article(index_folder, indexes[name], discovered)
        bodies.append(dict(article=proof, exactArchivedReview=before.get((proof['url'],proof['sha256']))))

    prior_body = PRIOR/'gov-cn.body'
    verify_bundle(PRIOR)
    previous = read(PRIOR/'source-capture.json')[0]
    if sha(prior_body) != previous['sha256']:
        raise ValueError('Previously captured government text changed')
    first_body = instant(previous['receivedAt'])
    date_received = instant(indexes['gov_list']['receivedAt']).astimezone(TZ).date()
    agenda, = additional_candidates((index_folder/'gov_list.body').read_bytes(), date_received)
    reviewed_agenda = bound_article(index_folder, indexes['agenda_01'], dict(
        index='gov_list', url=agenda['url'], title=agenda['title'], indexDate=agenda['indexDate']))
    if (reviewed_agenda['sha256'] != previous['sha256'] or first_body >= cutoff
            or any(url == agenda['url'] for url, _ in before)):
        raise ValueError('Government candidate chronology or formal review status differs')
    gov_review = dict(article=reviewed_agenda, firstBodyReceivedAt=previous['receivedAt'],
                      sameAsFirstBody=True, formalReviewAtCutoff=False, classification='macro_agenda_candidate')

    news_rows = read(index_folder/'csrc_news_feed.body')['data']['results']
    news = {article_url('csrc_home', row['url']):row for row in news_rows}
    return dict(schemaVersion=1, asOf=observed.isoformat(), formalPolicyInput=sealed,
                registeredBodies=bodies, governmentAgenda=gov_review, csrcDocuments=review_documents(
                    document_folder, documents, news), csrcFeedRows=len(news_rows), csrcFeedNewest=max(
                    row['publishedTimeStr'] for row in news_rows), forwardEligible=False,
                manifests={folder.name:sha(folder/'manifest.json') for folder in (index_folder, document_folder)})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--observation-root', type=Path, required=True)
    parser.add_argument('--archive-store', type=Path, required=True)
    parser.add_argument('--indexes', type=Path, default=INDEXES)
    parser.add_argument('--documents', type=Path, default=DOCUMENTS)
    args = parser.parse_args()
    record = reproduce(args.observation_root.resolve(), args.archive_store.resolve(), args.indexes, args.documents)
    print(json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False))
