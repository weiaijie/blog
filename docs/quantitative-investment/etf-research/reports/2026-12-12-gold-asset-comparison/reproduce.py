"""Reconcile two official gold ETF balance sheets and precious metal disclosures."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCES = HERE / 'sources'
BASE = HERE.parent / '2026-12-12-518880-gold-asset-exposure/results.json'
BASE_SHA = '9b5e87bb4fc6ef01ef75d1c88bcd821f43a17ef7518df72073bc0c6d70cf8c83'
RECEIPT_SHA = '22ae28c41d9a6b558e3297ef98f535f90d6f57acdbc11dad43d059710b5871e1'
PERIODS = {'2026-06-30': {'518880': (6, (37,), 38, '2026-08-31'),
                          '159937': (7, (45, 46), 47, '2026-08-31')},
           '2026-09-30': {'518880': (3, (8, 9), 10, '2026-10-27'),
                          '159937': (4, (11, 12), 13, '2026-10-27')}}
CLASSES = ('159937', '000929', '000930')
MONEY_TEXT = r'[\d,]+\.\d{2}'
PERCENT_TEXT = r'\d{1,3}\.\d{2}'
AMOUNT = '(' + MONEY_TEXT + ')'
PERCENT = '(' + PERCENT_TEXT + ')'
CENT = D('0.01')
ALLOCATION = D('0.10')


def read(path, expected):
    body = path.read_bytes()
    if sha256(body).hexdigest() != expected:
        raise ValueError('Evidence SHA256 differs: ' + path.name)
    return body


def amount(text):
    return D(text.replace(',', ''))


def pct(value, denominator):
    return (value * 100 / denominator).quantize(CENT, rounding=ROUND_HALF_UP)


def lines(text, pattern):
    return re.findall(pattern, text, re.M)


def extracts(spot_page, asset_table, nav_page):
    values, = lines(nav_page, r'^\s*(?:4\.)?期末基金资产净值[ \t]+([\d,. \t]+)[ \t]*$')
    assets = [amount(value) for value in values.split()]
    spot_record, = lines(spot_page, r'(?i)^[ \t]*1[ \t]+Au(?:99\.99|9999)[ \t]+Au(?:99\.99|9999)[ \t]+'
                         r'([\d,]+(?:\.\d{2})?)[ \t]*' + AMOUNT + r'[ \t]*' + PERCENT + r'[ \t]*$')
    quantity, spot, spot_nav_pct = map(amount, spot_record)
    (spot_asset, spot_gross_pct), = lines(asset_table, r'^\s*4[ \t]+贵金属投资[ \t]+' + AMOUNT + r'[ \t]+' + PERCENT + r'[ \t]*$')
    cash_text = r'(?:^\s*7[ \t]+银行存款和结算备付金合计[ \t]+|^\s*银行存款和结算备付金[ \t]*\n[ \t]*7[ \t]+)'
    (cash, cash_pct), = lines(asset_table, cash_text + AMOUNT + r'[ \t]+' + PERCENT + r'[ \t]*$')
    (other, other_pct), = lines(asset_table, r'^\s*8[ \t]+其他(?:各项)?资产[ \t]+('+MONEY_TEXT+r'|-)[ \t]+(' + PERCENT_TEXT + r'|-)[ \t]*$')
    gross, = lines(asset_table, r'^\s*9[ \t]+合计[ \t]+' + AMOUNT + r'[ \t]+100\.00[ \t]*$')
    if len(lines(asset_table, r'^\s*5[ \t]+金融衍生品投资[ \t]+-[ \t]+-[ \t]*$')) != 1:
        raise ValueError('Expected original accounting derivative allocation dash')
    nav, gross, cash = sum(assets), amount(gross), amount(cash)
    other_cash = D(0) if other == '-' else amount(other)
    if (spot != amount(spot_asset) or pct(spot, nav) != spot_nav_pct or pct(spot, gross) != D(spot_gross_pct)
            or pct(cash, gross) != D(cash_pct) or (other != '-' and pct(other_cash, gross) != D(other_pct))
            or spot + cash + other_cash != gross or gross < nav):
        raise ValueError('Gold, bank/settlement, other assets, liabilities and published denominators do not reconcile')
    return assets, nav, gross, spot, quantity, spot_nav_pct, D(spot_gross_pct), cash, other_cash


def snapshot(code, day, source, previous):
    path = ROOT / source['path']
    read(path, source['sha256'])
    nav_page, asset_pages, spot_page, publication = PERIODS[day][code]
    pdf = PdfReader(path)
    def page(i):
        return pdf.pages[i - 1].extract_text(extraction_mode='layout')
    cover = ''.join(page(1).split())
    valuation = datetime.fromisoformat(day)
    month, end = valuation.month, valuation.day
    subject = '华安易富黄金交易型开放式证券投资基金' if code == '518880' else '博时黄金交易型开放式证券投资基金'
    chinese_date = {6:'八月三十一日', 9:'十月二十七日'}
    numeric_date = {6:'8月31日', 9:'10月27日'}
    date_text = (chinese_date if code == '159937' else numeric_date)[month]
    if subject not in cover or f'2026年{month}月{end}日' not in cover or date_text not in cover:
        raise ValueError('Fund, reporting date or printed reporting delivery date differs: ' + code)
    assets, nav, gross, spot, qty, printed_nav, printed_gross, cash, other = extracts(
        page(spot_page), '\n'.join(page(i) for i in asset_pages), page(nav_page))
    liabilities = gross - nav
    note, legal_balance_sheet = None, None
    if month == 6:
        legal_balance_sheet = 19 if code == '159937' else 14
        legal = page(legal_balance_sheet)
        face, = lines(legal, r'^\s*净资产合计[ \t]+' + AMOUNT + r'[ \t]+[\d,.]+[ \t]*$')
        debt, = lines(legal, r'^\s*负债合计[ \t]+' + AMOUNT + r'[ \t]+[\d,.]+[ \t]*$')
        total, = lines(legal, r'^\s*资产总计[ \t]+' + AMOUNT + r'[ \t]+[\d,.]+[ \t]*$')
        if (amount(face), amount(debt), amount(total)) != (nav, liabilities, gross):
            raise ValueError('Portfolio assets and NAV do not reconcile to the interim balance sheet')
    derivative = dict(assetTablePrinted='-', accountingNetCny=D('0.00'), signedDeferredMarketValueCny=None,
                      deferredFairValueChangeCny=None, offsettableFuturesReceiptsCny=None)
    if code == '159937':
        classes, = lines(page(5 if month == 6 else 3), r'下属分级基金的交易代码[ \t]+(159937[ \t]+000929[ \t]+000930)')
        if tuple(classes.split()) != CLASSES or len(assets) != len(CLASSES):
            raise ValueError('Share-class code columns differ from the official document')
        if month == 6:
            if len(lines(page(29), r'6\.4\.6\.3\.1[ \t]*衍生金融资产/负债期末余额\s+无余额。')) != 1:
                raise ValueError('Interim derivative accounting note differs')
            note = 29
    else:
        if (len(assets) != 1 or (nav, spot, qty) != (D(previous['netAssetsCny']),
            D(previous['spot']['fairValueCny']), D(previous['spot']['reportedQuantity']))):
            raise ValueError('Previous 518880 archive fails spot and NAV cross-check')
        if previous['deferredContract']:
            disclosed = previous['deferredContract']
            if disclosed['positionSide'] != 'long' or disclosed['code'] != 'Au(T+D)':
                raise ValueError('Unexpected gold deferred disclosure scope')
            derivative.update(signedDeferredMarketValueCny=D(disclosed['marketValueCny']),
                              deferredFairValueChangeCny=D(disclosed['fairValueChangeCny']),
                              offsettableFuturesReceiptsCny=D(disclosed['offsettableFuturesReceiptsCny']))
            note = previous['derivativeAccounting']['page']
    return dict(code=code, source=dict(source, reportSentDate=publication, navPdfPage=nav_page,
                                      assetsPdfPages=asset_pages, spotPdfPage=spot_page,
                                      balanceSheetPdfPage=legal_balance_sheet, derivativeNotePdfPage=note),
                shareClassNavCny=dict(zip(CLASSES, assets, strict=True)) if code == '159937' else None,
                fundNavCny=nav, grossAssetsCny=gross, inferredLiabilitiesCny=liabilities,
                cashAndSettlementReservesCny=cash, otherAssetsCny=other, netNonSpotAssetsCny=cash + other - liabilities,
                spotContract='Au99.99', originalSpotQuantity=qty, originalQuantityUnit='份',
                spotFairValueCny=spot, spotPctPrintedGross=printed_gross, spotPctPrintedNav=printed_nav,
                spotFundNavFraction=spot/nav, cashFundNavFraction=cash/nav, liabilitiesFundNavFraction=liabilities/nav,
                incorrectListedClassAloneSpotFundNavFraction=spot/assets[0] if code == '159937' else None,
                derivative=derivative, physicalBarsInventory=None, unencumberedCashCny=None,
                goldLeaseOutstandingCny=None, illustrativeTenPercentSpotPortfolioFraction=ALLOCATION*spot/nav)


def run():
    old = json.loads(read(BASE, BASE_SHA))
    raw = SOURCES / 'requests.json'
    sources = {row['source']:row for row in json.loads(read(raw, RECEIPT_SHA))}
    output = {}
    for day, alias in [('2026-06-30', '159937_interim'), ('2026-09-30', '159937_q3')]:
        prior = old['periods'][day]
        source = sources[alias]
        path = SOURCES / (alias + '.body')
        if (source['status'] != 200 or source['url'] != source['finalUrl']
                or source['contentType'] != 'application/pdf' or source['bytes'] != path.stat().st_size):
            raise ValueError('The captured official filing did not pass intake')
        if not datetime.fromisoformat(source['requestedAt']) <= datetime.fromisoformat(source['receivedAt']):
            raise ValueError('Official filing received time precedes request')
        output[day] = {'518880': snapshot('518880', day, prior['source'], prior),
                       '159937': snapshot('159937', day, dict(source, path=path.relative_to(ROOT).as_posix()), None)}
    return dict(schemaVersion=1,scope='gold_etf_accounting_assets_and_shared_sge_spot_contract',
                comparisonOnlyFund='159937', fixedGoldAllocation=ALLOCATION, prior518880ArchiveSha256=BASE_SHA,
                captureReceiptSha256=RECEIPT_SHA, periods=output)


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--check', action='store_true')
    args = cli.parse_args()
    output = HERE / 'results.json'
    result = run()
    stamp = json.loads(output.read_bytes())['checkedAt'] if args.check else datetime.now(timezone.utc).isoformat()
    if any(datetime.fromisoformat(item['159937']['source']['receivedAt']) > datetime.fromisoformat(stamp)
           for item in result['periods'].values()):
        raise ValueError('Comparison readiness precedes original filing intake')
    body = (json.dumps(dict(result,checkedAt=stamp),ensure_ascii=False,indent=2,default=str)+'\n').encode()
    if args.check:
        if body != output.read_bytes():
            raise ValueError('Reconstructed gold accounting evidence differs')
        print('PASS 4 official filings, 2 dates, share-class denominators, cash and balance-sheet reconciliations')
    else:
        sys.stdout.buffer.write(body)
