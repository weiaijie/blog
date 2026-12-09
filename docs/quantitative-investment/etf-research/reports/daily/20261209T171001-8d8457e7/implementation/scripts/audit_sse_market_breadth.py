"""Capture and reconcile one Shanghai close for a separate market-breadth pilot."""
import argparse
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from urllib.parse import urlencode

from etf_research.admission import completed_date, sessions_between
from etf_research.exchange_calendar import calendar_at
from etf_research.http_capture import fetch, load_policy, save_transport
from etf_research.policy_events import TZ, instant
from etf_research.publication import create, read, seal, sha, verify_bundle

ROOT = Path(__file__).resolve().parents[1]
QUOTE = 'https://yunhq.sse.com.cn:32042/v1/sh1/list/exchange/'
QUERY = 'https://query.sse.com.cn/'
SELECT = 'code,name,open,high,low,last,prev_close,chg_rate,volume,amount,tradephase,change,amp_rate,cpxxsubtype,cpxxprodusta'
STATISTICS = 'COMMON_SSE_SJ_GPSJ_GPSJZM_TJSJ_L'
STOCK_LIST = 'COMMON_SSE_CP_GPJCTPZ_GPLB_GP_L'
SUSPENSION = 'GW_PL_JYTS_TFPXX'
CDR_NOTICE = 'https://www.sse.com.cn/disclosure/announcement/listing/c/c_20201027_5242851.shtml'
QUOTES = {'ashare':'ASH','kshare':'KSH','bshare':'BSH'}
ROSTERS = {'ashare':('1','1'),'kshare':('8','2')}


def pages(size, page):
    return {'pageHelp.cacheSize':1,'pageHelp.beginPage':page,'pageHelp.pageNo':page,'pageHelp.pageSize':size}


def query_day(day, request):
    """Use the same request sequence for collection and offline replay."""
    key = day.strftime('%Y%m%d')
    quotes, stamp = {}, None
    for board, subtype in QUOTES.items():
        rows, total, begin = {}, None, 0
        while total is None or begin < total:
            url = QUOTE+board+'?'+urlencode(dict(select=SELECT,order='code,ase',begin=begin,end=begin+250))
            data = request(f'quotes_{board}_{begin//250+1:02d}',url)
            incoming = data['total']
            if type(incoming) is not int or not 0 < incoming <= 5000 or (total is not None and incoming != total):
                raise ValueError(f'Quote inventory changed for {board}')
            total = incoming
            end = min(begin+250, total)
            timestamp = datetime.strptime(f"{data['date']} {data['time']:06}",'%Y%m%d %H%M%S').replace(tzinfo=TZ)
            if timestamp.date() != day or timestamp.hour < 16 or (stamp is not None and timestamp != stamp):
                raise ValueError(f'Quote dates or publication clocks differ for {board}')
            stamp = timestamp
            if data['begin'] != begin or data['end'] != end or len(data['list']) != end-begin:
                raise ValueError(f'Incomplete quote page for {board}')
            for row in data['list']:
                if len(row) != 15 or not isinstance(row[0],str):
                    raise ValueError(f'Unexpected quote format for {board}')
                code = row[0]
                if len(code) != 6 or not code.isascii() or not code.isdecimal() or code in rows or row[13] != subtype:
                    raise ValueError(f'Unverified or duplicate quote for {board}: {code}')
                rows[code] = row
            begin = end
        if list(rows) != sorted(rows):
            raise ValueError(f'Unexpected quote ordering for {board}')
        quotes[board] = rows

    rosters = {}
    for board, (stock_type, listing_board) in ROSTERS.items():
        stocks, total, page = {}, None, 1
        while total is None or len(stocks) < total:
            url = QUERY+'sseQuery/commonQuery.do?'+urlencode(dict(STOCK_TYPE=stock_type,REG_PROVINCE='',CSRC_CODE='',STOCK_CODE='',
                sqlId=STOCK_LIST,COMPANY_STATUS='2,4,5,7,8',type='inParams',isPagination='true',**pages(500,page)))
            data = request(f'roster_{board}_{page:02d}',url)
            pagination = data['pageHelp']
            incoming = pagination['total']
            if type(incoming) is not int or not 0 < incoming <= 5000 or (total is not None and incoming != total):
                raise ValueError(f'Listing inventory changed for {board}')
            total = incoming
            expect = min(500, total-(page-1)*500)
            if (data['sqlId'] != STOCK_LIST or data['actionErrors'] or data['fieldErrors']
                    or pagination['pageNo'] != page or pagination['pageSize'] != 500
                    or pagination['pageCount'] != (total+499)//500 or pagination['data'] != data['result']
                    or len(data['result']) != expect):
                raise ValueError(f'Incomplete listing page for {board}')
            for row in data['result']:
                code = row['A_STOCK_CODE']
                if row['STOCK_TYPE'] != stock_type or row['LIST_BOARD'] != listing_board or code in stocks:
                    raise ValueError(f'Unverified or duplicate listing: {code}')
                stocks[code] = row
            page += 1
        rosters[board] = stocks

    stats = request('stock_statistics', QUERY+'commonQuery.do?'+urlencode(dict(sqlId=STATISTICS,
        PRODUCT_NAME='股票,主板,科创板',type='inParams',TRADE_DATE=day.isoformat())))
    if stats['sqlId'] != STATISTICS or len(stats['result'])!=3 or {row['TRADE_DATE'] for row in stats['result']}!={key}:
        raise ValueError('Trading-day stock statistics do not match the requested date')
    counts = {row['PRODUCT_NAME']:int(row['SECURITY_NUM']) for row in stats['result']}
    if counts != {'股票':sum(map(len,quotes.values())),'主板':len(quotes['ashare'])+len(quotes['bshare']),
                  '科创板':len(quotes['kshare'])}:
        raise ValueError('Quoted inventory differs from daily exchange statistics')

    halted = session_suspensions(key, request)
    depositary_receipts = {code for code in quotes['kshare'] if code.startswith('689')}
    if depositary_receipts:
        cdr = request('cdr_listing_notice',CDR_NOTICE)
        if depositary_receipts != {'689009'} or '689009' not in cdr or '存托凭证科创板上市交易' not in cdr:
            raise ValueError('CDR classification is unverified')

    boards = {}
    for name,(stock_type,listing_board) in ROSTERS.items():
        excluded = depositary_receipts if name=='kshare' else set()
        roster = rosters[name]
        missing = quotes[name].keys()-roster.keys()-excluded
        if len(missing)>10 or not missing<=halted:
            raise ValueError('Quoted stocks missing from the current listing and suspension records')
        recovered = {}
        for code in sorted(missing):
            url = QUERY+'commonQuery.do?'+urlencode(dict(sqlId=STOCK_LIST,isPagination='true',STOCK_CODE=code,
                CSRC_CODE='',REG_PROVINCE='',STOCK_TYPE=stock_type,COMPANY_STATUS='3',type='inParams',**pages(25,1)))
            record = request('terminated_'+code,url)
            rows = record['result']
            if record['sqlId']!=STOCK_LIST or record['pageHelp']['total']!=1 or len(rows)!=1:
                raise ValueError(f'Missing dated termination record: {code}')
            row = rows[0]
            if (row['A_STOCK_CODE']!=code or row['STOCK_TYPE']!=stock_type or row['LIST_BOARD']!=listing_board
                    or row['STATE_CODE']!='3' or not row['LIST_DATE']<=key<row['DELIST_DATE']):
                raise ValueError(f'Termination date does not cover the quoted session: {code}')
            roster[code] = row
            recovered[code] = row['DELIST_DATE']
        boards[name] = summarize_board(day, quotes[name], roster, halted, excluded=excluded)
        boards[name]['recoveredFromTerminatedList'] = recovered
    counts_by_move = Counter()
    for report in boards.values():
        counts_by_move.update(report['movement'])
    denom = sum(counts_by_move.values())
    if not denom:
        raise ValueError('No eligible stocks to calculate breadth')
    return dict(exchangeSnapshotAt=stamp.isoformat(),exchangeSecurityCounts=counts,
                excludedBShare=len(quotes['bshare']),boards=boards,movement=dict(counts_by_move),
                eligibleStocks=denom,advancingShare=str(Decimal(counts_by_move['up'])/denom))


def session_suspensions(key, request):
    records, total, page = [], None, 1
    while total is None or len(records)<total:
        url = QUERY+'commonSoaQuery.do?'+urlencode(dict(isPagination='true',sqlId=SUSPENSION,
            productCode='',keyWords='',startStopDate=key,endStopDate=key,**pages(25,page)))
        name = 'suspensions' if page==1 else f'suspensions_{page:02d}'
        response = request(name,url)
        pagination = response['pageHelp']
        incoming = pagination['total']
        if type(incoming) is not int or not 0<=incoming<=5000 or (total is not None and incoming!=total):
            raise ValueError('Suspension inventory changed during paging')
        total = incoming
        rows = response['result']
        page_count = (total+24)//25
        expected_counts = (page_count,) if total else (0,1)
        if (response.get('success') in (False,'false') or pagination['pageNo']!=page
                or pagination['pageSize']!=25 or pagination['pageCount'] not in expected_counts
                or len(rows)!=min(25,total-(page-1)*25)):
            raise ValueError('Stock suspension result is incomplete or rejected')
        records.extend(rows)
        page += 1
    if len({json.dumps(row,sort_keys=True) for row in records})!=total:
        raise ValueError('Duplicate stock suspension records across pages')
    return {row['productCode'] for row in records if (
        row['type']=='LXTP' and row['startStopDate']<=key and (not row['endStopDate'] or key<=row['endStopDate'])
    ) or (
        row['type']=='LSTP' and row.get('controlType')=='TR' and row.get('stopTime')=='WH'
        and row['startStopDate']==row['endStopDate']==key
    )}


def summarize_board(day, quotes, roster, halted, *, excluded):
    key = day.strftime('%Y%m%d')
    if not excluded <= quotes.keys():
        raise ValueError('Reviewed depositary receipt classification has changed')
    dated = {code:row for code,row in roster.items() if code not in excluded and row['LIST_DATE']<=key
             and (row['DELIST_DATE'] in ('','-') or key<row['DELIST_DATE'])}
    if quotes.keys()-excluded != dated.keys():
        raise ValueError('Stock quote and dated listed universe differ')
    movement = Counter(up=0,down=0,flat=0)
    first_day, zero_reference, suspended = [], [], []
    for code,row in dated.items():
        date.fromisoformat(row['LIST_DATE'])
        quote = quotes[code]
        close, reference, phase, volume, change = quote[5],quote[6],quote[10],quote[8],quote[11]
        if type(volume) is not int or volume<0:
            raise ValueError(f'Missing or invalid turnover quantity: {code}')
        closed_suspended = (phase.startswith('E010') and quote[9]==0 and
                            all(value==0 for value in quote[2:5]) and close==reference and change==0)
        if (phase.startswith('P') or closed_suspended) and volume==0 and code in halted:
            suspended.append(code)
        elif not phase.startswith('E') or phase.startswith('E0') or volume==0 or close<=0 or code in halted:
            raise ValueError(f'Trade status or suspension evidence conflicts: {code}')
        elif row['LIST_DATE']==key:
            first_day.append(code)
        elif reference<=0:
            zero_reference.append(code)
        elif close-reference!=change:
            raise ValueError(f'Published change does not reconcile: {code}')
        else:
            movement['up' if close>reference else 'down' if close<reference else 'flat'] += 1
    return dict(quoted=len(quotes),listedStocks=len(dated),movement=dict(movement),
                excluded=dict(depositaryReceipts=sorted(excluded),suspended=sorted(suspended),
                              firstListingDay=sorted(first_day),withoutPositiveReference=sorted(zero_reference)))


def payload(folder, name):
    raw = (folder/(name+'.body')).read_text(encoding='utf-8')
    if name == 'cdr_listing_notice':
        return raw
    return json.loads(raw.strip().removeprefix('(').removesuffix(')'),parse_float=Decimal)


def collect(day, output):
    started = datetime.now(timezone.utc)
    calendar = calendar_at(ROOT,started)
    if day>completed_date(started) or sessions_between(calendar.ranges,day,day)!=(day,):
        raise ValueError('Choose a completed, verified exchange session')
    output.mkdir(parents=True,exist_ok=False)
    policy = load_policy()
    save_transport(output,policy)
    create(output/'run.json',dict(day=str(day),startedAt=started.isoformat(),calendarSha256=calendar.digest))
    failure = None
    try:
        def capture(name,url):
            row=fetch(output,name,url,policy)
            row['receivedAt']=datetime.now(timezone.utc).isoformat()
            create(output/(name+'.receipt.json'),row)
            if row['status']!=200 or row.get('error'):
                raise ValueError(f'Source unavailable: {name}')
            return payload(output,name)
        query_day(day,capture)
    except (ValueError,KeyError,TypeError,ArithmeticError,OSError,IndexError) as error:
        failure=f'{type(error).__name__}: {error}'
    create(output/'result.json',dict(checkedAt=datetime.now(timezone.utc).isoformat(),failure=failure))
    seal(output)
    return replay(output)


def replay(folder, *, recheck_blocked=False):
    verify_bundle(folder)
    run, result = (read(folder/name) for name in ('run.json','result.json'))
    day,started,ready = date.fromisoformat(run['day']),instant(run['startedAt']),instant(result['checkedAt'])
    calendar = calendar_at(ROOT, started, pinned=run['calendarSha256'])
    if day>completed_date(started) or ready<started or sessions_between(calendar.ranges,day,day)!=(day,):
        raise ValueError('Run date or time does not match the verified calendar')
    visited = set()
    def recover(name,url):
        row = read(folder/(name+'.receipt.json'))
        if (row['url']!=url or row['final_url']!=url or row['status']!=200 or row['curl_exit'] or row.get('error')
                or row['metrics']['ssl_verify_result']!=0 or row['sha256']!=sha(folder/(name+'.body'))
                or not started<=instant(row['requested_at_utc'])<=instant(row['receivedAt'])<=ready):
            raise ValueError(f'Unverified source receipt: {name}')
        visited.add(name)
        return payload(folder,name)
    overview = dict(day=str(day),startedAt=run['startedAt'],checkedAt=result['checkedAt'],researchOnly=True)
    if result['failure'] is not None and not recheck_blocked:
        return dict(overview,status='blocked',breadth=None,failure=result['failure'])
    if recheck_blocked and result['failure'] is None:
        raise ValueError('Only a blocked collection can be rechecked')
    breadth = query_day(day,recover)
    if instant(breadth['exchangeSnapshotAt'])>ready:
        raise ValueError('Exchange snapshot clock is later than the receipt')
    if {p.name.removesuffix('.receipt.json') for p in folder.glob('*.receipt.json')}!=visited:
        raise ValueError('Unexpected source receipt inventory')
    if recheck_blocked:
        return dict(overview,status='rechecked_pilot',breadth=breadth,originalFailure=result['failure'],
                    recheckedAt=datetime.now(timezone.utc).isoformat())
    return dict(overview,status='verified_pilot',breadth=breadth)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    actions=parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--collect',type=date.fromisoformat)
    actions.add_argument('--replay',type=Path)
    actions.add_argument('--recheck-blocked',type=Path,
                         help='Independently recalculate complete saved evidence from a blocked collection')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if bool(args.collect)!=bool(args.output):
        parser.error('--output is required only for a new collection')
    if args.collect:
        result=collect(args.collect,args.output)
    else:
        result=replay(args.replay or args.recheck_blocked,recheck_blocked=args.recheck_blocked is not None)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    return 0 if result['status'] in ('verified_pilot','rechecked_pilot') else 1


if __name__=='__main__':
    raise SystemExit(main())
