"""Capture Ministry of Finance order candidates for independent review."""

import argparse
from datetime import date, datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

from collect_policy_etf_day import POLICY_CAP, usable
from etf_research.http_capture import fetch, load_policy, save_transport
from etf_research.policy_events import TZ, instant, publication_bound
from etf_research.publication import create, read, seal, sha, verify_bundle
from policy_source_watch import Page, normalized


DIRECTORIES = {
    'mof_tfs_index': ('https://tfs.mof.gov.cn/caizhengbuling/', 'liBox'),
    'mof_main_index': ('https://www.mof.gov.cn/gkml/bulinggonggao/czbl/index.htm', 'xwbd_lianbolistfrcon'),
}
HOSTS = ('tfs.mof.gov.cn', 'www.mof.gov.cn')
ORDER_PATH = re.compile(r'/caizhengbuling/\d{6}/t\d{8}_(\d+)\.htm')
RELEVANCE = re.compile(r'全国社会保障基金|社保基金|资本市场|证券投资|交易型开放式|ETF|融资融券|中长期资金|国债投资', re.I)


class OrderRows(HTMLParser):
    def __init__(self, body, list_class):
        super().__init__()
        self.list_class = list_class
        self.found = 0
        self.in_list = False
        self.row = None
        self.in_date = False
        self.rows = []
        self.feed(body.decode('utf-8-sig'))
        self.close()
        if self.found != 1 or self.in_list or not self.rows:
            raise ValueError('Missing, ambiguous or incomplete official order list')

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == 'ul' and self.list_class in fields.get('class', '').split():
            self.found += 1
            self.in_list = True
        if not self.in_list:
            return
        if tag == 'li':
            if self.row is not None:
                raise ValueError('Nested official order list item')
            self.row = dict(links=[], dates=[])
        elif self.row is not None and tag == 'a':
            self.row['links'].append((fields.get('href'), fields.get('title')))
        elif self.row is not None and tag == 'span':
            self.row['dates'].append('')
            self.in_date = True

    def handle_endtag(self, tag):
        if not self.in_list:
            return
        if tag == 'span':
            self.in_date = False
        elif tag == 'li' and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        elif tag == 'ul':
            if self.row is not None:
                raise ValueError('Unclosed row in official order list')
            self.in_list = False

    def handle_data(self, value):
        if self.in_date and self.row is not None:
            self.row['dates'][-1] += value


def directory_rows(body, source, observed_date):
    base, list_class = DIRECTORIES[source]
    rows = {}
    for raw in OrderRows(body, list_class).rows:
        (href, title), = raw['links']
        listing, = raw['dates']
        if not href or not title or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', listing.strip()):
            raise ValueError('Missing full title, link or day-precision date')
        url = urljoin(base, href)
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or parsed.netloc != HOSTS[0] or parsed.query or parsed.fragment
                or not ORDER_PATH.fullmatch(parsed.path) or url in rows):
            raise ValueError('Unexpected or duplicate official order URL')
        listed = date.fromisoformat(listing.strip())
        if listed > observed_date:
            raise ValueError('Order directory contains a future date')
        rows[url] = dict(title=normalized(title), listedOn=listed.isoformat())
    dates = [row['listedOn'] for row in rows.values()]
    if dates != sorted(dates, reverse=True):
        raise ValueError('Official order directory is no longer sorted by date')
    return rows


def evidence(folder, row, expected_name, url, started, checked):
    canonical = folder/(expected_name+'.body')
    if (row['name'] != expected_name or row['url'] != url or sha(canonical) != row['sha256']
            or canonical.stat().st_size != row['bytes']
            or not started <= instant(row['requested_at_utc']) <= instant(row['receivedAt']) <= checked):
        raise ValueError('Unbound official order evidence at '+expected_name)
    attempts = row['attempts']
    if (not attempts or row['actual_requests'] != len(attempts)
            or row['selected_attempt'] != attempts[-1]['name']
            or any(row[key] != attempts[-1][key]
                   for key in ('status','curl_exit','final_url','requested_at_utc','sha256','bytes'))):
        raise ValueError('Official order request lacks the selected attempt')
    previous = started
    for i, attempt in enumerate(attempts, 1):
        expected_attempt = f'{expected_name}_attempt_{i:02d}'
        requested = instant(attempt['requested_at_utc'])
        if (attempt['name'] != expected_attempt or attempt['url'] != url
                or sha(folder/(expected_attempt+'.body')) != attempt['sha256']
                or not previous <= requested <= instant(row['receivedAt'])):
            raise ValueError('Unbound attempt evidence at '+expected_name)
        previous = requested
    return canonical.read_bytes()


def discovery(folder, receipts, started, checked):
    if len(receipts) != len(DIRECTORIES):
        raise ValueError('Expected one receipt per official order directory')
    dirs, combined = {}, {}
    for (source, (url, _)), row in zip(DIRECTORIES.items(), receipts, strict=True):
        body = evidence(folder, row, source, url, started, checked)
        meta = dict(url=url, receivedAt=row['receivedAt'], responseSha256=row['sha256'], httpStatus=row['status'])
        dirs[source] = meta
        if not usable(row) or row['certificate_verification_enabled'] is not True:
            meta.update(status='source_unavailable', error=row.get('error','Transport verification failed'))
            continue
        try:
            rows = directory_rows(body, source, instant(row['receivedAt']).astimezone(TZ).date())
        except (ValueError, TypeError) as error:
            meta.update(status='directory_unverified', error=str(error))
            continue
        dates = [entry['listedOn'] for entry in rows.values()]
        meta.update(status='verified_first_page', rows=len(rows), newestDate=dates[0], oldestDate=dates[-1])
        for link, listing in rows.items():
            combined.setdefault(link, []).append(dict(directory=source, receivedAt=row['receivedAt'], **listing))

    candidates = {}
    for url, rows in combined.items():
        if not any(RELEVANCE.search(row['title']) for row in rows):
            continue
        versions = {(row['title'],row['listedOn']) for row in rows}
        if len(versions) != 1:
            candidates[url] = dict(url=url, listings=rows, status='conflicting_directory_entries',
                                   reviewEligible=False, admittedToFrozenInput=False)
            continue
        title, listed = versions.pop()
        candidates[url] = dict(url=url, title=title, listedOn=listed, listedOnPrecision='date', listings=rows,
                               status='pending_body', reviewEligible=False, admittedToFrozenInput=False)
    jobs = {}
    for url, item in candidates.items():
        if item['status'] != 'pending_body':
            continue
        if len(jobs) >= POLICY_CAP:
            item['status'] = 'request_limit_reached'
            continue
        name = 'order_'+ORDER_PATH.fullmatch(urlsplit(url).path)[1]
        if name in jobs:
            raise ValueError('Two distinct candidate URLs have the same document ID')
        jobs[name] = url
    return dirs, combined, candidates, jobs


def checked_body(body, item, receipt):
    page = Page(body)
    title = normalized(page.meta.get('articletitle',''))
    raw = page.meta.get('pubdate','')
    if (title != item['title'] or not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?',raw)
            or raw[:10] != item['listedOn'] or not re.search(rb'<div\s+class=["\']?TRS_Editor\b',body,re.I)):
        raise ValueError('Article title, publication date or body differs from official directory')
    if len(raw) == 10:
        value, precision = raw, 'date'
    else:
        value = datetime.fromisoformat(raw).replace(tzinfo=TZ).isoformat()
        precision = 'minute' if len(raw) == 16 else 'second'
    publication_bound(dict(published_at=value, published_at_precision=precision, timezone='Asia/Shanghai'))
    if precision != 'date' and instant(value) > instant(receipt):
        raise ValueError('Article publication is after its actual receipt')
    return value, precision


def inspect(folder, checked):
    run = read(folder/'run.json')
    started = instant(run['startedAt'])
    if run['scope'] != 'independent_mof_first_pages' or not started <= checked:
        raise ValueError('Unexpected Ministry source snapshot')
    rows = read(folder/'requests.json')
    start_count = len(DIRECTORIES)
    dirs, listings, candidates, jobs = discovery(folder, rows[:start_count], started, checked)
    for (name,url), row in zip(jobs.items(),rows[start_count:],strict=True):
        content = evidence(folder, row, name, url, started, checked)
        item = candidates[url]
        item.update(bodyReceivedAt=row['receivedAt'], bodySha256=row['sha256'], bodyHttpStatus=row['status'])
        if not usable(row) or row['certificate_verification_enabled'] is not True:
            item.update(status='body_unavailable', error=row.get('error','Transport verification failed'))
            continue
        try:
            value,precision = checked_body(content,item,row['receivedAt'])
        except (ValueError, TypeError) as error:
            item.update(status='body_unverified', error=str(error))
            continue
        revision = sha256((url+'|'+row['sha256']).encode()).hexdigest()
        item.update(status='pending_review', publishedAt=value, publishedAtPrecision=precision,
                    revisionKey=revision, reviewEligible=True)
    complete = (all(row['status']=='verified_first_page' for row in dirs.values())
                and all(item['status']=='pending_review' for item in candidates.values()))
    return dict(schemaVersion=1, checkedAt=checked.isoformat(), scope=run['scope'],
                status='verified_first_pages' if complete else 'partial_evidence',
                admittedToFrozenInput=False, directories=dirs,
                listings=[dict(url=url,sources=rows) for url,rows in listings.items()],
                candidates=list(candidates.values()))


def collect(parent):
    started = datetime.now(timezone.utc)
    folder = parent/(started.strftime('%Y%m%dT%H%M%SZ')+'-'+uuid4().hex[:8]+'-mof-shadow-policy')
    folder.mkdir(parents=True,exist_ok=False)
    create(folder/'run.json',dict(scope='independent_mof_first_pages', startedAt=started.isoformat()))
    transport = load_policy()
    save_transport(folder,transport)

    def capture(name,url):
        row = fetch(folder,name,url,transport,additional_hosts=HOSTS)
        row['receivedAt'] = datetime.now(timezone.utc).isoformat()
        return row

    rows = [capture(name,value[0]) for name,value in DIRECTORIES.items()]
    *_,jobs = discovery(folder,rows,started,datetime.now(timezone.utc))
    rows.extend(capture(name,url) for name,url in jobs.items())
    create(folder/'requests.json', rows)
    result = inspect(folder,datetime.now(timezone.utc))
    create(folder/'result.json', result)
    seal(folder)
    return folder,verify(folder)


def verify(folder):
    verify_bundle(folder)
    result = read(folder/'result.json')
    if inspect(folder,instant(result['checkedAt'])) != result:
        raise ValueError('Ministry candidate snapshot does not reproduce')
    return result


def as_of(folder, observed=None):
    result = verify(folder)
    if observed is not None and observed < instant(result['checkedAt']):
        return dict(schemaVersion=1, asOf=observed.isoformat(), scope=result['scope'],
                    status='snapshot_cutoff_in_future', admittedToFrozenInput=False,
                    directories={}, listings=[], candidates=[])
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--collect-to',type=Path,help='Create a new diagnostic snapshot under this directory')
    mode.add_argument('--verify',type=Path,help='Replay a sealed diagnostic snapshot offline')
    parser.add_argument('--as-of',type=instant,help='Replay only snapshots with a source cutoff at or before this time')
    args = parser.parse_args()
    if args.as_of is not None and args.verify is None:
        parser.error('--as-of requires --verify')
    if args.verify:
        print(json.dumps(as_of(args.verify,args.as_of),ensure_ascii=False,indent=2))
    else:
        snapshot,result = collect(args.collect_to)
        print(json.dumps(dict(snapshot=snapshot.name,status=result['status'],candidates=len(result['candidates'])),
                         ensure_ascii=False))
