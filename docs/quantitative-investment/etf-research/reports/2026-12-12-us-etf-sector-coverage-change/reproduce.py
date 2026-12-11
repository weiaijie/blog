"""Reconcile and compare the reporting categories of two US-market ETF filings."""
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
QUARTER_CHANGE = ROOT / 'reports/2026-12-11-etf-holdings-quarter-change/results.json'
WEIGHTS = {'513500': Decimal('0.25'), '513100': Decimal('0.25'), '511010': Decimal('0.50')}
FILINGS = {
    '2026-06-30': ('june', {'513500': (7, 41, 41), '513100': (7, 39, 39)}),
    '2026-09-30': ('september', {'513500': (3, 7, 8), '513100': (4, 12, 13)}),
}
DISPLAY_NAMES = {
    '能源': '能源', '公用事业': '公用事业', '房地产': '房地产', '原材料': '材料',
    '工业': '工业', '非日常生活消费品': '非必需消费品', '日常消费品': '必需消费品',
    '医疗保健': '保健', '金融': '金融', '信息技术': '信息技术',
    '电信业务': '通信服务', '通讯业务': '通信服务',
}
CLASSIFICATIONS = {
    '513500': '彭博提供的国际通用行业分类标准',
    '513100': '全球行业分类标准',
}
NUMBER = r'[0-9,]+\.\d{2}'


def number(raw):
    return Decimal('0.00' if raw == '-' else raw.replace(',', ''))


def one(pattern, text):
    values = re.findall(pattern, text, re.M)
    if len(values) != 1:
        raise ValueError(f'Expected one matching filing row: {pattern} ({len(values)} found)')
    return values[0]


def canon(value):
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f'Cannot encode {type(value)}')


def validate_rounded_amount(amount, nav, percent, context):
    if abs(amount * 100 / nav - percent) >= Decimal('0.005'):
        raise ValueError(f'Fund NAV percentage does not reconcile: {context}')


def filed_fund(code, source, pages, prior_nav):
    path = ROOT / source['path']
    if sha256(path.read_bytes()).hexdigest() != source['sha256']:
        raise ValueError(f'Filing digest differs: {path}')
    filing = PdfReader(path)
    nav_page, market_page, sector_page = pages
    nav = number(one(rf'期末基金资产净值\s+({NUMBER})', filing.pages[nav_page-1].extract_text()))
    if nav != number(prior_nav):
        raise ValueError(f'Fund NAV differs from published extraction: {code}')
    market = filing.pages[market_page-1].extract_text()
    market_amount, market_percent = map(number, one(rf'^\s*美国\s+({NUMBER})\s+({NUMBER})[ \t]*$', market))
    validate_rounded_amount(market_amount, nav, market_percent, code + '/美国')
    sector = filing.pages[sector_page-1].extract_text()
    relative_start = sector.index('行业类别')
    relative_end = sector.index('注：以上分类', relative_start)
    source_note = sector[relative_end:].splitlines()[0].strip()
    if CLASSIFICATIONS[code] not in source_note:
        raise ValueError(f'Original classification scope differs: {code}')
    if code == '513100' and ('GICS' not in source_note
                             or not re.search(r'未持有积极(?:权益投资|投资的股票及存托凭证)', sector)):
        raise ValueError('Index-only US sleeve requires a separate check of active equity')
    industry_rows = sector[relative_start:relative_end]
    total, total_percent = map(number, one(rf'^\s*合计\s+({NUMBER})\s+({NUMBER})[ \t]*$', industry_rows))
    rows = {}
    for reported, fair_value, reported_percent in re.findall(
        rf'^\s*([\u4e00-\u9fa5]+)\s+({NUMBER}|-)\s+({NUMBER}|-)[ \t]*$', industry_rows, re.M
    ):
        if reported == '合计':
            continue
        label = DISPLAY_NAMES[reported]
        amount, percent = number(fair_value), number(reported_percent)
        if label in rows:
            raise ValueError(f'Duplicate normalized label: {code}/{label}')
        validate_rounded_amount(amount, nav, percent, f'{code}/{label}')
        rows[label] = dict(reportedLabel=reported, fairValueCny=amount, fundNavFraction=amount/nav,
                           portfolioNavFraction=amount/nav*WEIGHTS[code])
    if (len(rows) != 11 or sum(row['fairValueCny'] for row in rows.values()) != market_amount
            or total != market_amount or total_percent != market_percent):
        raise ValueError(f'Sector rows do not sum to the official US-market total: {code}')
    return dict(source={key: source[key] for key in ('path','url','sha256')}, netAssetsCny=nav,
                reportPages=dict(netAssets=nav_page, listedMarket=market_page, sectors=sector_page),
                classificationNote=source_note, listedMarket='US', marketFairValueCny=market_amount,
                marketFundNavFraction=market_amount/nav, industries=rows)


def build():
    prior = json.loads(QUARTER_CHANGE.read_bytes())['funds']
    periods = {}
    for day, (key, inputs) in FILINGS.items():
        funds = {
            code: filed_fund(code, prior[code][key+'Source'], pages, prior[code][key+'NetAssetsCny'])
            for code, pages in inputs.items()
        }
        market_fraction = sum(WEIGHTS[code] * fund['marketFundNavFraction'] for code,fund in funds.items())
        portfolio = {}
        for label in sorted(set(DISPLAY_NAMES.values())):
            parts = {code: fund['industries'][label]['portfolioNavFraction'] for code,fund in funds.items()}
            contribution = sum(parts.values())
            portfolio[label] = dict(portfolioNavFraction=contribution, usListedStockFraction=contribution/market_fraction,
                                    portfolioNavFractionByFund=parts)
        if abs(sum(row['portfolioNavFraction'] for row in portfolio.values()) - market_fraction) > Decimal('1e-25'):
            raise ValueError('Sector investment sum differs from its US market exposure')
        periods[day] = dict(funds=funds, portfolioUSListedDirectStockFraction=market_fraction,
                            portfolioIndustryReportedLabelAlignment=portfolio)

    first, second = periods.values()
    change = {}
    for label, before in first['portfolioIndustryReportedLabelAlignment'].items():
        after = second['portfolioIndustryReportedLabelAlignment'][label]
        change[label] = {key: (after[field] - before[field]) * 100 for key,field in (
            ('portfolioNavPercentagePoints','portfolioNavFraction'), ('usListedStockPercentagePoints','usListedStockFraction')
        )}
    return dict(schemaVersion=1, scope='official_us_listed_fund_sector_labels_two_periods', sampleWeights=WEIGHTS,
                classificationEquivalenceVerified=None, fullCrossFundIssuerOverlapSeptember=None,
                issuerDomicileAndRevenueGeography=None, periods=periods, septemberMinusJune=change)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument('--check', action='store_true')
    action.add_argument('--record', action='store_true')
    args = p.parse_args()
    results = HERE / 'results.json'
    rebuilt = build()
    if args.record:
        rebuilt['checkedAt'] = datetime.now(timezone.utc).isoformat()
        with results.open('x', encoding='utf-8', newline='\n') as handle:
            handle.write(json.dumps(rebuilt, default=canon, ensure_ascii=False, indent=2) + '\n')
    else:
        sealed = json.loads(results.read_bytes())
        if datetime.fromisoformat(sealed.pop('checkedAt')).tzinfo is None:
            raise ValueError('Study check time must include time zone')
        if sealed != json.loads(json.dumps(rebuilt, default=canon)):
            raise ValueError('Rebuilt report differs from sealed comparison')
    print(f'PASS: 4 official filings and 44 industry rows, {sha256(results.read_bytes()).hexdigest()}')


if __name__ == '__main__':
    main()
