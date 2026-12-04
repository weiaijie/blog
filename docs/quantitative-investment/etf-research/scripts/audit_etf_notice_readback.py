"""Verify whether a notice body changed while its official catalog entry stayed the same."""
import argparse
from datetime import date
import json
from pathlib import Path
from urllib.parse import parse_qs

from collect_policy_etf_day import usable
from etf_research.admission import catalog_rows
from etf_research.baselines import SYMBOLS
from etf_research.catalog_changes import diff_catalogs, official_notice_url
from etf_research.policy_events import instant
from etf_research.publication import inside, read, sha, verify_bundle


ROOT = Path(__file__).resolve().parents[1]
CATALOG_URL = 'https://query.sse.com.cn/commonQuery.do'


def captured(folder):
    verify_bundle(folder)
    response = {}
    for row in read(folder/'requests.json'):
        body = inside(folder,row['name']+'.body')
        if row['name'] in response or row['sha256']!=sha(body) or row['bytes']!=body.stat().st_size:
            raise ValueError('Request does not match its sealed body: '+row['name'])
        if instant(row['requested_at_utc'])>instant(row['receivedAt']):
            raise ValueError('Response was received before its request: '+row['name'])
        response[row['name']] = row,body
    return response


def catalog(source, symbol):
    request,body = source['catalog_'+symbol]
    endpoint,_,query = request['url'].partition('?')
    fields = parse_qs(query,keep_blank_values=True)
    if (not usable(request) or endpoint!=CATALOG_URL or
            fields.get('sqlId')!=['COMMON_PL_JJXX_JJGG_NEW_L'] or
            fields.get('SECURITY_CODE')!=[symbol] or fields.get('TITLE')!=['']):
        raise ValueError('Official fund notice catalog request not verified: '+symbol)
    start,end = (date.fromisoformat(fields[key][0]) for key in ('START_DATE','END_DATE'))
    rows = catalog_rows(read(body),symbol)
    if end<start or any(not start<=date.fromisoformat(row['SSEDATE'])<=end for row in rows.values()):
        raise ValueError('Official catalog dates fall outside the verified request: '+symbol)
    return request,rows,fields,end


def body_state(current, history):
    if len(current)!=1 or not current[0]['verified']:
        return 'current_body_unverified'
    previous = [row for row in history if row['verified'] and
                instant(row['receivedAt'])<instant(current[0]['receivedAt'])]
    if not previous:
        return 'prior_body_unavailable'
    latest_time = max(instant(row['receivedAt']) for row in previous)
    prior = {row['sha256'] for row in previous if instant(row['receivedAt'])==latest_time}
    if len(prior)!=1:
        return 'prior_body_conflict'
    return 'same_body' if current[0]['sha256'] in prior else 'body_changed'


def audit(snapshots, earlier, later, history):
    sources = {name:captured(inside(snapshots,name)) for name in dict.fromkeys((earlier,later,*history))}
    report = {}
    for symbol in SYMBOLS:
        prior,old,scope,prior_end = catalog(sources[earlier],symbol)
        current,new,current_scope,current_end = catalog(sources[later],symbol)
        filters = {'END_DATE'}
        if ({key:value for key,value in scope.items() if key not in filters} !=
                {key:value for key,value in current_scope.items() if key not in filters}
                or current_end<prior_end or instant(prior['receivedAt'])>=instant(current['receivedAt'])):
            raise ValueError('Official catalog scopes or receipt order differ: '+symbol)
        changes = diff_catalogs(new,old)
        latest = max((row['SSEDATE'] for row in new.values()),default=None)
        selected = {url for url,row in new.items() if row['SSEDATE']==latest}
        selected.update(row['url'] for row in changes if row['after'] is not None)
        notices = []
        for url in sorted(selected):
            full = official_notice_url(url)
            versions = []
            for name in dict.fromkeys((*history,earlier,later)):
                for row,body in sources[name].values():
                    if row['url']==full:
                        versions.append(dict(snapshot=name,name=row['name'],receivedAt=row['receivedAt'],
                                             sha256=row['sha256'],httpStatus=row['status'],
                                             verified=usable(row) and body.read_bytes().startswith(b'%PDF')))
            current_versions = [row for row in versions if row['snapshot']==later]
            previous_versions = [row for row in versions if row['snapshot']!=later]
            state = body_state(current_versions,previous_versions)
            notices.append(dict(url=full, catalogDate=new[url]['SSEDATE'], title=new[url]['TITLE'],
                                status=state, versions=versions))
        report[symbol] = dict(previousRows=len(old), currentRows=len(new),
                              sameCatalogBytes=prior['sha256']==current['sha256'],
                              catalogChanges=changes, bodies=notices)
    return dict(schemaVersion=1, earlierCatalog=earlier, laterCatalog=later, symbols=report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before',required=True)
    parser.add_argument('--after',required=True)
    parser.add_argument('--body-history',action='append',default=[])
    args = parser.parse_args()
    print(json.dumps(audit(ROOT/'data/snapshots',args.before,args.after,args.body_history),ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
