"""Reconcile 12 sealed Q3 ETF asset tables to the published net-asset denominator."""

import argparse
from datetime import date
from decimal import Decimal as D, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
import json
import re

from etf_expansion_holdings import PERIOD, PUBLICATION, build as holdings
from pypdf import PdfReader


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE_REPORT = ROOT / 'reports/2026-12-11-etf-holdings-pilot/holdings.json'
BASE_AS_OF = date(2026, 12, 11)
NESTED_CAPTURE_SHA256 = '2ac5736d1751ade438c4e8b85a0913f5b4cb300bf822e59ee1664a98cf0f381d'
CENT = D('.01')
ZERO = D(0)
ASSET_LABELS = {
    '权益投资': 'equity',
    '基金投资': 'fundInvestment',
    '固定收益投资': 'fixedIncome',
    '贵金属投资': 'metals',
    '金融衍生品投资': 'derivativeFairValue',
    '买入返售金融资产': 'reverseRepo',
    '货币市场工具': 'moneyMarket',
    '银行存款和结算备付金合计': 'bankAndSettlement',
    '其他资产': 'otherAssets',
    '其他各项资产': 'otherAssets',
    '合计': 'totalAssets',
}
PRIMARY_GROUPS = {'equity': 'equity', 'government_bonds': 'fixedIncome', 'gold': 'metals'}
DISPLAY_LABELS = '|'.join(r'\s*'.join(label) for label in ASSET_LABELS)
MONEY = r'(?:[0-9][\d,]*\.\d{2}|-)'
ROW = re.compile(rf'(?m)^[ \t]*(\d+)\s+({DISPLAY_LABELS})\s+({MONEY})\s+({MONEY})[ \t]*$')
STATE_BOND = re.compile(rf'(?m)^[ \t]*1\s+国家债券\s+({MONEY})\s+({MONEY})[ \t]*$')
OTHER_ASSET_GROUPS = (
    'fundInvestment',
    'derivativeFairValue',
    'reverseRepo',
    'moneyMarket',
    'bankAndSettlement',
    'otherAssets',
)
GROUPS = (
    'disclosedDirectSecurities',
    'otherSecuritiesInMainSleeve',
    'otherDirectSecurities',
    'assetAndDetailValuationDifference',
    *OTHER_ASSET_GROUPS,
    'lessLiabilities',
)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def amount(token):
    return ZERO if token == '-' else D(token.replace(',', ''))


def rounded_percent(numerator, denominator):
    return (100 * numerator / denominator).quantize(CENT, rounding=ROUND_HALF_UP)


def asset_table(pages):
    text = '\n'.join(pages)
    headers = list(re.finditer(r'报告期末基金资产组合情况\s*'
                               r'(?:金额单位[：:]\s*人民币元\s*)?序号\s+项目\s+金额', text))
    if len(headers) != 1:
        raise ValueError('Missing or ambiguous asset table header')
    start = headers[0].start()
    rows = []
    for row in ROW.finditer(text, headers[0].end()):
        index, printed_label, printed_amount, printed_pct = row.groups()
        label = re.sub(r'\s+', '', printed_label)
        key = ASSET_LABELS[label]
        rows.append((int(index), key, label, printed_amount, printed_pct))
        if key == 'totalAssets':
            end = row.end()
            break
    if (not rows or rows[-1][1] != 'totalAssets'
            or [row[0] for row in rows] != list(range(1, len(rows) + 1))
            or len({row[1] for row in rows}) != len(rows)):
        raise ValueError('Asset rows missing, repeated, or out of order')
    total = amount(rows[-1][3])
    amounts = {}
    displayed = []
    for rank, key, label, raw_amount, raw_percent in rows:
        value, percent = amount(raw_amount), amount(raw_percent)
        if total <= 0 or rounded_percent(value, total) != percent:
            raise ValueError('Asset amount does not match its gross asset percent: ' + label)
        amounts[key] = value
        displayed.append(dict(rank=rank, category=key, printedLabel=label, amountCny=value,
                              printedGrossAssetsPct=raw_percent))
    if sum(amounts[key] for key in amounts.keys() - {'totalAssets'}) != total:
        raise ValueError('Asset categories do not reconcile to total assets')
    offsets = []
    passed = 0
    for page in pages:
        offsets.append(passed)
        passed += len(page) + 1
    page_numbers = [i + 1 for i, offset in enumerate(offsets)
                    if offset <= end and offset + len(pages[i]) >= start]
    return amounts, displayed, page_numbers, text


def main_sleeve_value(text, fund, nav, gross, main_group):
    if fund['kind'] == 'equity':
        sectors = fund['industry_nav_fractions']
        if not sectors:
            raise ValueError('Cannot reconcile equity coverage without verified sectors')
        # Each industry amount in the original table is denominated to the fen.
        # Restore it from its independently verified NAV ratio rather than a printed rounded percent.
        return sum((nav * value).quantize(CENT) for value in sectors.values()), 'industry_details'
    if fund['kind'] == 'government_bonds':
        rows = STATE_BOND.findall(text)
        if len(rows) != 1:
            raise ValueError('Official national treasury category missing or ambiguous')
        value, percent = map(amount, rows[0])
        if rounded_percent(value, nav) != percent:
            raise ValueError('National treasury category is not reported on NAV basis')
        return value, 'national_treasury_category'
    return gross[main_group], 'precious_metals_asset_total'


def audit_fund(fund):
    nav = fund['net_assets_cny']
    source = fund['source']
    path = ROOT / source['path']
    if digest(path) != source['sha256']:
        raise ValueError('Official quarterly report hash differs')
    pages = [page.extract_text() or '' for page in PdfReader(path).pages]
    gross, original_rows, page_nos, text = asset_table(pages)
    expected_nav = re.findall(r'期末基金资产净值\s*([\d,]+\.\d{2})', text)
    if (len(expected_nav) != 1 or amount(expected_nav[0]) != nav
            or nav <= 0 or gross['totalAssets'] < nav):
        raise ValueError('Official net assets do not match the verified holding denominator')
    group = PRIMARY_GROUPS[fund['kind']]
    sleeve_value, sleeve_source = main_sleeve_value(text, fund, nav, gross, group)
    disclosed = sum(row['fair_value_cny'] for row in fund['positions'])
    kind_values = {'equity', 'fixedIncome', 'metals'}
    positions_remainder = sleeve_value - disclosed
    if positions_remainder < 0:
        raise ValueError('Listed securities exceed the comparable asset sleeve')
    nested = fund['complementary_disclosure'].get('nested_fund')
    if nested and gross['fundInvestment'] != nested['fair_value_cny']:
        raise ValueError('Nested fund line does not reconcile to the asset table')
    liabilities = gross['totalAssets'] - nav
    groups = dict(disclosedDirectSecurities=disclosed,
                  otherSecuritiesInMainSleeve=positions_remainder,
                  otherDirectSecurities=sum(gross.get(key, ZERO) for key in kind_values - {group}),
                  assetAndDetailValuationDifference=gross[group] - sleeve_value)
    for key in OTHER_ASSET_GROUPS:
        groups[key] = gross.get(key, ZERO)
    groups['lessLiabilities'] = -liabilities
    if sum(groups.values()) != nav:
        raise ValueError('Coverage ledger does not reconcile to the fund net asset value')
    by_role = {role: sum(row['fair_value_cny'] for row in fund['positions'] if row['role'] == role)
               for role in fund['disclosure_nav_fraction_by_role']}
    return dict(source=source, assetTablePdfPages=page_nos, assetRows=original_rows,
                netAssetsCny=nav, grossAssetsCny=gross['totalAssets'], impliedLiabilitiesCny=liabilities,
                mainSleeveValueSource=sleeve_source, mainSleeveTotalByDetailsCny=sleeve_value,
                disclosedSecurityRows=len(fund['positions']), disclosedByRoleCny=by_role,
                coverageCny={key: groups[key] for key in GROUPS},
                coverageOfNav={key: groups[key] / nav for key in GROUPS})


def audit_portfolio(leaves, portfolio):
    weights = portfolio['weights']
    details = {key: {code: weight * leaves[code]['coverageOfNav'][key] for code, weight in weights.items()}
               for key in GROUPS}
    contributions = {key: sum(details[key].values()) for key in GROUPS}
    epsilon = D('1e-24')
    if (abs(sum(contributions.values()) - 1) > epsilon
            or abs(contributions['disclosedDirectSecurities'] - portfolio['known_portfolio_fraction']) > epsilon):
        raise ValueError('Coverage categories do not reconcile to portfolio or prior disclosed weight')
    return dict(weights=weights, fractionOfPortfolioNav=contributions, contributionByFund=details)


def capture_inventory():
    folder = HERE / 'nested-source-check'
    manifest = folder / 'manifest.json'
    if digest(manifest) != NESTED_CAPTURE_SHA256:
        raise ValueError('Nested source probe manifest differs')
    inventory = json.loads(manifest.read_bytes())
    for name, expected in inventory.items():
        if digest(folder / name) != expected:
            raise ValueError('Nested source probe checksum differs')
    rows = json.loads((folder / 'requests.json').read_bytes())
    if {row['name']+'.body': row['sha256'] for row in rows} != {
            key: value for key, value in inventory.items() if key != 'requests.json'}:
        raise ValueError('Nested probe request ledger differs from original bodies')
    evidence = next(row for row in rows if row['name'] == 'prospectus')
    if evidence['status'] != 200 or not evidence['pdf'] or inventory['prospectus.body'] != evidence['sha256']:
        raise ValueError('Hong Kong prospectus response not verified')
    pdf = PdfReader(folder / 'prospectus.body')
    front = ' '.join(' '.join((pg.extract_text() or '').split()) for pg in pdf.pages[:2])
    if any(token not in front for token in ('ChinaAMC Hang Seng TECH Index ETF', '83088', '3088', '9088',
                                           '29 October 2026')):
        raise ValueError('Hong Kong fund prospectus identity differs')
    return dict(manifestSha256=NESTED_CAPTURE_SHA256, fundIdentitySource=evidence,
                identifiedTradingCounters=['03088', '83088', '09088'], identityDisclosureDate='2026-10-29',
                samePeriodUnderlyingHoldings=None, requests=rows)


def audit(as_of=BASE_AS_OF, weights=None):
    result = holdings(as_of, weights)
    if result['status'] != 'verified_fund_disclosures':
        raise ValueError('The requested date precedes quarterly disclosure availability')
    if weights is None and as_of == BASE_AS_OF:
        persisted = json.loads(BASE_REPORT.read_bytes())
        if json.loads(json.dumps(result, default=str)) != persisted:
            raise ValueError('Official holdings do not reproduce the fixed baseline')
    leaves = {code: audit_fund(fund) for code, fund in result['funds'].items()}
    if len(leaves) != 12:
        raise ValueError('Coverage audit requires all 12 funds')
    return dict(schemaVersion=1, periodEnd=str(PERIOD), publishedDate=str(PUBLICATION), dateAtRead=str(as_of),
                holdingsReportSha256=digest(BASE_REPORT), funds=leaves,
                portfolios={name: audit_portfolio(leaves, value) for name, value in result['portfolios'].items()},
                coverageScope=dict(portfolioNavDenominator='total simulated portfolio NAV',
                                    fullSecurityConcentration=None, derivativesNotionalIncluded=False),
                nestedIdentityFollowUp=capture_inventory() if as_of >= BASE_AS_OF else None)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', type=date.fromisoformat, default=BASE_AS_OF)
    parser.add_argument('--weights', type=lambda text: json.loads(text, parse_float=D))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.as_of, args.weights)
    with args.output.open('x', encoding='utf-8', newline='\n') as out:
        json.dump(result, out, ensure_ascii=False, indent=2, default=str)
        out.write('\n')

