'''Reproduce the dated official ETF and financing follow-up from the sealed scratch archive.'''

from argparse import ArgumentParser
from datetime import date, datetime
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from collect_sse_research_day import verify as verify_market
from etf_expansion_close_notices import catalog_check
from etf_research.publication import verify_bundle
from etf_share_flow import shares_for, huatai_nav, guotai_nav

DAY = date(2026, 12, 11)
PREVIOUS = date(2026, 12, 10)
NEXT = date(2026, 12, 14)
CODES = ('510300', '511010', '513500', '159920', '513100', '513180')
CLOCK_FIELDS = ('reportSendDate', 'importDatetime', 'uploadDate', 'uploadDatetime')
MARKET_DIR = '20261211T151735Z-ed2dc0f9-sse-research-day'
KNOWN_NOTICE_NAMES = {
    '513500': {'513500_20261211_5X6V.pdf', '513500_20261211_FB6F.pdf'},
    '513100': {'513100_20261211_5ZIM.pdf', '513100_20261211_MYS9.pdf'},
}


def requires(valid, message):
    if not valid:
        raise ValueError(message)


class Batch:
    def __init__(self, folder):
        self.folder = folder
        verify_bundle(folder)
        records = json.loads((folder / 'requests.json').read_bytes())
        self.records = {record['name']: record for record in records}
        requires(len(self.records) == len(records), 'Duplicate capture record')
        for name, record in self.records.items():
            body = self.body(name)
            seen = record.get('receivedAtUtc', record.get('receivedAt'))
            requires(len(body) == record['bytes'] and sha256(body).hexdigest() == record['sha256'],
                     'Capture hash differs for ' + name)
            requires(datetime.fromisoformat(seen) >= datetime.fromisoformat(record['requested_at_utc']),
                     'Capture time differs for ' + name)

    def body(self, name):
        return (self.folder / (name + '.body')).read_bytes()

    def valid(self, name):
        row = self.records[name]
        return (row['status'] == 200 and row['curl_exit'] == 0 and not row.get('error')
                and row['final_url'] == row['url'] and row['metrics']['ssl_verify_result'] == 0)

    def payload(self, name):
        requires(self.valid(name), 'Expected valid transport for ' + name)
        return json.loads(self.body(name))

    def receipt(self, name):
        record = self.records[name]
        return dict(name=name, requestedAt=record['requested_at_utc'],
                    receivedAt=record.get('receivedAtUtc', record.get('receivedAt')),
                    url=record['url'], status=record['status'], sha256=record['sha256'])


def official_nav(batch):
    rows = {}
    for name in batch.records:
        if not name.startswith('eid_'):
            continue
        _, code, start = name.split('_')
        url = urlsplit(batch.records[name]['url'])
        query = {r['name']: r['value'] for r in json.loads(parse_qs(url.query)['aoData'][0])}
        requires(url.hostname == 'eid.csrc.gov.cn' and
                 (query['fundCode'], query['startDate'], query['endDate']) ==
                 (code, f'2026-12-{start}', str(DAY)), 'Incorrect regulator query')
        response = batch.payload(name)
        data = response['aaData']
        requires(response['iTotalRecords'] == response['iTotalDisplayRecords'] == len(data),
                 'Incomplete regulator response')
        for row in data:
            valuation = row['valuationDate']
            requires(row['code'] == code and query['startDate'] <= valuation <= query['endDate'], 'NAV identity differs')
            requires(not any(row[key] for key in CLOCK_FIELDS) and row['uploadInfoDetail']['createTime'] is None,
                     'Unexpected official timing field')
            requires(D(row['shareNetValue']) > 0, 'Invalid unit NAV')
        key = '2026-12-' + start
        rows.setdefault(code, {})[key] = dict(
            rows=[dict(date=row['valuationDate'], navCny=row['shareNetValue']) for row in data],
            source=batch.receipt(name))
    return rows


def clearing(batch):
    results = {}
    for day in (PREVIOUS, DAY):
        name = 'shares_' + day.strftime('%Y%m%d')
        expected = batch.payload(name)
        _, _, count = shares_for(day, batch.records, batch.folder)
        units = {row['SEC_CODE']: D(row['TOT_VOL'])*10_000 for row in expected['result'] if row['SEC_CODE'] in CODES}
        requires(set(units) == set(CODES) - {'159920'} and all(v > 0 and v == v.to_integral_value() for v in units.values()),
                 'Shanghai clearing shares differ')
        results[day] = dict(count=count, shares=units, source=batch.receipt(name))
    return results


def provisional_szse(batch):
    def table(name, start, stop):
        payload, = batch.payload(name)
        rows, meta = payload['data'], payload['metadata']
        scope = {r['name']:r['defaultValue'] for r in meta['conditions']}
        requires(meta['catalogid'] == 'scsj_fund_jjgm' and meta['pagecount'] == meta['pageno'] == 1
                 and len(rows) == meta['recordcount'] and scope['jjlb'] == 'ETF'
                 and scope['txtDm'] == '159920' and scope['txtStart'] == str(start) and scope['txtEnd'] == str(stop)
                 and '万份' in meta['cols']['current_size'] and 'T+1日早间' in meta['footer'],
                 'Shenzhen scale definition or query differs')
        values = {date.fromisoformat(row['size_date']):D(row['current_size'].replace(',', ''))*10_000 for row in rows
                  if row['fund_code'].strip() == '159920'}
        requires(len(values) == len(rows) and all(start<=d<=stop and v>0 and v==v.to_integral_value() for d,v in values.items()),
                 'Shenzhen size row differs')
        return values
    previous = table('szse_prev', PREVIOUS, PREVIOUS)
    evening = table('szse_current', DAY, DAY)
    require_both = table('szse_both', PREVIOUS, DAY)
    requires(previous | evening == require_both,'%s narrow and wide size data disagree' % '159920')
    return dict(code='159920', priorShares=previous[PREVIOUS], provisionalShares=evening[DAY],
                provisionalChangeShares=evening[DAY]-previous[PREVIOUS], currentClearedShares=None,
                sources=[batch.receipt(name) for name in ('szse_prev','szse_current','szse_both')])


def notices(batch):
    results = {}
    for code in CODES:
        name = 'catalog_' + code
        requires(batch.valid(name), 'Unverified official catalog')
        row = batch.records[name]
        request = dict(row, effective_url=row['final_url'], post=row.get('request_body'))
        checked = catalog_check(request, batch.body(name), code, DAY, NEXT)
        docs = {Path(doc['url']).name for doc in checked['rows']}
        requires(docs == KNOWN_NOTICE_NAMES.get(code,set()) and all(doc['date']==str(DAY) for doc in checked['rows']),
                 'New or changed announcement requires full-text review')
        results[code] = dict(checked, source=batch.receipt(name))
    return results


def pcf(batch,name):
    requires(batch.valid(name),'PCF unavailable')
    root = ET.fromstring(batch.body(name))
    fields = {k:root.findtext(k) for k in ('FundInstrumentID','TradingDay','PreTradingDay','NAV','NAVperCU',
                                            'CreationRedemptionUnit','CreationRedemptionSwitch','CreationLimit',
                                            'CreationLimitPerAcct','RedemptionLimit')}
    raw_nav, basket = D(fields['NAV']), D(fields['NAVperCU']) / D(fields['CreationRedemptionUnit'])
    requires(abs(raw_nav-basket)<=D('0.0005'),'PCF NAV and creation basket disagree')
    return dict(fields,basketNavCnyPerShare=basket,source=batch.receipt(name))


def reconcile(root):
    first, second = (Batch(root / part) for part in ('first','second'))
    failure = Batch(root/'szse')
    market_records = Batch(root/MARKET_DIR)
    market = verify_market(root/MARKET_DIR)
    requires(market['margin'] is None and market['turnoverCny']=='859378000000.00',
             'Unexpected change in market or margin evidence')
    margin_days = [r['opDate'] for r in market_records.payload('margin')['result']]
    detail_count = market_records.payload('detail_20261211_1')['pageHelp']['total']
    requires(margin_days==['20261210'] and detail_count==0,'Target-day margin needs a separate review')

    current_nav = official_nav(first)
    hua_values = huatai_nav((PREVIOUS,DAY),first.records,first.folder)
    gt_value,_ = guotai_nav(DAY,NEXT,first.records,first.folder)
    gt_511010 = pcf(first,'nav_511010_20261214')
    gt_513100 = pcf(first,'guotai_pcf_513100_14')
    requires((gt_511010['FundInstrumentID'],gt_511010['TradingDay'],gt_511010['PreTradingDay'],gt_511010['CreationRedemptionSwitch'])
             ==('511010','20261214','20261211','1'),'Invalid 511010 next-day PCF identity')
    requires((gt_513100['FundInstrumentID'],gt_513100['TradingDay'],gt_513100['PreTradingDay'],gt_513100['CreationRedemptionSwitch'])
             ==('513100','20261214','20261210','3'),'Invalid 513100 next-day PCF identity')
    unit_nav = {code:out[str(DAY)]['rows'] for code,out in current_nav.items()}
    requires(D(unit_nav['510300'][0]['navCny'])==hua_values[DAY][0]==D('4.0640') and
             D(unit_nav['511010'][0]['navCny'])==gt_value==D('141.926') and
             D(unit_nav['159920'][0]['navCny'])==D('1.3127') and D(unit_nav['513180'][0]['navCny'])==D('0.4454'),
             'Manager or previous official corroboration changed')
    bosera = first.payload('bosera_nav_513500')
    requires(bosera['retCode']=='0' and bosera['data']['resultList']==[{'20261210':'2.2338'}], 'Bosera NAV scope differs')
    for code,value in [('513500','2.2338'),('513100','1.7352')]:
        requires(not unit_nav[code] and current_nav[code][str(PREVIOUS)]['rows']==[{'date':str(PREVIOUS),'navCny':value}],
                 'New US same-date NAV requires fresh reconciliation')
    exchange_pcf = {}
    state_names = {'1':'申购和赎回皆允许','3':'仅允许赎回'}
    for code in ('511010','513500','513100','513180'):
        row = pcf(second,'sse_pcf_'+code)
        info, = second.payload('sse_pcf_info_'+code)['result']
        requires(row['FundInstrumentID']==code==info['TRADE_CODE'] and row['TradingDay']=='20261211'
                 and state_names[row['CreationRedemptionSwitch']]==info['CREATION_REDEMPTION']
                 and D(row['NAV'])==D(info['NAV'].replace('￥','')),
                 'Latest exchange PCF and bulletin disagree')
        exchange_pcf[code] = dict(row,displayedStatus=info['CREATION_REDEMPTION'],
                                  bulletinSource=second.receipt('sse_pcf_info_'+code))
    requires(second.records['szse_hsi_14']['status']==404,'New SZSE PCF requires review')

    sizes = clearing(first)
    checks = notices(first)
    mainland = {}
    for code in ('510300','511010'):
        q0,q1 = sizes[PREVIOUS]['shares'][code],sizes[DAY]['shares'][code]
        nav = D(unit_nav[code][0]['navCny'])
        primary = 'nav_510300' if code=='510300' else 'nav_511010_20261214'
        positive_at = max(first.receipt(primary)['receivedAt'],sizes[DAY]['source']['receivedAt'])
        corroborated_at = max(positive_at,current_nav[code][str(DAY)]['source']['receivedAt'])
        mainland[code] = dict(previousShares=q0,shares=q1,changeShares=q1-q0,unitNavCny=nav,
                              estimatedNetSubscriptionCny=(q1-q0)*nav, publishedAt=None,
                              positiveInputsReceivedBy=positive_at, regulatorCrossCheckReceivedBy=corroborated_at,
                              fundManagerSource=first.receipt(primary),
                              scope='isolated later evidence; no update to the scheduled training ledger')
    ratios = {}
    for code,close,nav in [('159920',D('1.305'),D('1.3127')),('513180',D('0.442'),D('0.4454'))]:
        ratios[code]=dict(closeCny=close,navCny=nav,priceGapCny=close-nav,
                          priceGapPct=f'{(close/nav-1)*100:.6f}',navKnownAtClose=None,
                          officialClosingPriceSource='2026-12-11 pinned official close readiness: prior verified report')
    receipts = [row['receivedAt'] for row in (first.receipt(k) for k in first.records)]
    receipts += [second.receipt(k)['receivedAt'] for k in second.records]
    receipts.append(market['checkedAt'])
    receipts += [failure.receipt(k)['receivedAt'] for k in failure.records]
    return dict(schemaVersion=1,valuationDate=str(DAY),researchOnly=True,changesOfficialLedger=False,
                evidenceReceivedThrough=max(receipts),independentNextRegistrationDueAt='2026-12-12T08:15:00+08:00',
                independentRegistrationEvidence=None,nextShenzhenFinalShareCount=None,
                clearing={str(key):value for key,value in sizes.items()},domesticEstimates=mainland,
                szseScale=provisional_szse(second),
                szseInitialFailures=[failure.receipt(name) for name in ('prev','current','both')],
                navFromRegulator=current_nav,boseraSameDateNav=None,nasdaqSameDateNav=None,
                hongKongSameValuationCloseGap=ratios,nextManagerPCFs={'511010':gt_511010,'513100':gt_513100},
                latestExchangePCFs=exchange_pcf,hangSengMondayPcf=second.receipt('szse_hsi_14'),
                officialNotices=checks, margin=dict(report=market, summaryRows=margin_days,targetDetailRows=detail_count,
                   sources=[market_records.receipt(k) for k in market_records.records]))


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('--archive',type=Path,default=Path(__file__).with_name('evidence.zip'))
    args = parser.parse_args()
    with TemporaryDirectory(prefix='verify-etf-dec11-followup-') as folder:
        destination=Path(folder)
        with ZipFile(args.archive) as archive:
            members=archive.namelist()
            require_roots={'first','second','szse',MARKET_DIR}
            for name in members:
                path=Path(name)
                requires(not path.is_absolute() and '..' not in path.parts and len(path.parts)==2
                         and path.parts[0] in require_roots,'Unexpected archive member')
            requires(len(set(members))==len(members),'Duplicate archive entry')
            archive.extractall(destination)
        print(json.dumps(reconcile(destination),ensure_ascii=False,indent=2,default=str))
