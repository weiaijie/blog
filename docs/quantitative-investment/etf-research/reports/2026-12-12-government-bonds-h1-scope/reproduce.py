"""Recompute H1 and Q3 sovereign-bond coverage on the same fixed allocation."""

from argparse import ArgumentParser
from datetime import date, datetime, timezone
from decimal import Decimal as D
import json
from pathlib import Path
import re
from runpy import run_path
import sys

from pypdf import PdfReader

from etf_expansion_holdings import GOVERNMENT, bond_identities, num, pct
from etf_research.policy_events import instant
from etf_research.publication import read, sha

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
QUARTER = HERE.parent / '2026-12-11-etf-holdings-quarter-change'
PILOT = HERE.parent / '2026-12-11-etf-holdings-pilot/holdings.json'
COVERAGE = HERE.parent / '2026-12-11-etf-holdings-nav-coverage'
WEIGHTS = {'510300': D('0.50'), '511010': D('0.25'), '511160': D('0.125'), '511130': D('0.125')}
PINS = {QUARTER / 'results.json': '17ee99a1da3a00bd7a55daa5c56baacf7746efc794b977e01d4b4349f94e9b29',
        PILOT: 'c926413196c7a1cd5381dd272d6f9873239f2d78892b4474fa2beef32063227a',
        COVERAGE / 'coverage.json': '6ef2955f34c357acaa6120932288bd7a7ef23d29aca8d1126d4a7c77bd55aa42'}
JUNE_CATEGORY_PAGES = {'511160': 40, '511010': 34, '511130': 39}
SEPTEMBER_CATEGORY_PAGES = {'511160': 7, '511010': 10, '511130': 8}
TREASURY = re.compile(r'^\s*1\s+国家债券\s+([\d,]+\.\d{2})\s+(\d+\.\d{2})\s*$', re.M)
ZERO = D(0)
TOLERANCE = D('1e-24')


def close_value(actual, expected, detail):
    if abs(actual - D(expected)) > TOLERANCE:
        raise ValueError(f'Government bond coverage mismatch: {detail}')


def checked(path):
    if sha(path) != PINS[path]:
        raise ValueError('Original study archive changed: ' + path.name)
    return read(path)


def identity_records(quarter):
    _, records = bond_identities()
    for key, receipt in quarter['sealed_rows'](quarter['ALIASES']).items():
        if not key.startswith('identity_'):
            continue
        source = quarter['ALIASES'] / (key + '.body')
        item, = read(source)['result']
        if (receipt['status'] != 200 or receipt['sha256'] != sha(source)
                or key != 'identity_' + item['BOND_CODE'] or item['ISSUE_OWNER'] != '财政部'):
            raise ValueError('Invalid sovereign bond evidence: ' + key)
        item['source'] = source.relative_to(ROOT).as_posix()
        name = item['BOND_FULL']
        if name in records and any(records[name][field] != item[field] for field in (
                'BOND_CODE', 'BANK_CODE', 'START_DATE', 'END_DATE')):
            raise ValueError('Conflicting bond identity: ' + name)
        records[name] = item
    by_code = {}
    for record in records.values():
        for market, field in [('SSE', 'BOND_CODE'), ('CIBM', 'BANK_CODE')]:
            symbol = record[field]
            if symbol in by_code and by_code[symbol][0]['BOND_FULL'] != record['BOND_FULL']:
                raise ValueError('Bond code maps to more than one official issue: ' + symbol)
            by_code[symbol] = (record, market)
    return by_code


def treasury_amount(path, page, section, nav):
    text = PdfReader(path).pages[page - 1].extract_text(extraction_mode='layout')
    if not re.search(rf'^\s*{re.escape(section)}\s*(?:报告期末|期末)按债券品种分类', text, re.M):
        raise ValueError('Original national treasury classification page differs: ' + path.name)
    (amount, percent), = TREASURY.findall(text)
    value, printed = num(amount), D(percent)
    if pct(value, nav) != printed:
        raise ValueError('National treasury ratio disagrees with the official fund NAV: ' + path.name)
    return value, printed

def june_inputs(quarter, archived, aliases):
    funds = {}
    for code, path, capture in quarter['source_pdfs']():
        if code not in GOVERNMENT:
            continue
        snapshot = quarter['june_fund'](code, path, capture, {})
        scope = archived[code]
        nav = snapshot['nav']
        page = JUNE_CATEGORY_PAGES[code]
        total, printed_percent = treasury_amount(path, page, '7.5', nav)
        grouped = quarter['primary_entities'](snapshot['positions'], code, nav, aliases, {})
        expected = {row['id']: row['june'] for row in scope['rows'] if row['june'] is not None}
        if (scope['juneSource'] != snapshot['source'] or nav != D(scope['juneNetAssetsCny'])
                or set(grouped) != set(expected)):
            raise ValueError('Original interim report, NAV or position identity differs: ' + code)
        for name, row in grouped.items():
            previous = expected[name]
            if row['fairValueCny'] != D(previous['fairValueCny']) or row['codes'] != previous['codes']:
                raise ValueError('Interim holdings differ from archived parser: ' + name)
        funds[code] = dict(netAssetsCny=nav, governmentValueCny=total, printedGovernmentPct=D(printed_percent),
                           positions=snapshot['positions'], source=dict(snapshot['source'], categoryPdfPage=page))
    return funds


def september_inputs(pilot, coverage, archive_case):
    funds = {}
    for code in GOVERNMENT:
        fund, archived = pilot[code], coverage[code]
        nav = D(fund['net_assets_cny'])
        positions = [dict(row, fair_value_cny=D(row['fair_value_cny'])) for row in fund['positions']]
        source = fund['source']
        full = {**fund, 'net_assets_cny':nav, 'positions':positions}
        verified = archive_case['audit_fund'](full)
        total = verified['mainSleeveTotalByDetailsCny']
        actual = json.loads(json.dumps(verified, default=str))
        if (verified['mainSleeveValueSource'] != 'national_treasury_category'
                or actual != archived or verified['netAssetsCny'] != nav):
            raise ValueError('Quarterly classification differs from original coverage: ' + code)
        page = SEPTEMBER_CATEGORY_PAGES[code]
        original_value, printed = treasury_amount(ROOT / source['path'], page, '5.4', nav)
        if original_value != total:
            raise ValueError('Quarterly report section differs from archived classification: ' + code)
        funds[code] = dict(netAssetsCny=nav, governmentValueCny=total, printedGovernmentPct=printed,
                           positions=positions, source=dict(source, categoryPdfPage=page,
                                                           assetTablePdfPages=verified['assetTablePdfPages']))
    return funds


def position_groups(inputs, identity_by_code, period, prior, prior_key):
    funds, issues = {}, {}
    for code in GOVERNMENT:
        row = inputs[code]
        nav, total = row['netAssetsCny'], row['governmentValueCny']
        positions = row['positions']
        named = sum((item['fair_value_cny'] for item in positions), ZERO)
        if len(positions) != 5 or not ZERO < named <= total:
            raise ValueError('Expected five reconciled treasury security lines: ' + code)
        close_value(named / nav, prior[code][prior_key], f'{period} {code} disclosed NAV share')
        weight = WEIGHTS[code]
        funds[code] = dict(source=row['source'], fundNavCny=nav, portfolioWeight=weight,
                           governmentFairValueCny=total, governmentPrintedNavPct=row['printedGovernmentPct'],
                           namedFairValueCny=named, unnamedGovernmentFairValueCny=total - named,
                           governmentFundNavFraction=total / nav, namedFundNavFraction=named / nav,
                           namedGovernmentCoverage=named / total, governmentPortfolioFraction=weight * total / nav,
                           namedPortfolioFraction=weight * named / nav)
        for holding in positions:
            symbol, fair = holding['code'], holding['fair_value_cny']
            identity, market = identity_by_code[symbol]
            end = date.fromisoformat(identity['END_DATE'])
            if not date.fromisoformat(identity['START_DATE']) <= period < end:
                raise ValueError('Bond issue life conflicts with filing date: ' + symbol)
            name = identity['BOND_FULL']
            code_proof = ROOT / identity['source']
            issue = issues.setdefault(name, dict(id='GB:' + name, name=name, maturity=end.isoformat(),
                exchangeCode=identity['BOND_CODE'], interbankCode=identity['BANK_CODE'], identityPath=identity['source'],
                identitySha256=sha(code_proof), portfolioFraction=ZERO, byMarket={}, byFund={}))
            contribution = weight * fair / nav
            holder = issue['byFund'].setdefault(code, dict(portfolioFraction=ZERO, positions=[]))
            holder['positions'].append(dict(code=symbol, market=market, rank=holding['disclosure_rank'],
                fairValueCny=fair, fundNavFraction=fair / nav, portfolioFraction=contribution))
            holder['portfolioFraction'] += contribution
            issue['portfolioFraction'] += contribution
            issue['byMarket'][market] = issue['byMarket'].get(market, ZERO) + contribution
    government = sum((row['governmentPortfolioFraction'] for row in funds.values()), ZERO)
    named = sum((row['namedPortfolioFraction'] for row in funds.values()), ZERO)
    close_value(sum((row['portfolioFraction'] for row in issues.values()), ZERO), named, str(period) + ' issue totals')
    highest = sorted(issues.values(), key=lambda item:(-item['portfolioFraction'], item['id']))
    return dict(periodEnd=str(period), funds=funds, governmentPortfolioFraction=government,
                namedPortfolioFraction=named, unnamedGovernmentPortfolioFraction=government - named,
                namedGovernmentCoverage=named / government, securityRows=15, namedIssueCount=len(highest),
                repeatedAcrossFundCount=sum(len(row['byFund']) > 1 for row in highest),
                largestNamedIssue=dict(id=highest[0]['id'], portfolioFraction=highest[0]['portfolioFraction']),
                fullPortfolioDurationYears=None, fullCrossFundOverlap=None, issues=highest)


def run():
    quarter = run_path(str(QUARTER / 'reproduce.py'))
    coverage_audit = run_path(str(COVERAGE / 'reproduce.py'))
    old = checked(QUARTER / 'results.json')
    latest = checked(PILOT)
    coverage = checked(COVERAGE / 'coverage.json')
    if (old['junePeriodEnd'] != '2026-06-30' or old['septemberPeriodEnd'] != '2026-09-30'
            or coverage['periodEnd'] != old['septemberPeriodEnd'] or latest['period_end'] != old['septemberPeriodEnd']
            or {key: D(value) for key, value in latest['portfolios']['government_duration']['weights'].items()} != WEIGHTS):
        raise ValueError('The original portfolio definition or report period changed')
    source_identities = identity_records(quarter)
    aliases = {code: item[0]['BOND_FULL'] for code, item in source_identities.items()}
    archived = old['funds']
    june = position_groups(june_inputs(quarter, archived, aliases), source_identities,
                           date.fromisoformat(old['junePeriodEnd']), archived, 'juneCoverage')
    september = position_groups(september_inputs(latest['funds'], coverage['funds'], coverage_audit), source_identities,
                                date.fromisoformat(old['septemberPeriodEnd']), archived, 'septemberCoverage')
    changes = {field: september[field] - june[field] for field in (
        'governmentPortfolioFraction', 'namedPortfolioFraction', 'unnamedGovernmentPortfolioFraction',
        'namedGovernmentCoverage')}
    return dict(schemaVersion=1, scope='disclosed_national_treasury_exposure_by_same_official_issue',
                weights=WEIGHTS, archivedInputs={path.relative_to(ROOT).as_posix(): digest for path, digest in PINS.items()},
                periods=[june, september], septemberMinusJune=changes,
                juneSameDayIndependentBondValuation=None, exactTradeDatesBetweenPeriods=None,
                sovereignHoldingsInOtherEtfs=None)


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--check', action='store_true')
    args = cli.parse_args()
    output = HERE / 'results.json'
    result = run()
    checked_at = read(output)['checkedAt'] if args.check else datetime.now(timezone.utc).isoformat()
    for fund in result['periods'][0]['funds'].values():
        if instant(fund['source']['requestedAt']) > instant(checked_at):
            raise ValueError('Study verification precedes an original request')
    payload = (json.dumps(dict(checkedAt=checked_at, **result), default=str, ensure_ascii=False, indent=2) + '\n').encode()
    if args.check:
        if payload != output.read_bytes():
            raise ValueError('Government bond results archive differs from independently verified originals')
        print('PASS 6 original filings, 30 security rows, and two fixed-allocation portfolio coverage reconciliations')
    else:
        sys.stdout.buffer.write(payload)
