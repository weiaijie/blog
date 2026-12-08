"""Replay a separate official economic-agenda title screen on archived indexes."""

import argparse
from datetime import date, timedelta
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, verified_cutoff
from build_observation_closeout import publication_catalog_at
from collect_policy_etf_day import usable
from observation_status import archive_index
from policy_source_watch import GOV_LIST, article_url, index_candidates, normalized
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha


AGENDA_TITLES = {
    'politburo_economic_agenda': re.compile(
        r'^中共中央政治局(?:召开会议|举行会议).*?(?:分析|研究|部署|讨论).{0,32}(?:经济工作|经济形势)'
    ),
    'central_economic_work_conference': re.compile(r'^中央经济工作会议(?:在.{1,12})?(?:举行|召开)'),
}


def additional_candidates(body, received_day):
    legacy = index_candidates('gov_list', body, received_day)
    earliest = received_day-timedelta(days=7)
    candidates = {}
    for row in json.loads(body):
        published_day = date.fromisoformat(row['DOCRELPUBTIME'])
        url = article_url('gov_list', row['URL'])
        if not url or url in legacy or published_day < earliest:
            continue
        title = normalized(row['TITLE'])
        for kind, pattern in AGENDA_TITLES.items():
            if pattern.search(title):
                candidate = dict(url=url, title=title, indexDate=published_day.isoformat(), kind=kind)
                key = (url, title)
                if candidates.setdefault(key,candidate) != candidate:
                    raise ValueError('Economic agenda index carries a conflicting date')
    return sorted(candidates.values(), key=lambda row:(row['url'],row['title']))


def confirmed_gov_directory(root, formal, record):
    if record['coverage'] is None:
        return None
    proof = record['coverage']['evidence']['policyEtf']
    folder = safe_path(root, proof['path'])
    if sha(folder/'manifest.json') != proof['manifestSha256']:
        raise ValueError('Policy directory manifest differs from archive receipt')
    manifest = read(folder/'manifest.json')
    requests = safe_path(folder, 'requests.json')
    if sha(requests) != manifest['requests.json']:
        raise ValueError('Policy directory request inventory differs')
    row, = [r for r in read(requests) if r['name']=='gov_list']
    if row['url'] != GOV_LIST or not usable(row):
        return None
    raw = safe_path(folder, 'gov_list.body')
    digest = sha(raw)
    received = instant(row['receivedAt'])
    if (digest != manifest['gov_list.body'] or digest != row['sha256']
            or not instant(record['startedAt']) <= received <= instant(formal['archiveVerifiedAt'])):
        raise ValueError('Policy directory bytes or receipt clock differ')
    return raw, received, digest


def agenda_audit(restored, observed):
    root, store = restored/'ledger', restored/'pack/archive'
    config = read(root/'config/research_observation.json')
    by_date, issues = archive_index(root,store,config,observed)
    attempts = [item for rows in by_date.values() for item in rows]
    attempts.sort(key=lambda item: (instant(item[0]['archiveVerifiedAt']), item[0]['archive']))
    screened, failures, found = 0, [], {}
    for formal, record in attempts:
        try:
            source = confirmed_gov_directory(root,formal,record)
            if source is None:
                failures.append(dict(archiveSha256=formal['archive'], reason='official_directory_unavailable'))
                continue
            raw, received, digest = source
            matches = additional_candidates(raw.read_bytes(), received.astimezone(TZ).date())
        except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as error:
            failures.append(dict(archiveSha256=formal['archive'], reason=type(error).__name__))
            continue
        screened += 1
        seen = dict(indexReceivedAt=received.isoformat(), archiveVerifiedAt=formal['archiveVerifiedAt'],
                    archiveSha256=formal['archive'], directorySha256=digest,
                    directoryPath=raw.relative_to(root).as_posix())
        for hit in matches:
            key = hit['url'],hit['title']
            found.setdefault(key, dict(hit, appearances=[]))['appearances'].append(seen)
    return dict(schemaVersion=1, asOf=observed.isoformat(), scope='gov_list_only',
                rulePatterns={name:pattern.pattern for name,pattern in AGENDA_TITLES.items()},
                archivedAttempts=len(attempts), screenedDirectories=screened, unavailableDirectories=failures,
                archiveIssues=dict(issues), candidates=list(found.values()), admittedToFrozenInput=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of',type=instant)
    parser.add_argument('--public-manifest', help='Pin the exact published batch manifest')
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    catalog = read(project/CATALOG)
    if args.public_manifest:
        catalog = publication_catalog_at(project,catalog,args.public_manifest)
    with TemporaryDirectory(prefix='etf-policy-agenda-') as working:
        restored = Path(working)/'evidence'
        chain = audit(project,catalog,destination=restored)
        observed = verified_cutoff(instant(chain['publishedThrough']), args.as_of)
        result = agenda_audit(restored,observed)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))


if __name__ == '__main__':
    main()
