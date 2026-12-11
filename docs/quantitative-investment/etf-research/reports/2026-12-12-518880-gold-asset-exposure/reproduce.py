"""Reconcile 518880 gold spot, deferred contracts and accounting disclosures."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OFFICIAL_DISCLOSURES = ROOT / 'reports/2026-12-11-etf-holdings-quarter-change/results.json'
NUMBER = r'([-\d,]+\.\d{2})'


def exact(text, pattern):
    matches = re.findall(pattern, text, flags=re.MULTILINE)
    if len(matches) != 1:
        raise ValueError(f'Expected one matching PDF row: {pattern} ({len(matches)} matches)')
    return matches[0]


def value(raw):
    return Decimal(raw.replace(',', ''))


def pdf(source):
    path = ROOT / source['path']
    if sha256(path.read_bytes()).hexdigest() != source['sha256']:
        raise ValueError(f'Official PDF digest mismatch: {source["path"]}')
    return PdfReader(path)


def page(report, number):
    return report.pages[number - 1].extract_text()


def spot(report, page_number, nav):
    quantity, amount, reported_percent = exact(
        page(report, page_number), rf'^\s*1\s+Au9999\s+AU9999\s+([\d,]+)\s+{NUMBER}\s+{NUMBER}\s*$'
    )
    fair_value = value(amount)
    fraction = fair_value / nav
    if (100 * fraction).quantize(Decimal('0.01')) != value(reported_percent):
        raise ValueError('Gold spot share of net assets does not tie to reported percentage')
    return dict(code='Au9999', disclosedRowCount=1, reportedQuantity=quantity.replace(',', ''),
                reportedQuantityUnit='份', fairValueCny=str(fair_value), fundNavFraction=str(fraction),
                reportedNavPercent=reported_percent)


def base_period(source, spot_page):
    return dict(source=source, spotPage=spot_page, goldLeasing=dict(
        periodRegistrationFeeCny=None, periodEndLeasedOutAmountCny=None,
        periodEndLeasedOutQuantity=None, counterparties=None,
    ))


def interim(source):
    report = pdf(source)
    nav = value(exact(page(report, 6), r'期末基金资产净值\s+' + NUMBER))
    as_disclosed = spot(report, 38, nav)
    spot_fair_value = Decimal(as_disclosed['fairValueCny'])
    spot_notes = page(report, 22)
    _, accounting_spot = exact(spot_notes, r'所黄金合约\s+' + NUMBER + r'\s+-\s+' + NUMBER)
    if value(accounting_spot) != spot_fair_value:
        raise ValueError('Gold spot portfolio value does not tie to financial instruments note')

    note = page(report, 23)
    contracts, mark, movement = map(value, exact(
        note, r'Au\(T\+D\)\s+黄金延期合约\s+' + rf'{NUMBER}\s+{NUMBER}\s+{NUMBER}',
    ))
    offset = value(exact(note, r'减\s*[：:]\s*可抵销期货\s*暂收款\s+' + NUMBER))
    net = value(exact(note, r'^\s*净额\s+' + NUMBER))
    if contracts <= 0 or '买入持仓量以正数表示' not in note or movement - offset != net:
        raise ValueError('Gold deferred contract direction or accounting settlement differs')

    fees = page(report, 27)
    result = base_period(source, 38)
    result['goldLeasing']['periodRegistrationFeeCny'] = str(value(exact(fees, r'贵金属租借登记费\s+' + NUMBER)))
    result.update(
        netAssetsCny=str(nav), netAssetsPage=6, spot=as_disclosed, spotAccountingPage=22,
        derivativeAccounting=dict(scope='gold_deferred_contract', carryingNetCny=str(net), page=23),
        deferredContract=dict(code='Au(T+D)', reportedPositionQuantity=str(contracts),
                              positionSide='long', marketValueCny=str(mark),
                              fairValueChangeCny=str(movement), offsettableFuturesReceiptsCny=str(offset),
                              marketValueToFundNavFraction=str(mark / nav)),
        spotPlusSignedDeferredMarketValueCny=str(spot_fair_value + mark),
        spotPlusSignedDeferredMarketValueToFundNavFraction=str((spot_fair_value + mark) / nav),
        goldLeasingFeePage=27,
    )
    return result


def quarter(source):
    report = pdf(source)
    nav = value(exact(page(report, 3), r'期末基金资产净值\s+' + NUMBER))
    as_disclosed = spot(report, 10, nav)
    allocation = page(report, 8)
    accounting_spot = exact(allocation, r'^\s*4\s+贵金属投资\s+' + NUMBER + r'\s+\d+\.\d{2}\s*$')
    if value(accounting_spot) != Decimal(as_disclosed['fairValueCny']):
        raise ValueError('Gold spot portfolio value does not tie to quarterly allocation')
    printed = exact(allocation, r'^\s*5\s+金融衍生品投资\s+(-)\s+-\s*$')
    result = base_period(source, 10)
    result.update(
        netAssetsCny=str(nav), netAssetsPage=3, spot=as_disclosed, spotAccountingPage=8,
        derivativeAccounting=dict(scope='all_financial_derivatives_allocation',
                                  printedAmount=printed, carryingNetCny='0.00', page=8),
        deferredContract=None, spotPlusSignedDeferredMarketValueCny=None,
        spotPlusSignedDeferredMarketValueToFundNavFraction=None, goldLeasingFeePage=None,
    )
    return result


def official_source(source, period):
    if period == 'interim':
        published, requested = source['publishedDate'], source['requestedAt']
    else:
        published, requested = source['published_date'], source['captured_at_utc']
    return dict(path=source['path'], url=source['url'], sha256=source['sha256'],
                publishedDate=published, requestedAt=requested, receivedAt=None)


def build():
    fund = json.loads(OFFICIAL_DISCLOSURES.read_bytes())['funds']['518880']
    june = interim(official_source(fund['juneSource'], 'interim'))
    september = quarter(official_source(fund['septemberSource'], 'quarter'))
    for period, result in (('june', june), ('september', september)):
        if (result['netAssetsCny'] != fund[f'{period}NetAssetsCny']
                or result['spot']['fairValueCny'] != fund['rows'][0][period]['fairValueCny']):
            raise ValueError(f'Gold spot summary differs from earlier signed-off archive: {period}')
    return dict(schemaVersion=1, code='518880', scope='gold_spot_and_deferred_reporting_periods',
                periodEnd='2026-09-30', periods={'2026-06-30': june, '2026-09-30': september})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--check', action='store_true')
    actions.add_argument('--record', action='store_true')
    args = parser.parse_args()
    out = HERE / 'results.json'
    result = build()
    if args.record:
        result['checkedAt'] = datetime.now(timezone.utc).isoformat()
        with out.open('x', encoding='utf-8', newline='\n') as handle:
            handle.write(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    else:
        sealed = json.loads(out.read_bytes())
        seen_at = datetime.fromisoformat(sealed.pop('checkedAt'))
        if seen_at.tzinfo is None or any(
            seen_at <= datetime.fromisoformat(month['source']['requestedAt'])
            for month in result['periods'].values()
        ):
            raise ValueError('Study check time precedes its official input records')
        if sealed != result:
            raise ValueError('Rebuilt 518880 disclosure does not match the archived same-period evidence')
    print(f'PASS 518880 gold spot/deferred disclosures: {sha256(out.read_bytes()).hexdigest()}')


if __name__ == '__main__':
    main()
