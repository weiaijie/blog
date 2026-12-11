"""Verify four official 2026 interim domestic equity ledgers and fixed-weight overlap."""
from datetime import UTC, datetime
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

QUARTER_DIR = ROOT/'reports/2026-12-11-etf-holdings-quarter-change'
PRIOR = QUARTER_DIR/'results.json'
PRIOR_SHA = '17ee99a1da3a00bd7a55daa5c56baacf7746efc794b977e01d4b4349f94e9b29'
BASE_RECEIPTS = QUARTER_DIR/'holdings-h1-baseline/requests.json'
CANDIDATE_RECEIPTS = ROOT/'reports/2026-12-11-etf-tracking-disclosures/sources/requests.json'
CODES = ('510300','510500','512100','510880')
ROLES = ('index','active')
MONEY = r'([\d,]+\.\d{2})'
INDUSTRY_TOTAL = re.compile(r'合\s*计\s+'+MONEY+r'\s+[\d.]+')
STOCK_ASSET_TOTAL = re.compile(r'其\s*中\s*[：:]\s*股\s*票\s+'+MONEY+r'\s+[\d.]+')


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def fund_record(code, reference, extract):
    original = dict(reference['juneSource'])
    original['priorTopHoldingsPages'] = original.pop('holdingsPages')
    path = ROOT/original['path']
    receipt_file = BASE_RECEIPTS if code == '510300' else CANDIDATE_RECEIPTS
    receipt_key = 'interim_510300' if code == '510300' else code+'_interim2026'
    (receipt,) = (r for r in read(receipt_file) if r['name'] == receipt_key)
    assert digest(path) == original['sha256'] == receipt['sha256']
    assert path.stat().st_size == receipt['bytes'] and receipt['status'] == 200
    assert original['url'] == receipt['url'] == (receipt.get('final_url') or receipt['effective_url'])
    assert original['requestedAt'] == receipt['requested_at_utc']

    pdf = PdfReader(path)
    pages = [page.extract_text() for page in pdf.pages]
    assert re.search(r'基金(?:主)?代码'+code, ''.join(''.join(pages[:6]).split()))
    cover = ''.join(pages[0].split())
    assert '2026年中期报告' in cover and re.search(r'2026年0?6月30日', cover)
    nav = extract['num'](extract['STATS'].search(pages[original['navPage']-1]).group(1))
    assert nav == D(reference['juneNetAssetsCny'])
    text = '\n'.join(extract['clean_page'](page) for page in pages[4:])
    section = extract['section']
    holdings, summaries = {}, {}
    for role, positions, industries in zip(ROLES,(('7.3.1','7.3.2'),('7.3.2','7.4')),
                                          (('7.2.1','7.2.2'),('7.2.2','7.2.3')),strict=True):
        table = section(text,*positions)
        # The last index row on page 67 of the 512100 filing wraps the rank as "1,00" and "0".
        table = re.sub(r'^1,00[ \t]*\n0(?=[ \t]+603376\b)', '1000', table, flags=re.M)
        lines = extract['DOMESTIC_LINE'].findall(table)
        parsed = extract['line_positions']('\n'.join(lines),nav,'CN',len(lines))
        assert len({row['code'] for row in parsed}) == len(parsed)
        holdings[role] = {row['code']:row for row in parsed}
        (subtotal,) = INDUSTRY_TOTAL.findall(section(text,*industries))
        total = sum(row['fair_value_cny'] for row in parsed)
        assert total == extract['num'](subtotal)
        summaries[role] = dict(rows=len(parsed), fairValueCny=total, industryFairValueCny=total,
                               fundNavFraction=total/nav)

    assets_section = section(text,'7.1','7.2')
    (book_stock,) = STOCK_ASSET_TOTAL.findall(assets_section)
    book = extract['num'](book_stock)
    total = sum(row['fairValueCny'] for row in summaries.values())
    clean_assets = ''.join(assets_section.split())
    includes_lieu = '股票投资项含可退替代款估值增值' in clean_assets
    excludes_lieu = '股票投资不包括可退替代款估值增值' in clean_assets
    assert includes_lieu != excludes_lieu
    return dict(netAssetsCny=nav,equitySections=summaries,allDisclosedStockFairValueCny=total,
                assetTableStockFairValueCny=book,assetTableMinusSecurityRowsCny=book-total,
                assetTableIncludesRefundableSubstitutionValuation=includes_lieu,
                source=dict(**original, requestReceipt=receipt_file.relative_to(ROOT).as_posix(),
                            requestName=receipt_key,firstPublishedAt=None,receivedAt=None)),holdings


def overlap(weights,funds,holdings,roles):
    selected = {}
    for fund_code, position_groups in holdings.items():
        entities = {}
        for role in roles:
            for security,row in position_groups[role].items():
                item = entities.setdefault(security,dict(name=row['name'],fairValueByRole={}))
                item['fairValueByRole'][role] = row['fair_value_cny']
        selected[fund_code] = entities
    first, second = (selected[code] for code in CODES[:2])
    results = []
    for security in first.keys() & second.keys():
        pieces = {}
        for code in CODES[:2]:
            holding = selected[code][security]
            amounts = holding['fairValueByRole']
            fraction = sum(amounts.values())/funds[code]['netAssetsCny']
            pieces[code] = dict(fairValueByRole=amounts,fundNavFraction=fraction,portfolioFraction=weights[code]*fraction)
        values = [row['portfolioFraction'] for row in pieces.values()]
        results.append(dict(code=security,name=first[security]['name'],byFund=pieces,
                            portfolioFraction=sum(values),matchedLowerFraction=min(values)))
    results.sort(key=lambda row:(-row['portfolioFraction'],row['code']))
    both_active = sum(all('active' in v['fairValueByRole'] for v in r['byFund'].values()) for r in results)
    return dict(roles=list(roles),count=len(results),bothActiveCount=both_active,
                repeatedKnownExposure=sum((r['portfolioFraction'] for r in results),D(0)),
                matchedLowerExposure=sum((r['matchedLowerFraction'] for r in results),D(0)),rows=results)


def build(checked_at):
    assert digest(PRIOR) == PRIOR_SHA
    prior = read(PRIOR)
    assert prior['junePeriodEnd'] == '2026-06-30'
    extract = run_path(QUARTER_DIR/'reproduce.py')
    weights = {code:D(value) for code,value in prior['portfolios']['domestic_equity']['weights'].items()}
    assert weights == {'510300':D('0.25'),'510500':D('0.25'),'511010':D('0.50')}
    funds, holdings = {}, {}
    for code in CODES:
        funds[code],holdings[code] = fund_record(code,prior['funds'][code],extract)
    target = {code:holdings[code] for code in CODES[:2]}
    return dict(schemaVersion=1,periodEnd='2026-06-30',checkedAt=checked_at,
                scope='official_interim_domestic_direct_equity_by_investment_role',
                referenceStudy=dict(path=PRIOR.relative_to(ROOT).as_posix(),sha256=PRIOR_SHA),
                funds=funds,portfolio=dict(weights=weights,indexOnly=overlap(weights,funds,target,('index',)),
                                           allNamedEquity=overlap(weights,funds,target,ROLES)))


if __name__ == '__main__':
    archived = HERE/'results.json'
    check = sys.argv[1:] == ['--check']
    result = build(read(archived)['checkedAt'] if check else None)
    if not check:
        result['checkedAt'] = datetime.now(UTC).isoformat(timespec='microseconds')
    payload = (json.dumps(result,ensure_ascii=False,indent=2,default=str)+'\n').encode()
    if check:
        assert payload == archived.read_bytes()
        print('PASS: four official interim filings, classified stock totals and fixed-weight security overlap')
    else:
        sys.stdout.buffer.write(payload)
