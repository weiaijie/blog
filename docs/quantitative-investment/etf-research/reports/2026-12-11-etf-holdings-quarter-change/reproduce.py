"""Compare consistent top disclosed positions in the June and September filings."""
from decimal import Decimal as D
import json
from pathlib import Path
import re
import sys

from pypdf import PdfReader

from etf_expansion_holdings import (
    AH_KEYS, CN_EQUITY, EXAMPLE_PORTFOLIOS, GOVERNMENT, HK_EQUITY, US_EQUITY,
    bond_identities, line_positions, position, section,
)
from etf_research.publication import read, sha, verify_bundle
from market_holdings import NUMBER, num

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = HERE/'holdings-h1-baseline'
ALIASES = HERE/'holdings-h1-identities'
ISSUER = HERE/'holdings-huahong'
TRACKING = ROOT/'reports/2026-12-11-etf-tracking-disclosures'
Q3 = ROOT/'reports/2026-12-11-etf-holdings-pilot/holdings.json'
Q3_SHA = 'c926413196c7a1cd5381dd272d6f9873239f2d78892b4474fa2beef32063227a'
STATS = re.compile(r'期末基金资产净值\s*([\d,]+\.\d{2})')
DOMESTIC_LINE = re.compile(
    r'^[ \t]*\d+[ \t]+[A-Za-z0-9]+[ \t]+.+?[ \t]+[\d,]+[ \t]+[\d,]+\.\d{2}[ \t]+\d+\.\d{2}[ \t]*$',
    re.M,
)
US_MARKET = r'(?:纳\s*斯\s*达\s*克(?:\s*交\s*易\s*所?)?|纽\s*约\s*证\s*券\s*交\s*易\s*所)\s*美\s*国'
HK_MARKET = r'香港联合交易所中国香港'
NAMES = {
    'INTC':'英特尔', 'LLY':'礼来', '01347':'华虹半导体', 'AVGO':'博通',
}
H1_TICKERS = {
    '513500': ('NVDA','AAPL','GOOGL','GOOG','MSFT','AMZN','AVGO','MU','META','TSLA','LLY'),
    '513100': ('NVDA','AAPL','GOOGL','GOOG','MU','MSFT','AMD','AMZN','TSLA','INTC','AVGO'),
    '159920': ('00005','00700','09988','00939','01299','01398','00941','00388','03690','00981'),
    '513180': ('00981','00700','09999','03690','09988','01211','01810','01347','00992','09618'),
}


def sealed_rows(folder):
    verify_bundle(folder)
    return {record['name']:record for record in read(folder/'requests.json')}


def source_pdfs():
    responses = sealed_rows(BASE)
    base_catalog = read(BASE/'selection.json')
    disclosures = read(TRACKING/'disclosures.json')['funds']
    by_name = {row['name']:row for row in read(TRACKING/'sources'/'requests.json')}
    for code, source in base_catalog.items():
        name = 'interim_'+code
        receipt = responses[name]
        path = BASE/(name+'.body')
        if (receipt['status'] != 200 or receipt['url'] != source['url']
                or receipt['url'] != receipt['final_url'] or receipt['sha256'] != sha(path)):
            raise ValueError('Base ETF interim filing capture differs: '+code)
        yield code, path, dict(source, requestedAt=receipt['requested_at_utc'])
    for code, fund in disclosures.items():
        filed = fund['interim2026']
        name = code+'_interim2026'
        path = TRACKING/'sources'/(name+'.body')
        receipt = by_name[name]
        if (filed['sourceSha256'] != sha(path)
                or filed['sourceUrl'] != receipt['url'] or receipt['sha256'] != filed['sourceSha256']):
            raise ValueError('Candidate interim filing changed: '+code)
        yield code,path,dict(url=filed['sourceUrl'],publishedDate=filed['publishedDate'],
                             requestedAt=filed['requestStartedAtUtc'])


def clean_page(content):
    lines = content.strip().splitlines()
    if lines and re.search(r'2026\s*年中期报告',lines[0]):
        lines.pop(0)
        if lines and re.fullmatch(r'[3-9]\d|1\d\d',lines[0].strip()):
            lines.pop(0)
    if lines and re.fullmatch(r'(?:第\s*)?\d+(?:\s*页\s*共\s*\d+\s*页)?',lines[-1].strip()):
        lines.pop()
    return '\n'.join(lines)


def read_overseas(code, text, nav, names):
    if code == '159920':
        table = text.rsplit('所有权益投资明细',1)[1].split('注：所用证券代码',1)[0]
    elif code == '513500':
        table = section(text,'7.4','7.5')
    elif code == '513100':
        table = section(text,'7.4.1','7.4.2')
    else:
        table = section(text,'7.4.1','7.5')
    compact = ''.join(table.split())
    symbols = H1_TICKERS[code]
    us = code in US_EQUITY
    identifiers = (re.findall(r'([A-Z][A-Z0-9./]{0,8})\s+US\s',table) if us
                   else re.findall(r'(\d{5})'+HK_MARKET,compact))
    if tuple(identifiers[:len(symbols)]) != symbols:
        raise ValueError(f'Disclosed leading securities differ for {code}: {identifiers[:len(symbols)]}')
    rows = []
    for rank,symbol in enumerate(symbols,1):
        ticker = re.escape(symbol)
        if us:
            matches = re.findall(ticker+r'\s+US\s+'+US_MARKET+r'\s+([\d,]+(?:\.\d{2})?)\s+'
                                 +NUMBER+r'\s+(\d{1,2}\.\d{2})',table)
        else:
            matches = re.findall(ticker+HK_MARKET+NUMBER+NUMBER+r'(\d{1,2}\.\d{2})',compact)
        if len(matches)!=1:
            raise ValueError(f'Ambiguous disclosure value for {code} {symbol}')
        quantity,fair,reported = map(num,matches[0])
        rows.append(position(symbol,names[symbol],quantity,fair,reported,nav,'US' if us else 'HK',rank))
    return rows


def june_fund(code,path,receipt,names):
    if not path.read_bytes().startswith(b'%PDF-'):
        raise ValueError('Expected official PDF: '+code)
    pages = [page.extract_text() for page in PdfReader(path).pages]
    first = ''.join(''.join(pages[:6]).split())
    if not re.search(r'2026年0?6月30日',first) or not re.search(r'基金(?:主)?代码'+code,first):
        raise ValueError('Fund identity or interim date differs: '+code)
    text = '\n'.join(clean_page(content) for content in pages[4:])
    proved = [(i+1,num(values[0])) for i,content in enumerate(pages)
              if (values := STATS.findall(content))]
    (nav_page,nav), = proved
    if code in CN_EQUITY:
        table,market,n = section(text,'7.3.1','7.3.2'),'CN',10
    elif code in GOVERNMENT:
        table,market,n = section(text,'7.6','7.7'),'CN',5
    elif code in (*US_EQUITY,*HK_EQUITY):
        positions = read_overseas(code,text,nav,names)
        table = None
    else:
        table,market,n = section(text,'7.8','7.9'),'SGE',1
    if table is not None:
        rows = DOMESTIC_LINE.findall(table)
        positions = line_positions('\n'.join(rows[:n]),nav,market,n)
    page_codes = []
    for row in positions:
        candidates = [i+1 for i,p in enumerate(pages[nav_page:],nav_page)
                      if row['code'] in p and f"{row['fair_value_cny']:,.2f}" in ''.join(p.split())]
        if not candidates:
            raise ValueError('Could not locate holding value on original page: '+code+' '+row['code'])
        page_codes.append(candidates[0])
    return dict(nav=nav,positions=positions,source=dict(**receipt,sha256=sha(path),
                path=path.relative_to(ROOT).as_posix(),navPage=nav_page,holdingsPages=sorted(set(page_codes))))


def identities():
    old, _ = bond_identities()
    for name,row in sealed_rows(ALIASES).items():
        if not name.startswith('identity_'):
            continue
        file = ALIASES/(name+'.body')
        issue, = read(file)['result']
        if (row['status'] != 200 or sha(file)!=row['sha256'] or issue['ISSUE_OWNER']!='财政部'
                or name != 'identity_'+issue['BOND_CODE']):
            raise ValueError('Unverified official sovereign bond mapping')
        for code in (issue['BOND_CODE'],issue['BANK_CODE']):
            existing = old.setdefault(code,issue['BOND_FULL'])
            if existing != issue['BOND_FULL']:
                raise ValueError('Duplicate bond code with conflicting issuer')
    return old


def repeat_aliases():
    record = sealed_rows(ISSUER)['hua_hong_issuer_alias']
    source = ISSUER/'hua_hong_issuer_alias.body'
    text = ''.join(PdfReader(source).pages[0].extract_text().split())
    if (record['status']!=200 or record['sha256']!=sha(source) or '证券代码：688347' not in text
            or '港股代码：01347' not in text or '华虹宏力半导体有限公司' not in text):
        raise ValueError('Company class mapping lacks its issuer source')
    return {**AH_KEYS,('CN','688347'):'AH:688347',('HK','01347'):'AH:688347'}


def primary_entities(positions, code, nav, issues, aliases):
    grouped = {}
    for row in positions:
        if row.get('role')!='primary':
            continue
        market,symbol = row['market'],row['code']
        if code in GOVERNMENT:
            name = issues[symbol]
            key = 'GB:'+name
        elif market == 'US' and symbol in ('GOOG','GOOGL'):
            key,name = 'US:Alphabet','Alphabet'
        else:
            key,name = aliases.get((market,symbol),f'{market}:{symbol}'),row['name']
        row_value = D(row['fair_value_cny'])
        item = grouped.setdefault(key,dict(name=name,codes=[],fairValueCny=D(0)))
        item['codes'].append(symbol)
        item['fairValueCny'] += row_value
    for data in grouped.values():
        data['navFraction'] = data['fairValueCny']/nav
    return grouped


def compare_rows(june, september):
    result = []
    for identity in sorted(june.keys() | september.keys()):
        left,right = june.get(identity),september.get(identity)
        both = left is not None and right is not None
        result.append(dict(id=identity,name=(right or left)['name'],june=left,september=right,
                           change=(right['navFraction']-left['navFraction']) if both else None))
    return sorted(result,key=lambda row:-max((x['navFraction'] for x in (row['june'],row['september']) if x)))


def portfolio_groups(funds, weights):
    groups = {}
    coverage = {}
    for code,weight in weights.items():
        for key,item in funds[code].items():
            case = groups.setdefault(key,dict(name=item['name'],byFund={}))
            case['byFund'][code] = D(weight)*item['navFraction']
        coverage[code] = D(weight)*sum((p['navFraction'] for p in funds[code].values()),D(0))
    for record in groups.values():
        record['navFraction'] = sum(record['byFund'].values())
    if abs(sum(p['navFraction'] for p in groups.values())-sum(coverage.values())) > D('1e-24'):
        raise ValueError('Portfolio parts fail to reconcile to published coverage')
    repeated = {key:item for key,item in groups.items() if len(item['byFund'])>1}
    return dict(coverage=sum(coverage.values()),byFund=coverage,repeated=repeated)


def audit():
    if sha(Q3)!=Q3_SHA:
        raise ValueError('September disclosure result changed')
    newer = read(Q3)['funds']
    names = dict(NAMES)
    names.update({row['code']:row['name'] for f in newer.values() for row in f['positions'] if row['market'] in ('US','HK')})
    old = {code:june_fund(code,path,receipt,names) for code,path,receipt in source_pdfs()}
    if set(old)!=set(newer):
        raise ValueError('Interim and third quarter fund coverage differ')
    bonds,aliases = identities(),repeat_aliases()
    june,september,funds = {},{},{}
    for code,previous in old.items():
        current = newer[code]
        left,right = primary_entities(previous['positions'],code,previous['nav'],bonds,aliases),primary_entities(
            current['positions'],code,D(current['net_assets_cny']),bonds,aliases)
        june[code],september[code] = left,right
        funds[code] = dict(kind=current['kind'],juneSource=previous['source'],septemberSource=current['source'],
                           juneNetAssetsCny=previous['nav'],septemberNetAssetsCny=D(current['net_assets_cny']),
                           juneCoverage=sum(p['navFraction'] for p in left.values()),
                           septemberCoverage=sum(p['navFraction'] for p in right.values()),rows=compare_rows(left,right))
    weights = {
        **EXAMPLE_PORTFOLIOS,
        'domestic_equity':{'510300':'0.25','510500':'0.25','511010':'0.50'},
        'mainland_hong_kong':{'510500':'0.25','513180':'0.25','511010':'0.50'},
    }
    portfolios = {}
    for name,allocation in weights.items():
        left,right = portfolio_groups(june,allocation),portfolio_groups(september,allocation)
        portfolios[name] = dict(weights=allocation,juneCoverage=left['coverage'],septemberCoverage=right['coverage'],
                                juneCoverageByFund=left['byFund'],septemberCoverageByFund=right['byFund'],
                                juneRepeated=len(left['repeated']),septemberRepeated=len(right['repeated']),
                                repeated=compare_rows(left['repeated'],right['repeated']))
    return dict(schemaVersion=1,scope='disclosed_primary_position_snapshots',
                junePeriodEnd='2026-06-30',septemberPeriodEnd='2026-09-30',
                septemberSourceSha256=Q3_SHA,funds=funds,portfolios=portfolios)


if __name__=='__main__':
    raw = json.dumps(audit(),ensure_ascii=False,indent=2,default=str,allow_nan=False)+'\n'
    sys.stdout.buffer.write(raw.encode())
