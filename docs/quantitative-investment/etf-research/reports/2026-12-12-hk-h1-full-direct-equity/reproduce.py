"""Reconcile all named Hong Kong equities in two 2026 interim reports."""
from datetime import UTC, datetime
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from etf_expansion_holdings import section
from market_holdings import NUMBER, num

DIR = 'reports/2026-12-11-etf-holdings-quarter-change'
PRIOR = DIR + '/results.json'
PRIOR_SHA = '17ee99a1da3a00bd7a55daa5c56baacf7746efc794b977e01d4b4349f94e9b29'
SOURCES = {
    '159920': (DIR + '/holdings-h1-baseline/requests.json', 'interim_159920', 38, 93),
    '513180': ('reports/2026-12-11-etf-tracking-disclosures/sources/requests.json', '513180_interim2026', 39, 31),
}
HK_MARKET = r'香港(?:联合(?:交易(?:所)?)?)?中国香港'
PETROCHINA = (r'PETROCHINACOLTD中国石00857香港中国香' + NUMBER + NUMBER
              + r'(\d{1,2}\.\d{2})油天然气股份有限公司联合交易所港')
COMPANIES = dict(zip(
    ('00241', '00285', '00300', '00700', '00981', '00992', '01024', '01211', '01810',
     '02015', '02382', '03690', '06618', '06690', '09618', '09888', '09961', '09988', '09999'),
    ('阿里健康', '比亚迪电子', '美的集团', '腾讯控股', '中芯国际', '联想集团', '快手', '比亚迪股份',
     '小米集团', '理想汽车', '舜宇光学科技', '美团', '京东健康', '海尔智家', '京东集团', '百度集团',
     '携程集团', '阿里巴巴', '网易'),
))


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def position_page(page):
    lines = page.strip().splitlines()
    if lines and re.search(r'2026\s*年中期报告',lines[0]):
        lines.pop(0)
        if lines and re.fullmatch(r'\d{1,3}',lines[0].strip()):
            lines.pop(0)
    if lines and re.fullmatch(r'(?:第\s*)?\d{1,3}(?:\s*页\s*共\s*\d+\s*页)?',lines[-1].strip()):
        lines.pop()
    return '\n'.join(lines)


def fund_record(code, fund, allocation):
    receipt_file, receipt_name, market_page, expected_rows = SOURCES[code]
    source = fund['juneSource']
    path = ROOT / source['path']
    receipt, = (row for row in read(ROOT / receipt_file) if row['name'] == receipt_name)
    assert digest(path) == source['sha256'] == receipt['sha256']
    assert path.stat().st_size == receipt['bytes'] and receipt['status'] == 200
    assert source['url'] == receipt['url'] == (receipt.get('final_url') or receipt['effective_url'])
    assert source['requestedAt'] == receipt['requested_at_utc'] and source['publishedDate'] == '2026-08-31'
    document = PdfReader(path)
    pages = [page.extract_text() for page in document.pages]
    assert re.search(r'基金(?:主)?代码'+code, ''.join(''.join(pages[:6]).split()))
    cover = ''.join(pages[0].split())
    assert '2026年中期报告' in cover and '2026年6月30日' in cover
    nav_page = source['navPage']
    (nav,) = re.findall(r'期末基金资产净值\s*([\d,]+\.\d{2})', pages[nav_page-1])
    nav = num(nav)
    assert nav == D(fund['juneNetAssetsCny'])

    joined = '\n'.join(position_page(page) for page in pages[4:])
    table = (joined.rsplit('所有权益投资明细',1)[1].split('注：所用证券代码',1)[0] if code == '159920'
             else section(joined,'7.4.1','7.5'))
    compact = ''.join(table.split())
    raw = re.findall(r'(\d{5})'+HK_MARKET+NUMBER+NUMBER+r'(\d{1,2}\.\d{2})',compact)
    if code == '159920':
        # This row's place name wraps past the numeric columns in PDF reading order.
        (petroleum,) = re.findall(PETROCHINA,compact)
        raw.append(('00857',*petroleum))
    holdings = {symbol:num(fair) for symbol, _, fair, _ in raw}
    assert len(holdings) == len(raw) == expected_rows

    market_text = document.pages[market_page-1].extract_text(extraction_mode='layout')
    market = market_text.split('权益投资分布',1)[1].split('行业分类',1)[0]
    (market_total,) = re.findall(r'中国香港\s+([\d,]+\.\d{2})',market)
    assert sum(holdings.values()) == num(market_total)
    fraction = num(market_total)/nav
    rows = [
        dict(code=symbol, fairValueCny=fair, navFraction=fair/nav, portfolioContribution=allocation*fair/nav)
        for symbol,fair in sorted(holdings.items(),key=lambda row:(-row[1],row[0]))
    ]
    return dict(netAssetsCny=nav, market='HK', directEquityCount=len(rows), directEquityFairValueCny=num(market_total),
                marketTableFairValueCny=num(market_total), directEquityNavFraction=fraction,
                directEquityPortfolioFraction=allocation*fraction, rows=rows,
                source=dict(**source, marketPage=market_page, requestReceipt=receipt_file,
                            requestName=receipt_name, firstPublishedAt=None, receivedAt=None))


def current_result(checked_at):
    prior_file = ROOT / PRIOR
    assert digest(prior_file) == PRIOR_SHA
    prior = read(prior_file)
    assert prior['junePeriodEnd'] == '2026-06-30'
    reference = prior['portfolios']['hk_equity']
    weights = {code:D(value) for code,value in reference['weights'].items()}
    assert weights == {'159920':D('0.25'),'513180':D('0.25'),'511010':D('0.50')}
    funds = {code:fund_record(code,prior['funds'][code],weights[code]) for code in SOURCES}
    positions = {code:{row['code']:row['portfolioContribution'] for row in fund['rows']} for code,fund in funds.items()}
    left,right = positions.values()
    shared = []
    for code in left.keys() & right.keys():
        by_fund = {'159920':left[code], '513180':right[code]}
        shared.append(dict(code=code, name=COMPANIES[code], byFund=by_fund,
                           portfolioFraction=sum(by_fund.values()), matchedLowerFraction=min(by_fund.values())))
    shared.sort(key=lambda row:(-row['portfolioFraction'],row['code']))
    restricted = [row['june'] for row in reference['repeated'] if row['june']]
    assert len(restricted) == reference['juneRepeated'] == 4
    return dict(
        schemaVersion=1, periodEnd='2026-06-30', checkedAt=checked_at,
        scope='all_direct_hong_kong_share_rows_of_two_disclosed_interim_fund_portfolios',
        referenceStudy=dict(path=PRIOR,sha256=PRIOR_SHA),
        funds=funds,
        portfolio=dict(weights=weights, directEquityPortfolioFraction=sum(f['directEquityPortfolioFraction'] for f in funds.values()),
                       repeatedSecurityCount=len(shared), repeatedKnownExposure=sum(r['portfolioFraction'] for r in shared),
                       matchedLowerExposure=sum(r['matchedLowerFraction'] for r in shared), repeatedSecurities=shared,
                       priorTopHoldingsRepeatedCount=len(restricted),
                       priorTopHoldingsRepeatedExposure=sum(D(r['navFraction']) for r in restricted),
                       priorTopHoldingsMatchedLowerExposure=sum(min(D(value) for value in r['byFund'].values()) for r in restricted),
                       priorTopHoldingsRepeated=restricted, nestedFundLookthrough=None),
    )


if __name__ == '__main__':
    archived = HERE/'results.json'
    check = sys.argv[1:] == ['--check']
    checked_at = read(archived)['checkedAt'] if check else None
    result = current_result(checked_at)
    if not checked_at:
        result['checkedAt'] = datetime.now(UTC).isoformat(timespec='microseconds')
    payload = (json.dumps(result,ensure_ascii=False,indent=2,default=str)+'\n').encode()
    if check:
        assert payload == archived.read_bytes()
        print('PASS: two official interim filings, all direct Hong Kong equities and portfolio overlap')
    else:
        sys.stdout.buffer.write(payload)
