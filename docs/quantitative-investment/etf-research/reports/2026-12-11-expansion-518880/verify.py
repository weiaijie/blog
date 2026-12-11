"""Reproduce 518880's public historical admission checks and bind the 64 notices."""
import argparse
from collections import Counter
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import json
import re
from xml.etree import ElementTree
from zipfile import ZipFile

from audit_etf_candidate_notices import (
    CAPTURE_SEALS, CATALOG, DOCUMENTS, Capture, annual_catalog, register, register_control,
)
from etf_research.official_history import parse_dayk
from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CAPTURES = ROOT / 'reports/2026-12-11-etf-official-notices/captures'
FIRST = date(2023, 12, 11)
LAST = date(2026, 12, 10)
CODE = '518880'
NAME = '华安易富黄金交易型开放式证券投资基金'
BODY_ROOT = ROOT / 'reports/2026-12-11-expansion-next-pairs/notice-bodies'
SUPPLEMENT = HERE / 'captures/official-documents'
RULES = HERE / 'captures/exchange-rule-attachments'
SUPPLEMENT_SEAL = 'bebd1e514be2c019afd403ada77fff4660d14abb308d5e224cd68eddd518ae58'
RULES_SEAL = 'dab0ed6ef3e441e10819153a3cb2ac15d194719c39d6f62b98f28c22cb4782a7'


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def category(row):
    title = row['TITLE']
    patterns = (
        ('periodic_report', r'20\d{2}年(?:(?:年度|中期)报告|第[1-4]季度报告)\s*$'),
        ('product_summary', '基金产品资料概要更新'),
        ('prospectus', '更新的招募说明书'),
        ('primary_gold_suspension', '暂停黄金现货合约'),
        ('primary_minimum_unit', '调整.*最小申购'),
        ('primary_pcf_format', '申购赎回清单版本更新'),
        ('fund_short_name', '变更基金简称'),
        ('exchange_extended_short_name', '变更扩位证券简称'),
        ('primary_agent', '增加.*一级交易商|新增黄金现货合约申购'),
        ('management_notice', '关于.*(?:副总经理|董事长|董事变更|总经理|高级管理人员)'),
    )
    matches = [kind for kind, pattern in patterns if re.search(pattern, title)]
    if len(matches) != 1:
        raise ValueError('Unreviewed or ambiguous notice: ' + title)
    return matches[0]


def request_inventory(directory, expected_seal):
    if digest(directory / 'manifest.json') != expected_seal:
        raise ValueError('Official manifest changed')
    manifest = read(directory / 'manifest.json')
    if digest(directory / 'requests.json') != manifest['requests.json']:
        raise ValueError('Changed request log')
    rows = read(directory / 'requests.json')
    for row in rows:
        filename = row.get('filename', row['name'] + '.body')
        if manifest[filename] != row['sha256'] or row['status'] != 200:
            raise ValueError('Nonqualified official response: ' + filename)
    for body in directory.glob('*.body'):
        if digest(body) != manifest[body.name]:
            raise ValueError('Changed saved official body: ' + body.name)
    return rows


def source(row):
    received = row.get('received_at_utc')
    return {key: row[key] for key in ('url', 'status', 'bytes', 'sha256')} | {
        'captureTime': received or row['requested_at_utc'],
        'captureTimeKind': 'response_read' if received else 'request_started',
        'filename': row.get('filename', row['name'] + '.body'),
    }


def require(text, *tokens):
    if any(token not in text for token in tokens):
        raise ValueError('Official wording absent: ' + ', '.join(token for token in tokens if token not in text))


def pdf_text(path):
    return ''.join(re.sub(r'\s+', '', page.extract_text() or '') for page in PdfReader(path).pages)


class PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []

    def handle_data(self, data):
        self.text.append(data)


def html_text(path):
    page = PageText()
    page.feed(path.read_text(encoding='utf-8'))
    return re.sub(r'\s+', '', ''.join(page.text))


def rule_text(path):
    with ZipFile(path) as archive:
        document = ElementTree.fromstring(archive.read('word/document.xml'))
    return re.sub(r'\s+', '', ''.join(document.itertext()))


def build(old_bodies, supplement_bodies):
    catalog = Capture(CAPTURES / CATALOG)
    notices = annual_catalog(catalog, CODE)
    register_rows = register(catalog, 'register_' + CODE, CODE, FIRST, LAST)
    controls = register_control(catalog)
    if register_rows or any(r['secCode'] == CODE for r in controls):
        raise ValueError('Unreviewed official trading halt')
    original = [r for r in request_inventory(CAPTURES / DOCUMENTS, CAPTURE_SEALS[DOCUMENTS])
                if r['name'].startswith('notice_' + CODE + '_')]
    supplement = request_inventory(SUPPLEMENT, SUPPLEMENT_SEAL)
    outside = request_inventory(RULES, RULES_SEAL)
    requests = {r['url']: r for r in original + supplement}
    selected = {}
    inventory = []
    for row in notices:
        url = 'https://www.sse.com.cn' + row['URL']
        request = requests[url]
        captured = source(request)
        prior = request in original
        body_root = old_bodies if prior else supplement_bodies
        public_root = BODY_ROOT if prior else SUPPLEMENT
        name = captured['filename']
        choices = [body_root / name, public_root / name]
        body = next((p for p in choices if p.is_file()), None)
        if body is not None:
            if digest(body) != captured['sha256'] or body.stat().st_size != captured['bytes']:
                raise ValueError('Changed reviewed notice: ' + name)
            if pdf_text(body).strip() == '':
                raise ValueError('Empty PDF: ' + name)
            selected[url.rsplit('/', 1)[-1]] = body
        inventory.append(dict(announced=row['SSEDATE'], title=row['TITLE'], category=category(row),
                              origin='prior_exchange_capture' if prior else 'additional_exchange_capture',
                              repositoryBody=(public_root / name).relative_to(ROOT).as_posix()
                              if (public_root / name).is_file() else None,
                              **captured))

    categories = Counter(r['category'] for r in inventory)
    if len(inventory) != 64 or categories['primary_gold_suspension'] != 2:
        raise ValueError('Announcement review scope changed')
    full_originals = len(selected) == 64

    for name in ['518880_20250530_CKF7.pdf', '518880_20250604_7BFU.pdf']:
        require(pdf_text(selected[name]), '基金主代码518880', '暂停申购起始日2025年6月6日',
                '恢复申购日2025年6月9日', '仅暂停本基金黄金现货合约申购赎回业务',
                '2025年6月6日可正常办理本基金现金申购赎回业务以及二级市场交易',
                '仅为上海黄金交易所Au99.99合约', '不再包括上海黄金交易所Au99.95合约')
    for name in ['518880_20250530_RNID.pdf', '518880_20250604_567K.pdf']:
        require(pdf_text(selected[name]), '2025年6月9日起', '由300,000份调整为100,000份',
                '由3,000克调整为1,000克')
    require(pdf_text(SUPPLEMENT / 'launch-20130724.pdf.body'), '518880', '2013年7月24日',
            '上市交易日期：2013年7月29日', '上证基字[2013]145号')
    require(html_text(SUPPLEMENT / 'conversion-20130726.html.body'),
            '0.37761358', '456,340,847', '2.687', '变更登记')
    require(html_text(SUPPLEMENT / 'secondary-t0-20130729.html.body'),
            '518880', 'T+0', '当日买入的基金份额当日可以卖出')
    require(html_text(SUPPLEMENT / 'sse-gold-operations-guide.html.body'),
            '买入申报数量为100份', '0.001元', '涨跌幅限制为10%')
    require(html_text(SUPPLEMENT / 'manager-product.html.body'),
            '1折0.37761358', '拆分')
    for rule in outside:
        require(rule_text(RULES / rule['filename']), '黄金交易型开放式证券投资基金',
                '申报数量应当为100股（份）或其整数倍', '基金、权证交易为0.001元人民币',
                '涨跌幅限制比例为10%')

    fee_reports = read(CAPTURES.parent / 'full-findings.json')['securityEvidence'][CODE]
    initial_fee_name = '518880_20240327_1UQW.pdf'
    initial_fee_page = PdfReader(selected[initial_fee_name]).pages[39]
    require(re.sub(r'\s+', '', initial_fee_page.extract_text() or ''),
            '基金管理费按前一日的基金资产净值的0.50%的年费率计提',
            '基金托管费按前一日的基金资产净值的0.10%的年费率计提')
    for record in fee_reports['productFeeObservations']:
        name = record['source'].rsplit('/', 1)[-1]
        tx = pdf_text(selected[name])
        if (not re.search(r'管理费(?:固定费率|固定比例|-)?0\.50%', tx)
                or not re.search(r'托管费(?:固定费率|固定比例|-)?0\.10%', tx)):
            raise ValueError('Unexpected official fee rate: ' + name)

    distribution_periods = (
        ('2023-01-01', '2023-12-31', '518880_20240327_1UQW.pdf', 15),
        ('2024-01-01', '2024-12-31', '518880_20250331_1BBG.pdf', 15),
        ('2025-01-01', '2025-12-31', '518880_20260331_1LCG.pdf', 14),
        ('2026-01-01', '2026-06-30', '518880_20260831_BLZG.pdf', 12),
    )
    periods = []
    for start, end, name, page in distribution_periods:
        body = selected.get(name)
        if body:
            text = re.sub(r'\s+', '', PdfReader(body).pages[page - 1].extract_text() or '')
            require(text, '基金利润分配情况的说明本报告期不进行收益分配')
        periods.append(dict(fromDate=start, through=end, page=page, distributions=0,
                            **next(source(r) for r in original + supplement if r['url'].endswith('/' + name))))

    price_path = ROOT / 'reports/2026-12-11-expansion-prices/prices.json'
    price_report = read(price_path)
    price = price_report['funds'][CODE]
    if (price['priceAndLiquidityPassed'] is not True or price['firstExpected'] != str(FIRST)
            or price['through'] != str(LAST) or price_report['priceMode'] != 'unadjusted'
            or {price[key] for key in ('expectedDays', 'threeSourcePriceDays', 'verifiedPriceVolumeDays')} != {727}):
        raise ValueError('Candidate three-source price coverage changed')
    raw_path = ROOT / 'data/snapshots/20261211T072758Z-expansion-history-20261210/official_518880.body'
    if digest(raw_path) != read(raw_path.parent / 'manifest.json')[raw_path.name]:
        raise ValueError('Exchange dayk original differs from evidence manifest')
    raw = raw_path.read_bytes()
    bars = parse_dayk(raw, CODE)
    day_rows = {str(row[0]): row for row in json.loads(raw)['kline']}
    within = [day for day in bars if FIRST <= day <= LAST]
    if len(within) != 727:
        raise ValueError('Unexpected matching quotation span')
    limit_buffer_hits = []
    last_bar = None
    for day, bar in bars.items():
        if FIRST <= day <= LAST and last_bar:
            move = bar['open'] / last_bar['close'] - 1
            if abs(move) >= Decimal('.09'):
                down = (last_bar['close'] * Decimal('.90')).quantize(Decimal('.001'), rounding=ROUND_HALF_UP)
                limit_buffer_hits.append(dict(date=str(day), previousClose=str(last_bar['close']), open=str(bar['open']),
                                             openChange=str(move), calculatedDownLimit=str(down)))
        last_bar = bar

    return {
        'schemaVersion': 1,
        'security': dict(code=CODE, legalName=NAME, listingMarket='SSE', currency='CNY',
                         assetClass='gold_etf', benchmark='Au99.99 close', listingDate='2013-07-29'),
        'historicalAdmission': dict(state='eligible_for_frozen_historical_simulation', fromDate=str(FIRST),
                                    through=str(LAST), tradableSessions=len(within), comparison='gold',
                                    fillsCertified=False, realMoney=False),
        'coverage': dict(calendarSha256=price_report['calendarSha256'], priceReportSha256=digest(price_path),
                         unadjustedThreeSourceSessions=len(within), volumeAndTurnoverSessions=len(within),
                         exchangeNoticeCatalogRows=len(inventory), catalogCategories=dict(sorted(categories.items())),
                         officialFundRegisterRows=len(register_rows), quarterMarketControlRows=len(controls),
                         quarterMarketFundRows=0, independentHistoricalHaltCensusComplete=False),
        'sourceManifests': {
            CATALOG: CAPTURE_SEALS[CATALOG],
            DOCUMENTS: CAPTURE_SEALS[DOCUMENTS],
            '20261211T082252Z-gold-518880-official-documents': SUPPLEMENT_SEAL,
            '20261211T082425Z-gold-518880-rule-attachments': RULES_SEAL,
        },
        'launchConversion': dict(date='2013-07-24', registrationDate='2013-07-25', announced='2013-07-26',
                                 factorNewPerOld='0.37761358', oldShares=1208486400, newShares=456340847,
                                 unitNavCny='2.687', overlapsSample=False),
        'cashDistributions': dict(bookable=[], periodControls=periods, periodicControlThrough='2026-06-30',
                                  subsequentCoverage='SSE notices and manager distribution table inspected through cutoff'),
        'fees': dict(managementAnnualPct='0.50', custodyAnnualPct='0.10', duplicateSimulationDeduction=False,
                     initialPeriodAudit=dict(accountingYear=2023, page=40,
                                             **next(source(r) for r in supplement
                                                    if r['url'].endswith('/' + initial_fee_name))),
                     observations=fee_reports['productFeeObservations']),
        'marketRules': dict(buyLotShares=100, priceTickCny='0.001', usualLimitPct='10',
                            exchangeAllowsSameDayResale=True, frozenSimulationUsesIntradayReversal=False,
                            frozenOpenMoveGuardPct='9', rawOpenGuardObservations=limit_buffer_hits,
                            openingHaltExceptions=[], actualHistoricalFillRecords=None),
        'primaryMarketEvent': dict(suspension='2025-06-06', resumption='2025-06-09',
                                   appliesTo='in_kind_creation_and_redemption', cashCreationRedemptionAvailable=True,
                                   secondaryTradingAvailable=True, acceptedContractAfter='Au99.99',
                                   removedFromInKindBasket='Au99.95', minimumSharesBefore=300000,
                                   minimumSharesAfter=100000, minimumGramsBefore=3000, minimumGramsAfter=1000,
                                   verifiedExchangeBars={day: day_rows[day.replace('-', '')][1:] for day in
                                                         ('2025-06-06', '2025-06-09')}),
        'supplementalSources': [source(r) for r in supplement if r['name'] not in {
                                    i['url'].rsplit('/', 1)[-1] for i in inventory
                                }] + [source(r) for r in outside],
        'noticeInventory': inventory,
        'transcriptValidation': dict(all64PdfBodiesChecked=full_originals, availablePdfBodies=len(selected)),
        'unknown': ['independent historical intraday halt completeness', 'intraday order book and actual fills',
                    'periodic statements for the final 2026 historical months'],
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prior-bodies', type=Path, default=BODY_ROOT)
    parser.add_argument('--additional-bodies', type=Path, default=SUPPLEMENT)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = build(args.prior_bodies, args.additional_bodies)
    with args.output.open('x', encoding='utf-8', newline='\n') as output:
        json.dump(result, output, ensure_ascii=False, indent=2)
        output.write('\n')

