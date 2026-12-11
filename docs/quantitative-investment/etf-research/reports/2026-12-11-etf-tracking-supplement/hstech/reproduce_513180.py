"""Rebuild 513180's interim tracking estimate from official daily NAV, HSTECH and FX."""
import argparse
from bisect import bisect_right
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from statistics import stdev
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

from pypdf import PdfReader
from nav_fx_sources import tables

ANCHOR = date(2025, 12, 31)
LAST = date(2026, 6, 30)
FUND = '513180'
INDEX = '02083.00'
DAYS = 252
CALENDAR = 'data/snapshots/2026-11-04-calendar-08/calendar.json'
INTERIM = 'reports/2026-12-11-etf-tracking-disclosures/disclosures.json'
NOTICES = 'reports/2026-12-11-etf-official-notices/full-findings.json'
SEAL = '950a3bfe2bab7ad484abc03aa27207bc70a49a4a144f495899cf1bd2aa10c8c6'
DATE = re.compile(r'\d{4}-\d\d-\d\d')


def digest(body):
    return sha256(body).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def recorded(folder, name, *, temporary=False):
    receipt, = [r for r in read(folder/'requests.json') if r['name']==name]
    body = (folder/(name+'.body')).read_bytes()
    if temporary:
        response = (receipt['httpStatus'],receipt['url'],receipt['finalUrl'])
    else:
        response = (receipt['status'],receipt['url'],receipt['final_url'])
        if receipt['curl_exit']!=0:
            raise ValueError('Nonzero capture exit: '+name)
    if response[0]!=200 or response[1]!=response[2] or digest(body)!=receipt['sha256']:
        raise ValueError('Wrong response or digest: '+name)
    return body,receipt


def decode_table(body):
    return list(tables(body.decode('utf-8-sig')))


def every_day():
    return [ANCHOR+timedelta(days=x) for x in range((LAST-ANCHOR).days+1)]


def mainland(project):
    p = project/CALENDAR
    if digest(p.read_bytes())!=SEAL:
        raise ValueError('Pinned mainland calendar changed')
    holidays = [(date.fromisoformat(year+'-'+begin),date.fromisoformat(year+'-'+end))
                for year,ranges in read(p)['holiday_ranges'].items() for begin,end in ranges]
    return [d for d in every_day() if d.weekday()<5 and not any(a<=d<=b for a,b in holidays)]


def table_rows(items):
    return [x for x in items if x and DATE.fullmatch(x[0])]


def verified_nav(folder, days):
    nav, receipts, bodies = {}, [], []
    for page in range(1,7):
        body,receipt=recorded(folder,f'hk_nav{page}',temporary=True)
        url = urlsplit(receipt['url'])
        data = parse_qs(url.query)
        content = body.decode('utf-8-sig')
        if (url.hostname!='www.chinaamc.com.cn' or url.scheme!='https'
                or data.get('fundcode')!=[FUND] or data.get('beginDate')!=[str(ANCHOR)]
                or data.get('endDate')!=[str(LAST)] or data.get('pageIndex')!=[str(page)]
                or f"currentPage = '{page}'" not in content or "totalPage = '6'" not in content):
            raise ValueError('Wrong original NAV page')
        for row in table_rows(decode_table(body)):
            day,value=date.fromisoformat(row[0]),Decimal(row[1])
            if day in nav or not value.is_finite() or value<=0:
                raise ValueError('Duplicate or invalid NAV')
            nav[day]=value
        receipts.append(receipt)
        bodies.append(body)
    if sorted(nav)!=days:
        raise ValueError('Manager NAV does not match mainland schedule')
    return nav, receipts, digest(b''.join(bodies))


def hk_schedule(body):
    text = PdfReader(BytesIO(body)).pages[0].extract_text()
    if 'Hong Kong Securities Market Holiday Schedule for Year 2026' not in ' '.join(text.split()):
        raise ValueError('Wrong HKEX securities holiday circular')
    closed = set()
    for day in re.findall(r'\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+2026\b',text):
        closed.add(datetime.strptime(' '.join(day.split()),'%d %B %Y').date())
    if len(closed)!=14:
        raise ValueError('Incomplete HKEX holiday circular')
    return [d for d in every_day() if d.weekday()<5 and d not in closed],closed


def hsi_history(folder, hk_days, history_file):
    identity,_ = recorded(folder.parent/'public-index-catalog','values_hstech')
    series, = [x for x in json.loads(identity)['data'] if x['indexCode']==INDEX and x['indexType']=='PI']
    receipt, = [entry for entry in read(folder/'requests.json') if entry['name']=='history_02083_00']
    body = history_file.read_bytes()
    host=urlsplit(receipt['url'])
    if (host.hostname!='www.hsi.com.hk' or parse_qs(host.query)!=
            {'data':['valueHistoryPub'],'language':['en-hk'],'indexCodes':[INDEX]}):
        raise ValueError('Wrong Hang Seng Indexes history request')
    payload=json.loads(body)
    row,=payload['data']
    if str(payload['code'])!='0' or row['indexCode']!=series['indexCode']:
        raise ValueError('Wrong HSTECH price index')
    selected=[(date.fromisoformat(x['date']),Decimal(x['close']))
              for x in row['valueHistory'] if str(ANCHOR)<=x['date']<=str(LAST)]
    if sorted(d for d,_ in selected)!=hk_days or any(not v.is_finite() or v<=0 for _,v in selected):
        raise ValueError('Unexplained missing or repeated Hong Kong benchmark marks')
    levels = dict(selected)
    if semantic([[str(d),str(levels[d])] for d in hk_days])!='9c870c062e6b6fbedd9c4107834465c873679ee26861a7fda355d3b37017aeff':
        raise ValueError('The downloaded index window differs from the sealed level series')
    return levels,receipt


def official_fx(folder, days):
    body,r=recorded(folder,'safe_whole')
    x, p=recorded(folder,'pbc_hkd_history')
    lines=decode_table(body)
    header,=[xs for xs in lines if '美元' in xs and '港元' in xs]
    rates={date.fromisoformat(row[0]):Decimal(row[header.index('港元')])/100 for row in table_rows(lines)}
    nodes=[(date.fromisoformat(n.findtext('date')),Decimal(n.findtext('hlvalue')))
           for n in ElementTree.fromstring(x).findall('Temp') if n.findtext('typeid')=='4']
    official={d:v for d,v in nodes if ANCHOR<=d<=LAST}
    if sorted(rates)!=days or rates!=official:
        raise ValueError('SAFE and PBC HKD/CNY mid-rate or date mismatch')
    for day in (ANCHOR,LAST):
        cfets,_=recorded(folder,'cfets_'+day.strftime('%Y%m%d'))
        payload=json.loads(cfets)
        notice=payload['data']['vo']
        matches=re.findall(r'1港元对人民币([.0-9]+)元',notice['price'])
        if len(matches)!=1 or Decimal(matches[0])!=rates[day]:
            raise ValueError('CFETS date-locked endpoint mismatch')
    return rates,r,p


def body_page(body, page):
    return ''.join(PdfReader(BytesIO(body)).pages[page-1].extract_text().split())


def percentage(x):
    return str(x.quantize(Decimal('0.000001'),rounding=ROUND_HALF_UP))


def semantic(rows):
    return digest(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode())


def audit(project, raw, history_file):
    main=mainland(project)
    if len(main)!=117:
        raise ValueError('Expected 117 mainland valuation dates')
    nav,nav_receipts,nav_hash=verified_nav(raw/'nav',main)
    calendar,cal_receipt=recorded(raw/'calendar','hkex_securities_2026')
    hk,closed=hk_schedule(calendar)
    index,index_receipt=hsi_history(raw/'resolved-series-history',hk,history_file)
    fx,safe_receipt,pbc_receipt=official_fx(raw/'fx',main)
    prospectus,prospectus_receipt=recorded(raw/'resolved-series-history','manager_prospectus_20260529')
    if ('恒生科技指数收益率（使用估值汇率折算）' not in body_page(prospectus,26)
            or '估值日中国人民银行或其授权机构公布的人民币与主要货币的中间价' not in body_page(prospectus,83)):
        raise ValueError('Prospectus does not bind the benchmark and valuation FX')
    filing,interim_receipt=recorded(raw/'index-control','interim_513180')
    disclosed=read(project/INTERIM)['funds'][FUND]['interim2026']
    if interim_receipt['sha256']!=disclosed['sourceSha256'] or not all(
            k in body_page(filing,7) for k in ('过去六个月','-22.30%','-22.03%')):
        raise ValueError('Interim table outside the frozen report evidence')
    notices=read(project/NOTICES)['securityEvidence'][FUND]
    if notices['prelistingConversion'] is not None or any(str(ANCHOR)<r['exDate']<=str(LAST) for r in notices['dividends']):
        raise ValueError('Unaccounted in-period corporate action')
    adjusted, carries, matched = {}, {}, []
    for d in main:
        source = hk[bisect_right(hk,d)-1]
        if source!=d:
            if d not in closed:
                raise ValueError('Disallowed carry forward for an open HK market')
            carries[str(d)]=str(source)
        adjusted[d]=index[source]*fx[d]
        matched.append([str(d),str(nav[d]),str(source),str(index[source]),str(fx[d]),str(adjusted[d])])
    total,bench=[(s[LAST]/s[ANCHOR]-1)*100 for s in (nav,adjusted)]
    if [v.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP) for v in (total,bench)]!=[
            Decimal(disclosed['netValueReturnPct']),Decimal(disclosed['benchmarkReturnPct'])]:
        raise ValueError('Official returns do not match the interim report')
    daily=stdev(100*(nav[b]/nav[a]-adjusted[b]/adjusted[a]) for a,b in zip(main,main[1:]))
    result=dict(benchmarkCode='HSTECH',benchmark=disclosed['benchmark'],begin=str(main[1]),through=str(LAST),
                anchor=str(ANCHOR),marks=len(main),returns=len(main)-1,netValueReturnPct=percentage(total),
                benchmarkReturnPct=percentage(bench),differencePp=percentage(total-bench),
                dailyTrackingErrorPct=percentage(daily),annualizedTrackingErrorPct=percentage(daily*Decimal(DAYS).sqrt()),
                matchedInterimDisclosure=True,interimFundReturnPct=disclosed['netValueReturnPct'],
                interimBenchmarkReturnPct=disclosed['benchmarkReturnPct'],interimSha256=disclosed['sourceSha256'],
                returnsSource=dict(officialIndexSha256=index_receipt['sha256'],officialNavSha256=nav_hash,
                                   indexRequestedAt=index_receipt['requested_at_utc'],
                                   navRequestedAt=max(r['requestedAt'] for r in nav_receipts),
                                   navHashBasis='concatenation_of_six_original_response_bodies_ascending_page',
                                   alignedSeriesSha256=semantic(matched),
                                   indexPeriodSeriesSha256=semantic([[str(d),str(index[d])] for d in hk]),
                                   indexPublisherCode=INDEX,fxSafeSha256=safe_receipt['sha256'],fxPbcSha256=pbc_receipt['sha256'],
                                   hkCalendarSha256=cal_receipt['sha256'],prospectusSha256=prospectus_receipt['sha256']),
                dividends=[],hkClosingCarry=carries,nonValuationHkSessions=[str(d) for d in hk if d not in main],
                endpoints=dict(anchorNavCny=str(nav[ANCHOR]),finalNavCny=str(nav[LAST]),anchorPriceIndexHkd=str(index[ANCHOR]),
                               finalPriceIndexHkd=str(index[LAST]),anchorCnyPerHkd=str(fx[ANCHOR]),finalCnyPerHkd=str(fx[LAST])))
    return dict(schemaVersion=1,scope='retrospective_qdii_interim_nav_tracking',calendarSha256=SEAL,
                interimLedgerSha256=digest((project/INTERIM).read_bytes()),
                noticeLedgerSha256=digest((project/NOTICES).read_bytes()),annualizationSessions=DAYS,
                activeReturnStdev='sample',funds={FUND:result})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',type=Path,required=True)
    parser.add_argument('--raw-root',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--hsi-history',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(audit(args.project,args.raw_root,args.hsi_history),ensure_ascii=False,indent=2))
