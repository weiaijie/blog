"""Validate the two bond-ETF benchmark series without waiving the interim-report match."""
import argparse
import json
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
from statistics import stdev
from urllib.parse import parse_qs, urlsplit

from etf_research.publication import verify_bundle

HERE = Path(__file__).resolve().parent
OPEN = date(2025, 12, 31)
CLOSE = date(2026, 6, 30)
HUNDRED = Decimal(100)
ANNUAL_SESSIONS = 252
CALENDAR = 'data/snapshots/2026-11-04-calendar-08/calendar.json'
CALENDAR_SHA = '950a3bfe2bab7ad484abc03aa27207bc70a49a4a144f495899cf1bd2aa10c8c6'
NOTICES = 'reports/2026-12-11-etf-official-notices/full-findings.json'
INTERIM = 'reports/2026-12-11-etf-tracking-disclosures/disclosures.json'
FUNDS = {'511160': '931552', '511130': '950175'}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes(), parse_float=Decimal)


def expected_days(repo):
    calendar = repo/CALENDAR
    if digest(calendar) != CALENDAR_SHA:
        raise ValueError('Pinned calendar changed')
    closures = [(date.fromisoformat(year+'-'+start), date.fromisoformat(year+'-'+end))
                for year, ranges in read(calendar)['holiday_ranges'].items()
                for start, end in ranges]
    days = [OPEN+timedelta(days=offset) for offset in range((CLOSE-OPEN).days+1)]
    return [d for d in days if d.weekday()<5 and not any(lo<=d<=hi for lo,hi in closures)]


def response(folder, name):
    by_name = {entry['name']: entry for entry in read(folder/'requests.json')}
    receipt = by_name[name]
    path = folder/(name+'.body')
    if (receipt['status']!=200 or receipt['curl_exit']!=0 or receipt['url']!=receipt['final_url']
            or digest(path)!=receipt['sha256']):
        raise ValueError('Original response does not pass: '+name)
    return path, receipt


def read_series(rows, code, identity, timestamp, key, expected):
    day_values = [(date.fromisoformat(row[timestamp]), Decimal(row[key])) for row in rows]
    if (set(row[identity] for row in rows)!={code}
            or sorted(day for day, _ in day_values)!=expected
            or any(not value.is_finite() or value<=0 for _,value in day_values)):
        raise ValueError('Missing, duplicate, wrong-code or invalid daily evidence: '+code)
    return [value for _,value in sorted(day_values)]


def formatted(value, places='0.000001'):
    return str(value.quantize(Decimal(places), rounding=ROUND_HALF_UP))


def asset(repo, folder, documents, days, fund, index):
    units_path, nav_receipt = response(folder,'nav_'+fund)
    index_path, index_receipt = response(folder,'index_'+index)
    nav, points = read(units_path), read(index_path)
    args = {entry['name']:entry['value'] for entry in json.loads(parse_qs(urlsplit(nav_receipt['url']).query)['aoData'][0])}
    qp = parse_qs(urlsplit(index_receipt['url']).query)
    if (urlsplit(nav_receipt['url']).hostname!='eid.csrc.gov.cn'
            or urlsplit(index_receipt['url']).hostname!='www.csindex.com.cn'
            or (args['fundCode'],args['startDate'],args['endDate'],args['iDisplayStart']) != (fund,str(OPEN),str(CLOSE),0)
            or (nav['iTotalRecords'],nav['iTotalDisplayRecords'],len(days))!=(117,117,117)
            or points['code']!='200'
            or qp!={'indexCode':[index],'startDate':['20251231'],'endDate':['20260630']}):
        raise ValueError('Wrong request identity, horizon or count: '+fund)
    units = read_series(nav['aaData'], fund, 'code', 'valuationDate', 'shareNetValue', days)
    levels = read_series(points['data'], index, 'indexCode', 'tradeDate', 'close', days)
    events = read(repo/NOTICES)['securityEvidence'][fund]
    interim = read(repo/INTERIM)['funds'][fund]['interim2026']
    doc_path, doc_receipt = response(documents, 'interim_'+fund)
    if digest(doc_path)!=interim['sourceSha256'] or doc_receipt['url']!=interim['sourceUrl']:
        raise ValueError('Interim original does not match the public ledger')
    if (any(str(OPEN)<entry['exDate']<=str(CLOSE) for entry in events['dividends'])
            or events['prelistingConversion'] is None
            or events['prelistingConversion']['conversionDate']>str(OPEN)
            or (interim['periodStart'],interim['periodEnd'])!=('2026-01-01',str(CLOSE))):
        raise ValueError('Dividend, split or report date invalid')
    gain = (units[-1]/units[0]-1)*HUNDRED
    benchmark_gain = (levels[-1]/levels[0]-1)*HUNDRED
    expected_fund = Decimal(interim['netValueReturnPct'])
    expected_index = Decimal(interim['benchmarkReturnPct'])
    if Decimal(formatted(gain, '0.01'))!=expected_fund:
        raise ValueError('Official NAV endpoints differ from the interim report')
    source = dict(officialIndexSha256=index_receipt['sha256'],officialNavSha256=nav_receipt['sha256'],
                  indexRequestedAt=index_receipt['requested_at_utc'],navRequestedAt=nav_receipt['requested_at_utc'])
    if Decimal(formatted(benchmark_gain,'0.01'))!=expected_index:
        half = Decimal('0.005')
        lower = ((levels[-1]-half)/(levels[0]+half)-1)*HUNDRED
        upper = ((levels[-1]+half)/(levels[0]-half)-1)*HUNDRED
        return None, dict(status='benchmark_interim_rounding_mismatch', benchmarkCode=index,
                          anchor=str(OPEN),through=str(CLOSE),marks=len(days),returns=len(days)-1,
                          fundNavStart=str(units[0]),fundNavEnd=str(units[-1]),netValueReturnPct=formatted(gain),
                          publishedIndexStart=str(levels[0]),publishedIndexEnd=str(levels[-1]),
                          endpointsReturnPct=formatted(benchmark_gain),endpointsRoundedPct=formatted(benchmark_gain,'0.01'),
                          hypotheticalRoundingIntervalPct=[formatted(lower),formatted(upper)],
                          interimFundReturnPct=interim['netValueReturnPct'],interimBenchmarkReturnPct=interim['benchmarkReturnPct'],
                          interimSha256=interim['sourceSha256'],annualizedTrackingErrorPct=None,
                          returnsSource=source,dividends=[])
    spread = [((fund_last/fund_prev)-(index_last/index_prev))*HUNDRED
              for fund_prev,fund_last,index_prev,index_last in zip(units, units[1:], levels, levels[1:])]
    daily = stdev(spread)
    return dict(benchmarkCode=index,benchmark=interim['benchmark'],begin=str(days[1]),through=str(CLOSE),
                anchor=str(OPEN),marks=len(days),returns=len(spread),netValueReturnPct=formatted(gain),
                benchmarkReturnPct=formatted(benchmark_gain),differencePp=formatted(gain-benchmark_gain),
                dailyTrackingErrorPct=formatted(daily),
                annualizedTrackingErrorPct=formatted(daily*Decimal(ANNUAL_SESSIONS).sqrt()),
                matchedInterimDisclosure=True,interimFundReturnPct=interim['netValueReturnPct'],
                interimBenchmarkReturnPct=interim['benchmarkReturnPct'],interimSha256=interim['sourceSha256'],
                returnsSource=source,dividends=[]),None


def compute(repo, data, documents):
    for bundle in (data,documents):
        verify_bundle(bundle)
    days = expected_days(repo)
    if len(days)!=117 or days[0]!=OPEN or days[-1]!=CLOSE:
        raise ValueError('Calendar range not reproduced')
    results, blocked = {}, {}
    for fund,index in FUNDS.items():
        eligible, waiting = asset(repo,data,documents,days,fund,index)
        if eligible is None:
            blocked[fund] = waiting
        else:
            results[fund] = eligible
    return dict(schemaVersion=1,scope='retrospective_domestic_bond_interim_nav_tracking',calendarSha256=CALENDAR_SHA,
                interimLedgerSha256=digest(repo/INTERIM),noticeLedgerSha256=digest(repo/NOTICES),
                annualizationSessions=ANNUAL_SESSIONS,activeReturnStdev='sample',funds=results), blocked


if __name__ == '__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--project',type=Path,required=True)
    cli.add_argument('--data',type=Path,default=HERE/'data')
    cli.add_argument('--documents',type=Path,default=HERE/'verified-documents')
    cli.add_argument('--blocked',action='store_true')
    opts=cli.parse_args()
    result,blocked=compute(opts.project,opts.data,opts.documents)
    print(json.dumps(blocked if opts.blocked else result,ensure_ascii=False,indent=2))
