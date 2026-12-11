"""Reproduce a dated cross-border NAV and reference-rate audit without inferring release times."""
import argparse
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import re
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from pypdf import PdfReader

from etf_expansion_prices import ROOT, audit_prices
from etf_research.exchange_calendar import VisibleText
from etf_research.publication import create, read as read_json, sha, verify_bundle
from nav_fx_sources import checked, read, tables

DAY = date(2026, 12, 10)
PRIOR = date(2026, 12, 9)
TZ = ZoneInfo('Asia/Shanghai')
SEALS = {
    '20261211T073616Z-expansion-cross-border':
        'f69c381b1d957910530b792cae9bba694c7748aedbf1421e02b118e4a1346f81',
    '20261211T073839Z-expansion-cross-border-followup':
        '7902599c375165076c8d9574ea8835b56e313d116b0e0e2a09665548d07791e2',
    '20261211T073911Z-expansion-nav-time-proofs':
        '83873f00f72f74eaea979ad6fb2712e63c0b8e58673c06bc4dd6c190b8d8972b',
    '20261211T074003Z-expansion-valuation-rules':
        '488a004cce7a876ceb945e417ecd4c9d0ebffd05aa47afbf685c639bec3d6c92',
    '20261211T074040Z-expansion-prospectus-pcf':
        '63b7eb219dac53ceaf5247ae81414095627833831f57f534a9d22e6c9cdcc622',
}
CAMC = ('https://www.chinaamc.com.cn/product/fundLishijingzhi.do?fundcode=513180'
        '&beginDate=2026-12-08&endDate=2026-12-10&pageIndex=1&pageSize=1000')
SAFE = 'https://www.safe.gov.cn/AppStructured/hlw/RMBQuery.do?startDate=2026-12-10&endDate=2026-12-10&queryYN=true'
CFETS = 'https://www.chinamoney.com.cn/r/cms/www/chinamoney/data/fx/'
PCF = 'https://m.gtfund.com/cochin/etf/download/513100/'
SSE = 'https://www.sse.com.cn/disclosure/fund/announcement/c/new/'


def sources(root):
    records, failed = {}, []
    for name, digest in SEALS.items():
        folder = root / 'data/snapshots' / name
        if sha(folder / 'manifest.json') != digest:
            raise ValueError('Cross-border snapshot seal changed')
        verify_bundle(folder)
        for meta in read_json(folder / 'requests.json'):
            key = meta['name']
            if key in records or not re.fullmatch('[a-z0-9_]+', key):
                raise ValueError('Unexpected or duplicate cross-border response')
            path = folder / (key + '.body')
            if sha(path) != meta['sha256'] or path.stat().st_size != meta['bytes']:
                raise ValueError('Cross-border response identity changed')
            records[key] = meta, path.read_bytes()
            if meta['status'] != 200 or meta['exit_code'] or meta['effective_url'] != meta['url']:
                failed.append(dict(snapshot=name, request=key, status=meta['status'], exitCode=meta['exit_code']))
    return records, failed


def vendor_nav(records, code):
    text = read(records, 'vendor_' + code, 'https://fund.eastmoney.com/pingzhongdata/' + code + '.js')
    if not re.search(r'var fS_code\s*=\s*"' + code + '"', text):
        raise ValueError('Wrong unit NAV series')
    values = json.loads(re.search(r'var Data_netWorthTrend\s*=\s*(\[.*?\]);', text)[1], parse_float=Decimal)
    dates = [datetime.fromtimestamp(item['x'] / 1000, TZ).date() for item in values]
    if dates != sorted(set(dates)):
        raise ValueError('Invalid valuation chronology')
    return {day: Decimal(item['y']) for day, item in zip(dates, values, strict=True) if day <= DAY}


def manager_pcf(records, stamp, reference):
    text = read(records, f'gt_pcf_{stamp:%Y%m%d}', PCF + f'{stamp:%Y%m%d}')
    pcf = ElementTree.fromstring(text)
    if (pcf.tag != 'SSEPortfolioCompositionFile' or pcf.findtext('FundInstrumentID') != '513100'
            or pcf.findtext('TradingDay') != f'{stamp:%Y%m%d}'
            or pcf.findtext('PreTradingDay') != f'{reference:%Y%m%d}'):
        raise ValueError('PCF instrument or reference date differs')
    nav = Decimal(pcf.findtext('NAV'))
    cu_nav = Decimal(pcf.findtext('NAVperCU')) / Decimal(pcf.findtext('CreationRedemptionUnit'))
    if nav <= 0 or nav != cu_nav.quantize(Decimal('.0001'), rounding=ROUND_HALF_UP):
        raise ValueError('PCF unit NAV differs from creation-unit NAV')
    return nav


def verify_pdf(records, key, url, conditions):
    from io import BytesIO

    meta, blob = records[key]
    if (meta['url'] != url or meta['effective_url'] != url or meta['status'] != 200
            or meta['exit_code'] or not blob.startswith(b'%PDF-')):
        raise ValueError('Unusable official document')
    document = PdfReader(BytesIO(blob))
    for page, phrase in conditions:
        if phrase not in ''.join(document.pages[page - 1].extract_text().split()):
            raise ValueError('Official document wording or version changed')


def reference_fx(records):
    html = list(tables(read(records, 'safe', SAFE)))
    header, = [row for row in html if '美元' in row and '港元' in row]
    row, = [row for row in html if row and row[0] == str(DAY)]
    notice = json.loads(read(records, 'cfets_fix_20261210', CFETS + 'ccpr-notice2026-12-10.json'))
    entry = notice['data']['vo']
    if entry['showDateForCn'] != '2026年12月10日' or notice['head']['rep_code'] != '200':
        raise ValueError('Wrong CFETS dated notice')
    rates = {}
    for currency, label, typeid in [('USD', '美元', '1'), ('HKD', '港元', '4')]:
        safe = Decimal(row[header.index(label)]) / 100
        xml = ElementTree.fromstring(read(records, 'pbc_' + currency.lower(),
                                         f'https://wzdt.pbc.gov.cn/huilv/flex-xml/flex_xml_{typeid}.xml'))
        node, = [node for node in xml.findall('Temp') if node.findtext('date') == str(DAY)]
        if node.findtext('typeid') != typeid:
            raise ValueError('Wrong PBC FX currency')
        official = Decimal(node.findtext('hlvalue'))
        cfets = Decimal(re.search(fr'1{label}对人民币([0-9.]+)元', entry['price'])[1])
        rate, status = checked(safe, [official, cfets])
        if status != 'matched':
            raise ValueError('Official mid-rate channels disagree')
        rates[currency] = str(rate)

    mechanism = VisibleText()
    mechanism.feed(read(records, 'cfets_daily', 'https://www.chinamoney.com.cn/chinese/bkccpr/index.html?tab=2'))
    text = ''.join(mechanism.text)
    if ('当日人民币对美元汇率中间价与上午9时国际外汇市场港元对美元汇率套算确定' not in text
            or '每日银行间外汇市场开盘前向外汇市场做市商询价' not in text):
        raise ValueError('CFETS rate mechanism text differs')
    live = json.loads(read(records, 'cfets_live_fix', CFETS + 'ccpr.json'))
    if live['data']['lastDate'] != '2026-12-11 9:15':
        raise ValueError('Unexpected publication-clock example')
    return dict(valuationDay=str(DAY), cnyPerCurrency=rates, nominalFixingTimeShanghai='09:15',
                datedPublicationTimeShanghai=None, hkdUsdCrossReferenceTimeShanghai='09:00',
                usdInputs='pre_open_market_maker_quotes', ratesAtDomesticClose=None,
                engineResponseTimestampUtc=datetime.fromtimestamp(notice['head']['ts'] / 1000,
                                                                  ZoneInfo('UTC')).isoformat())


def audit(root=ROOT):
    records, failed = sources(root)
    bars, _, price_evidence = audit_prices(root)
    camc_source = read(records, 'camc_history', CAMC)
    if not re.search(r'name="fundcode"\s+value="513180"', camc_source):
        raise ValueError('Wrong ChinaAMC history fund')
    nav_rows = [row for row in tables(camc_source) if row and row[0] == str(DAY)]
    if len(nav_rows) != 1:
        raise ValueError('Incomplete ChinaAMC NAV')
    camc, status = checked(Decimal(nav_rows[0][1]), [vendor_nav(records, '513180').get(DAY)])
    if status != 'matched':
        raise ValueError('Cross-check failed for ChinaAMC unit NAV')

    gt_history = vendor_nav(records, '513100')
    if DAY in gt_history:
        raise ValueError('The archive no longer represents a missing same-day quote')
    pcf_rows = []
    for trading, valuation in [(DAY, date(2026, 12, 8)), (date(2026, 12, 11), PRIOR)]:
        nav = manager_pcf(records, trading, valuation)
        if nav != gt_history[valuation]:
            raise ValueError('GT PCF and dated NAV history differ')
        pcf_rows.append(dict(tradingDay=str(trading), valuationDay=str(valuation), unitNavCny=str(nav),
                             publishedAtShanghai=None, source=PCF + f'{trading:%Y%m%d}'))
    verify_pdf(records, 'gt_halt', SSE + '2026-12-10/513100_20261210_1OBG.pdf',
               [(1, '2026年12月10日开市起至当日10:30停牌')])
    verify_pdf(records, 'gt_premium_notice', SSE + '2026-12-10/513100_20261210_V8JG.pdf',
               [(1, '二级市场交易价格明显高于基金份额参考净值')])
    verify_pdf(records, 'gt_prospectus', SSE + '2026-09-15/513100_20260915_CWD7.pdf',
               [(42, '中国人民银行最新公布的人民币对美元汇率中间价'),
                (45, 'T日的申购赎回清单在当日上海证券交易所开市前公告'),
                (55, '估值日中国人民银行或其授权机构公布的人民币汇率为准')])
    verify_pdf(records, 'camc_prospectus', SSE + '2026-12-07/513180_20261207_WOS1.pdf',
               [(78, '根据申购赎回清单和汇率公允价'),
                (84, '估值日中国人民银行或其授权机构公布的人民币与主要货币的中间价')])

    close_hk = bars['513180'][DAY].close
    return dict(
        schemaVersion=1, date=str(DAY), domesticCutoffShanghai=f'{DAY}T15:00:00+08:00',
        funds={
            '513180': dict(closeCny=str(close_hk), sameValuationDayNavCny=str(camc),
                           navSource=CAMC, navFirstPublishedAtShanghai=None,
                           archivedNavRequestAtUtc=records['camc_history'][0]['requested_at_utc'],
                           sameValuationDayAfterTheFactSpreadCny=str(close_hk - camc),
                           sameValuationDayAfterTheFactPremiumPct=str((close_hk / camc - 1) * 100),
                           premiumAtDomesticClosePct=None, iopvAtDomesticClose=None),
            '513100': dict(closeCny=str(bars['513100'][DAY].close), sameValuationDayNavCny=None,
                           navFirstPublishedAtShanghai=None, pcf=pcf_rows, premiumAtDomesticClosePct=None,
                           iopvAtDomesticClose=None, openingHaltUntilShanghai='10:30'),
        },
        fx=reference_fx(records), sourceManifests=SEALS, priceManifests=price_evidence['snapshotSeals'],
        failedResponses=failed, researchAdmission=False,
    )


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    create(args.output, audit())
