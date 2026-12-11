"""Reconcile the complete direct US equity rows to two official ETF interim reports."""
import argparse
from datetime import UTC, datetime
from decimal import Decimal as D, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import sys

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
PRIOR_DIR = ROOT / 'reports/2026-12-11-etf-holdings-quarter-change'
PRIOR = PRIOR_DIR / 'results.json'
PRIOR_SHA = '17ee99a1da3a00bd7a55daa5c56baacf7746efc794b977e01d4b4349f94e9b29'
CANDIDATE_RECEIPTS = ROOT / 'reports/2026-12-11-etf-tracking-disclosures/sources/requests.json'
PERIOD_END = '2026-06-30'
FUNDS = {
    '513500': (PRIOR_DIR / 'holdings-h1-baseline/requests.json', 'interim_513500', ('7.4', '7.5'), 500),
    '513100': (CANDIDATE_RECEIPTS, '513100_interim2026', ('7.4.1', '7.4.2'), 102),
}
MONEY = r'[\d,]+\.\d{2}'
MARKET_TOTAL = re.compile(rf'(?m)^美国\s+({MONEY})\s+(\d+\.\d{{2}})[ \t]*$')
VALUE_ROW = re.compile(
    rf'美国\s+([\d,]+(?:\.\d{{2}})?)\s+({MONEY})\s+(\d+\.\d{{2}})(?=\s|GOOG\s+US|$)'
)
TICKER = re.compile(r'([A-Z][A-Z0-9./-]{0,9})\s+US\b')
# A few extraction page breaks put the end of the exchange name on the next page.
EXCHANGE_TEXT = {
    '纳斯达克交易所', '纳斯达克交易', '纳斯达克', '纳斯达',
    '纽约证券交易所', '纽约证券交易', '纽约证', '美国证券交易所', '巴兹全球市场',
}


def read(path):
    return json.loads(path.read_bytes())


def number(value):
    return D(value.replace(',', ''))


def percent(fraction):
    return (fraction * 100).quantize(D('0.01'), rounding=ROUND_HALF_UP)


def stock_rows(text, nav, weight):
    rows = {}
    start = 0
    for value in VALUE_ROW.finditer(text):
        candidates = list(TICKER.finditer(text, start, value.start()))
        if not candidates:
            raise ValueError('A US holding has no local security code')
        ticker = candidates[-1]
        code = ticker[1]
        exchange = ''.join(text[ticker.end():value.start()].split())
        quantity, amount, reported = map(number, value.groups())
        fraction = amount / nav
        if (exchange not in EXCHANGE_TEXT or code in rows or quantity <= 0 or amount <= 0
                or percent(fraction) != reported):
            raise ValueError(f'US holding fails exchange, identity or amount reconciliation: {code}')
        rows[code] = dict(code=code, quantity=quantity, fairValueCny=amount,
                          reportedNavPercent=reported, navFraction=fraction,
                          portfolioContribution=weight * fraction)
        start = value.end()
    return rows


def source_record(code, original, receipt_file, receipt_name):
    path = ROOT / original['path']
    (receipt,) = (row for row in read(receipt_file) if row['name'] == receipt_name)
    digest = sha256(path.read_bytes()).hexdigest()
    assert digest == original['sha256'] == receipt['sha256']
    assert path.stat().st_size == receipt['bytes'] and receipt['status'] == 200
    assert original['url'] == receipt['url'] == (receipt.get('final_url') or receipt['effective_url'])
    assert original['requestedAt'] == receipt['requested_at_utc']
    return path, dict(url=original['url'], path=original['path'], fundCode=code,
                      publishedDate=original['publishedDate'], requestedAt=original['requestedAt'],
                      firstPublishedAt=None, receivedAt=None, sha256=digest,
                      requestReceipt=receipt_file.relative_to(ROOT).as_posix(), requestName=receipt_name,
                      navPage=original['navPage'], priorTopHoldingsPages=original['holdingsPages'])


def fund_record(code, reference, weight, prior_parser):
    receipt_file, receipt_name, sections, expected_count = FUNDS[code]
    prior_rows = reference['rows']
    path, source = source_record(code, reference['juneSource'], receipt_file, receipt_name)
    pages = [page.extract_text() for page in PdfReader(path).pages]
    front = ''.join(''.join(pages[:6]).split())
    assert re.search(r'基金(?:主)?代码' + code, front)
    assert '2026年中期报告' in front and re.search(r'2026年0?6月30日', front)
    nav = number(prior_parser['STATS'].search(pages[source['navPage'] - 1])[1])
    assert nav == D(reference['juneNetAssetsCny'])

    cleaned_pages = [prior_parser['clean_page'](page) for page in pages[4:]]
    text = '\n'.join(cleaned_pages)
    section = prior_parser['section']
    market_table = section(text, '7.2', '7.3')
    ((market_fair, market_pct),) = MARKET_TOTAL.findall(market_table)
    (market_page,) = (i for i, page in enumerate(pages, 1) if MARKET_TOTAL.search(page))
    market_fair, market_pct = number(market_fair), number(market_pct)
    assert percent(market_fair / nav) == market_pct
    rows = stock_rows(section(text, *sections), nav, weight)
    assert len(rows) == expected_count and sum(row['fairValueCny'] for row in rows.values()) == market_fair
    if code == '513100':
        assert '未持有积极权益投资' in ''.join(section(text, '7.4.2', '7.5').split())
    for entry in (row['june'] for row in prior_rows if row['june']):
        assert sum(rows[code]['fairValueCny'] for code in entry['codes']) == D(entry['fairValueCny'])

    source.update(marketPage=market_page, directEquitySection=sections[0])
    return dict(market='US', netAssetsCny=nav, directEquityCount=len(rows),
                directEquityFairValueCny=market_fair, marketTableFairValueCny=market_fair,
                marketTableNavPercent=market_pct, directEquityNavFraction=market_fair / nav,
                directEquityPortfolioFraction=weight * (market_fair / nav),
                rows=list(rows.values()), source=source)


def paired_securities(funds, prior):
    by_fund = {code: {row['code']: row for row in fund['rows']} for code, fund in funds.items()}
    first, second = by_fund.values()
    top_a, top_b = ({security for row in prior['funds'][code]['rows'] if row['june']
                     for security in row['june']['codes']} for code in funds)
    items = []
    for code in sorted(first.keys() & second.keys()):
        by_code = {fund: rows[code]['portfolioContribution'] for fund, rows in by_fund.items()}
        items.append(dict(code=code, byFund=by_code, portfolioFraction=sum(by_code.values()),
                          matchedLowerFraction=min(by_code.values())))
    items.sort(key=lambda row: (-row['portfolioFraction'], row['code']))
    tops = [row for row in items if row['code'] in top_a and row['code'] in top_b]
    prior_pair = prior['portfolios']['us_equity']
    shares = ('GOOGL', 'GOOG')
    previous_map = next(row for row in prior_pair['repeated'] if row['id'] == 'US:Alphabet')
    alphabet = {row['code']: row['portfolioFraction'] for row in items if row['code'] in shares}
    assert set(alphabet) == set(shares)
    assert abs(sum(alphabet.values()) - D(previous_map['june']['navFraction'])) < D('1e-25')
    return dict(repeatedSecurityCount=len(items), repeatedKnownExposure=sum(row['portfolioFraction'] for row in items),
                matchedLowerExposure=sum(row['matchedLowerFraction'] for row in items), repeatedSecurities=items,
                priorTopHoldingsRepeatedCount=len(tops), priorTopHoldingsIssuerCount=prior_pair['juneRepeated'],
                priorTopHoldingsRepeatedExposure=sum(row['portfolioFraction'] for row in tops),
                priorTopHoldingsMatchedLowerExposure=sum(row['matchedLowerFraction'] for row in tops),
                priorTopHoldingsRepeated=tops,
                confirmedIssuerExample=dict(id='US:Alphabet', bySecurity=alphabet,
                                            portfolioFraction=sum(alphabet.values())),
                indirectHoldings=None, portfolioCompositionFile=None, officialIndexWeights=None)


def reproduce(checked_at):
    assert sha256(PRIOR.read_bytes()).hexdigest() == PRIOR_SHA
    prior = read(PRIOR)
    assert prior['junePeriodEnd'] == PERIOD_END
    weights = {code: D(value) for code, value in prior['portfolios']['us_equity']['weights'].items()}
    assert weights == {'513500': D('0.25'), '513100': D('0.25'), '511010': D('0.50')}
    prior_parser = runpy.run_path(PRIOR_DIR / 'reproduce.py')
    funds = {code: fund_record(code, prior['funds'][code], weights[code], prior_parser) for code in FUNDS}
    portfolio = dict(weights=weights, directEquityPortfolioFraction=sum(
        fund['directEquityPortfolioFraction'] for fund in funds.values()), **paired_securities(funds, prior))
    return dict(schemaVersion=1, periodEnd=PERIOD_END,
                checkedAt=checked_at if checked_at else datetime.now(UTC).isoformat(timespec='microseconds'),
                scope='all_direct_us_market_equity_rows_of_two_disclosed_interim_fund_portfolios',
                referenceStudy=dict(path=PRIOR.relative_to(ROOT).as_posix(), sha256=PRIOR_SHA),
                funds=funds, portfolio=portfolio)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--check', action='store_true')
    args = cli.parse_args()
    archived = HERE / 'results.json'
    evidence = reproduce(read(archived)['checkedAt'] if args.check else None)
    payload = (json.dumps(evidence, ensure_ascii=False, indent=2, default=str) + '\n').encode()
    if args.check:
        if payload != archived.read_bytes():
            raise ValueError('Archived US direct-equity evidence differs')
        print('PASS: 602 official US holding rows, market totals and fixed-weight overlap')
    else:
        sys.stdout.buffer.write(payload)
