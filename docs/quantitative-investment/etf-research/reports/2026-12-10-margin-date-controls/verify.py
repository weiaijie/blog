"""Reproduce the two SSE date queries and their archived download controls."""
from datetime import date
import json
from pathlib import Path

from collect_market_state_pilot import query
from collect_sse_research_day import verify as verify_market
from market_state_pilot import result
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle


PROJECT = Path(__file__).resolve().parents[2]
SNAPSHOTS = PROJECT/'data/snapshots'
MARKET = SNAPSHOTS/'20261209T183531Z-38b18277-sse-research-day'
DOWNLOAD = SNAPSHOTS/'20261209T183537Z-2411abad-sse-margin-workbook'
CONTROLS = SNAPSHOTS/'20261209T183557Z-7a375b4f-sse-margin-date-controls'
DAY, PRIOR = date(2026,12,9), date(2026,12,8)
XLS = 'https://www.sse.com.cn/market/dealingdata/overview/margin/a/rzrqjygk'
PREVIOUS = PROJECT/'reports/2026-12-10-closeout-public-readback/overnight-margin.json'
PRIOR_XLS = SNAPSHOTS/'20261209T093202Z-sse-margin-workbooks-recheck/margin_overview_20261208.body'


def pinned_requests(folder, record, expected):
    verify_bundle(folder)
    rows = {row['name']:row for row in read(folder/'requests.json')}
    if set(rows)!=set(expected):
        raise ValueError('Official diagnostics contain an unexpected request')
    for name,(url,status) in expected.items():
        row = rows[name]
        if (row['url']!=url or row['final_url']!=url or row['status']!=status or row['curl_exit']
                or row['metrics']['ssl_verify_result']!=0 or row['sha256']!=sha(folder/(name+'.body'))
                or not instant(record['startedAt'])<=instant(row['requested_at_utc'])
                       <=instant(row['receivedAt'])<=instant(record['checkedAt'])):
            raise ValueError('Unverified official request: '+name)
    return rows


def verify():
    output = verify_market(MARKET)
    download = read(DOWNLOAD/'result.json')
    control = read(CONTROLS/'run.json')
    if (output['date']!=str(DAY) or output['margin'] is not None or output['status']!='partial_capture'
            or download['date']!=str(DAY) or download['forwardEligible'] is not False
            or control['targetDate']!=str(DAY) or control['controlDate']!=str(PRIOR)
            or control['forwardEligible'] is not False):
        raise ValueError('Expected a diagnostic with incomplete target-day coverage')

    market_rows = {row['name']:row for row in read(MARKET/'requests.json')}
    workbook = pinned_requests(DOWNLOAD,download,{'margin_overview_20261209':(XLS+'20261209.xls',404)})
    controls = pinned_requests(CONTROLS,control,{
        'exact_20261209':(query('RZRQ_HZ_INFO',DAY,DAY),200),
        'control_20261208':(query('RZRQ_HZ_INFO',PRIOR,PRIOR),200),
        'margin_overview_20261208':(XLS+'20261208.xls',200),
    })

    dates = {}
    for folder,name,sql,expected in (
            (MARKET,'margin','RZRQ_HZ_INFO',['20261208']),
            (MARKET,'detail_20261209_1','RZRQ_MX_INFO',[]),
            (CONTROLS,'exact_20261209','RZRQ_HZ_INFO',[]),
            (CONTROLS,'control_20261208','RZRQ_HZ_INFO',['20261208'])):
        body = result(folder,name,sql)
        values = [row['opDate'] for row in body['result']]
        if values!=expected or body['pageHelp']['total']!=len(expected):
            raise ValueError('Unexpected SSE response dates: '+name)
        dates[name] = values

    old = {row['name']:row for row in read(PREVIOUS)['requests']}
    for name,row in {**market_rows,**workbook}.items():
        if row['sha256']!=old[name]['sha256'] or instant(row['receivedAt'])<=instant(old[name]['receivedAt']):
            raise ValueError('Reported comparison to the previous collection does not match: '+name)
    if controls['margin_overview_20261208']['sha256']!=sha(PRIOR_XLS):
        raise ValueError('The positive-control workbook differs from the earlier verified byte sequence')

    captures = []
    for folder,rows in ((MARKET,market_rows),(DOWNLOAD,workbook),(CONTROLS,controls)):
        captures.append(dict(path=folder.relative_to(PROJECT).as_posix(),manifestSha256=sha(folder/'manifest.json'),
                             requests=[{key:row[key] for key in ('name','url','status','receivedAt','sha256')}
                                       for row in rows.values()]))
    return dict(schemaVersion=1,tradeDay=str(DAY),targetMarginVerified=False,formalAdmission=False,
                sameBytesAs0007=sorted(old),returnedDates=dates,priorWorkbookMatches=True,captures=captures)


if __name__=='__main__':
    print(json.dumps(verify(),ensure_ascii=False,indent=2))
