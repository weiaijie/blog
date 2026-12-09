"""Replay the 22:40 clearing disclosure as a diagnostic using exact dated public inputs."""
import argparse
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import collect_policy_etf_day as funds
import collect_sse_research_day as market
from etf_share_flow import conversion_basis, estimate, number, read_sources, shares_for
from market_state_pilot import result
from observation_archive import open_attempt
from pack_observation_evidence import restore_receipt
from etf_research.admission import catalog_rows
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
SNAPSHOTS = PROJECT/'data/snapshots'
DAY, PRIOR = date(2026,12,9), date(2026,12,8)
TAG = DAY.strftime('%Y%m%d')
PACK = PROJECT/'reports/research-observation-publication/batches/20261209T142000661836Z-19e2a663/pack'
RECEIPT = 'reports/research-observation/archives/2026-12-09/20261209T114000Z-0ba8f883.json'
BASE_FUNDS = SNAPSHOTS/'20261209T103736Z-95db23a5-policy-etf-day'
LATE_FUNDS = SNAPSHOTS/'20261209T140001Z-56ea669b-policy-etf-day'
LATE_MARKET = SNAPSHOTS/'20261209T140001Z-a1ad2885-sse-research-day'
SHARES = SNAPSHOTS/'20261209T144001Z-sse-shares-margin-workbook-dec09'
MARKET = SNAPSHOTS/'20261209T144001Z-6168b868-sse-research-day'
EXPECTED = {
    SHARES: '75a193018f15796690b9178da13772aab5ea1e7aab2d0bcac376dba6b7b88407',
    MARKET: '7d2e199cbb2ab765499abac8d9825d28e506d9e2ecb53e4e183d980cbe4bd6bf',
    PACK: '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08',
}
XLS = 'https://www.sse.com.cn/market/dealingdata/overview/margin/a/rzrqjygk'+TAG+'.xls'


def records(folder):
    return {row['name']:row for row in read(folder/'requests.json')}


def request(row):
    fields = ('url','requested_at_utc','receivedAt','status','curl_exit','sha256')
    return {key:row[key] for key in fields}


def clearing():
    verify_bundle(SHARES)
    saved = read(SHARES/'result.json')
    rows = records(SHARES)
    today, yesterday = 'shares_'+TAG, 'shares_'+PRIOR.strftime('%Y%m%d')
    workbook = 'margin_overview_'+TAG
    if set(rows)!={today,yesterday,workbook} or saved['day']!=str(DAY) or saved['forwardEligible'] is not False:
        raise ValueError('Unexpected diagnostic request inventory')
    for name,row in rows.items():
        if (row['sha256']!=sha(SHARES/(name+'.body')) or row['url']!=row['final_url']
                or row['metrics']['ssl_verify_result']!=0
                or not instant(saved['startedAt']) <= instant(row['requested_at_utc'])
                       <= instant(row['receivedAt']) <= instant(saved['checkedAt'])):
            raise ValueError('Clearing response or timestamp is outside the sealed diagnostic')
    quantities = {}
    for trading_day,key in ((DAY,today),(PRIOR,yesterday)):
        _,units,count = shares_for(trading_day,rows,SHARES)
        recorded = saved['checks'][key]
        if (not funds.usable(rows[key]) or set(units)!=set(funds.SYMBOLS) or not count
                or recorded['totalRows']!=count or recorded['shares']!={code:str(value) for code,value in units.items()}):
            raise ValueError('Both ETFs require the exact dated clearing table')
        quantities[trading_day] = dict(units=units, totalRows=count, request=request(rows[key]))
    row = rows[workbook]
    if row['url']!=XLS or row['status']!=404 or row['curl_exit']!=0:
        raise ValueError('Expected the original unavailable same-day workbook response')
    return saved['checkedAt'], quantities, request(row)


def market_diagnostic():
    current, previous = market.verify(MARKET), market.verify(LATE_MARKET)
    rows, previous_rows = records(MARKET), records(LATE_MARKET)
    turnover = 'market_'+TAG
    names = ('margin','detail_'+TAG+'_1',turnover)
    if ((current['date'],current['previousDate'])!=(str(DAY),str(PRIOR))
            or set(rows)!=set(names) or any(not funds.usable(rows[key]) for key in names)
            or current['margin'] is not None or previous['margin'] is not None
            or current['turnoverCny']!=previous['turnoverCny']
            or any(rows[key]['sha256']!=previous_rows[key]['sha256'] for key in names)):
        raise ValueError('22:40 market proof differs from the verified 22:00 disclosure state')
    summary = result(MARKET,'margin','RZRQ_HZ_INFO')
    detail = result(MARKET,'detail_'+TAG+'_1','RZRQ_MX_INFO')
    days = [row['opDate'] for row in summary['result']]
    if days != [PRIOR.strftime('%Y%m%d')] or detail['pageHelp']['total']!=0 or detail['result']:
        raise ValueError('Expected the previous-day margin row and zero dated detail rows')
    return dict(checkedAt=current['checkedAt'], turnoverCny=current['turnoverCny'],
                sameBytesAs2200=True, marginSummaryValuationDates=days, marginDetailRows=0,
                financingBuyShare=None, requests={name:request(row) for name,row in rows.items()})


def nav_and_action_evidence():
    baseline = {row['symbol']:row for row in funds.verify(BASE_FUNDS)['etf']}
    late = funds.verify(LATE_FUNDS)
    late_rows = records(LATE_FUNDS)
    _, shares_before, count_before = shares_for(DAY,late_rows,LATE_FUNDS)
    if shares_before or count_before!=0 or late['date']!=str(DAY) or late['previousDate']!=str(PRIOR):
        raise ValueError('Expected a same-day empty clearing table at 22:00')
    with TemporaryDirectory(prefix='etf-clearing-proof-') as temp:
        ledger = Path(temp)/'ledger'
        restore_receipt(PACK,RECEIPT,ledger)
        receipt = read(ledger/RECEIPT)
        folder = ledger/receipt['attempt']
        source = open_attempt(ledger,PACK/'archive',folder,read(ledger/'config/research_observation.json'))
        if source is None or receipt['phase']!='partial' or receipt['forwardEligible'] is not False:
            raise ValueError('Expected the original partial 19:40 archive')
        official_folder = source['policyFolder']
        first = {row['symbol']:row for row in source['policyEtf']['etf']}
        last = {row['symbol']:row for row in late['etf']}
        evening_rows = records(official_folder)
        pinned_basis = read_sources()
        nav = {}
        for symbol, selected, source_rows, key in (
                ('510300',first,evening_rows,'nav_510300'),
                ('511010',last,late_rows,'nav_511010_20261210')):
            source_row = selected[symbol]
            prior_key = key if symbol=='510300' else 'nav_511010_20261209'
            if (source_row['date']!=str(DAY) or source_row['previousDate']!=str(PRIOR)
                    or source_row['previousUnitNav'] is None or source_row['unitNav'] is None
                    or baseline[symbol]['previousDate']!=str(PRIOR)
                    or baseline[symbol]['previousUnitNav']!=source_row['previousUnitNav']
                    or not all(funds.usable(source_rows[name]) for name in (key,prior_key))):
                raise ValueError('The same and prior trading-day NAV could not be tied to its manager')
            key_catalog = 'catalog_'+symbol
            left = catalog_rows(read(official_folder/(key_catalog+'.body')),symbol)
            right = catalog_rows(read(LATE_FUNDS/(key_catalog+'.body')),symbol)
            same_known_basis = (left==right and funds.usable(late_rows[key_catalog])
                                and conversion_basis(symbol,PRIOR,DAY,
                                                     {**pinned_basis,key_catalog:late_rows[key_catalog]},
                                                     snapshot=LATE_FUNDS))
            nav[symbol] = dict(previousValuationDate=str(PRIOR), valuationDate=str(DAY),
                               previousUnitNav=source_row['previousUnitNav'], unitNav=source_row['unitNav'],
                               request=request(source_rows[key]), previousNavRequest=request(source_rows[prior_key]),
                               catalogRequest=request(late_rows[key_catalog]),
                               catalogsMatch=left==right, knownConversionAndCurrencyVerified=same_known_basis)
        return nav, source['readyAt'], late['checkedAt'], request(late_rows['shares_'+TAG])


def reproduce(as_of=None):
    for folder,digest in EXPECTED.items():
        if sha(folder/'manifest.json')!=digest:
            raise ValueError('Capture or public batch manifest differs from original bytes')
    if instant(read(PACK/'index.json')['asOf']) >= instant(read(SHARES/'result.json')['startedAt']):
        raise ValueError('This diagnostic must follow the formal night evidence cutoff')
    clearing_at, quantities, workbook = clearing()
    market_proof = market_diagnostic()
    nav, formal_ready, late_ready, zeros = nav_and_action_evidence()
    evidence_ready = max(instant(value) for value in (clearing_at,formal_ready,late_ready))
    check_at = datetime.now(timezone.utc) if as_of is None else as_of
    if check_at > datetime.now(timezone.utc):
        raise ValueError('Diagnostic reporting time is in the future')
    comparison = {}
    for symbol, fund in nav.items():
        before, after = (quantities[day]['units'][symbol] for day in (PRIOR,DAY))
        ready = check_at>=evidence_ready and fund['knownConversionAndCurrencyVerified']
        if ready:
            flow, intensity = estimate((before,Decimal(fund['previousUnitNav'])),
                                       (after,Decimal(fund['unitNav'])),comparable=True,adjacent=True)
        else:
            flow = intensity = None
        comparison[symbol] = dict(**fund,previousShares=number(before),totalShares=number(after),
                                  shareChange=number(after-before),estimatedNetSubscriptionCny=number(flow),
                                  relativeIntensity=number(intensity))
    return dict(schemaVersion=1, day=str(DAY), previousDay=str(PRIOR), asOf=check_at.isoformat(),
                evidenceReadyAt=evidence_ready.isoformat(), forwardEligible=False, researchOnly=True,
                formalNightCutoff=read(PACK/'index.json')['asOf'], receipt=RECEIPT,
                formalReceiptSha256=sha(PACK/'receipts'/RECEIPT), formalReadyAt=formal_ready,
                originalManifests={path.relative_to(PROJECT).as_posix():digest for path,digest in EXPECTED.items()},
                priorNavCheckManifestSha256=sha(BASE_FUNDS/'manifest.json'),
                comparisonManifestSha256=sha(LATE_FUNDS/'manifest.json'),
                priorEmptyClearingRequest=zeros, clearingCheckedAt=clearing_at,
                previousClearing={key:val for key,val in quantities[PRIOR].items() if key!='units'},
                currentClearing={key:val for key,val in quantities[DAY].items() if key!='units'},
                etf=comparison, marginWorkbook=workbook, market=market_proof)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', type=instant)
    args = parser.parse_args()
    saved = REPORT/'verification.json'
    expected = read(saved) if saved.is_file() and args.as_of is None else None
    proof = reproduce(instant(expected['asOf']) if expected is not None else args.as_of)
    if expected is not None and proof!=expected:
        raise ValueError('Verified late clearing report differs from the replay')
    print(json.dumps(proof,ensure_ascii=False,allow_nan=False,indent=2))
