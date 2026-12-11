"""Reproduce the 2026 Q3 ETF look-through pilot from sealed official reports."""
import argparse
from datetime import date, datetime, timedelta
from decimal import Decimal as D, InvalidOperation
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
from threading import Lock
from urllib.parse import parse_qs, urlsplit

from pypdf import PdfReader

from etf_research.admission import catalog_rows
from etf_research.bond_issues import identity_map
from etf_research.data import verify_manifest
from etf_research.policy_events import TZ, instant
from extract_holdings import extract
from market_evidence import ROOT, SNAPS, evidence, source
from market_holdings import AH, NUMBER, foreign_fund, num, pct, published_row


PERIOD = date(2026, 9, 30)
PUBLICATION = date(2026, 10, 27)
# Read-back of the reconciled quarter evidence, distinct from the PDF request timestamps.
EVIDENCE_READY = instant('2026-12-11T19:03:07.034382+08:00')
CATALOG = '20261211T070555Z-retry-and-fund-catalogs'
REPORTS = '20261211T070616Z-q3-pdf-and-price-retry'
BOND_CAPTURE = '20261211T071058Z-candidate-bond-identities'
OLD_BOND = '2026-11-07-bond-identities-000043'
SEALS = {
    CATALOG: 'cfcb49e10663ba50c169b2734a6736030d6542f9525814d0cea16d3a9514c967',
    REPORTS: '1c02e8c14ac1ce497ecec610ffb6f5dcf32b4f842bb022224346672817d03ae4',
    BOND_CAPTURE: 'b05073130c5b1d02b6fed4b1487745ac5d981f6a5ec30c50418d53438713ad6b',
    OLD_BOND: '659b055ad378b52fcb0dedc786ea6fef3e1b3c8644ef399bdba71a14956adbcf',
}
CN_EQUITY = ('510300', '510500', '512100', '510880')
US_EQUITY = ('513500', '513100')
HK_EQUITY = ('159920', '513180')
GOVERNMENT = ('511010', '511160', '511130')
GOLD = ('518880',)
CANDIDATES = (*CN_EQUITY[1:], *US_EQUITY[1:], *HK_EQUITY[1:], *GOVERNMENT[1:], *GOLD)
_fund_data_lock = Lock()

HK_TECH = (
    ('09999', '网易'), ('00700', '腾讯控股'), ('09988', '阿里巴巴'), ('03690', '美团'),
    ('00992', '联想集团'), ('01810', '小米集团'), ('00981', '中芯国际'), ('01211', '比亚迪'),
    ('09618', '京东集团'), ('09888', '百度集团'),
)
NASDAQ = (
    ('NVDA', '英伟达'), ('AAPL', '苹果'), ('GOOGL', 'Alphabet'), ('GOOG', 'Alphabet'),
    ('MSFT', '微软'), ('MU', '美光'), ('AMD', 'AMD'), ('AMZN', '亚马逊'),
    ('META', 'Meta'), ('TSLA', '特斯拉'), ('SPCX', '太空探索技术公司'),
)
AH_KEYS = {('CN', domestic): f'AH:{domestic}' for _, domestic, _ in AH}
AH_KEYS.update({('HK', hk): f'AH:{domestic}' for hk, domestic, _ in AH})
EXAMPLE_PORTFOLIOS = {
    'us_equity': {'513500': '0.25', '513100': '0.25', '511010': '0.50'},
    'hk_equity': {'159920': '0.25', '513180': '0.25', '511010': '0.50'},
    'government_duration': {'510300': '0.50', '511010': '0.25', '511160': '0.125', '511130': '0.125'},
}


def read(path):
    return json.loads(path.read_bytes())


def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked_folder(name):
    folder = SNAPS / name
    if hash_file(folder / 'manifest.json') != SEALS[name]:
        raise ValueError(f'Snapshot seal differs: {name}')
    return folder, verify_manifest(folder)


def checked_responses(name):
    folder, hashes = checked_folder(name)
    responses = {}
    for record in read(folder / 'requests.json'):
        key = record['name']
        if key in responses:
            raise ValueError(f'Duplicate response key: {key}')
        path = folder / f'{key}.body'
        responses[key] = path, record
        if hashes[path.name] != record['sha256'] or path.stat().st_size != record['bytes']:
            raise ValueError(f'Response binding differs: {key}')
    return responses


def successful(responses, key):
    path, row = responses[key]
    requested = datetime.fromisoformat(row['requested_at_utc'])
    if (row['status'] != 200 or row.get('error') or row['exit_code'] or row['bytes'] <= 0
            or row['url'] != row['effective_url'] or requested.tzinfo is None
            or requested.date() < PUBLICATION):
        raise ValueError(f'Unverified source: {key}')
    return path, row


def portfolio_source(path, request, publication=PUBLICATION):
    captured = request.get('requested_at_utc')
    return dict(path=path.relative_to(ROOT).as_posix(), url=request['url'], sha256=hash_file(path),
                published_date=publication.isoformat(), captured_at_utc=captured)


def candidate_source(code, catalogs, documents):
    catalog, catalog_request = successful(catalogs, f'candidate_catalog_{code}')
    params = parse_qs(urlsplit(catalog_request['url']).query)
    identity = urlsplit(catalog_request['url'])
    if (identity.scheme, identity.netloc, identity.path) != ('https', 'query.sse.com.cn', '/commonQuery.do') or (
            params.get('SECURITY_CODE') != [code]
            or params.get('sqlId') != ['COMMON_PL_JJXX_JJGG_NEW_L']
            or params.get('START_DATE') != ['2026-10-01'] or params.get('END_DATE') != ['2026-10-31']):
        raise ValueError(f'Wrong catalog scope: {code}')
    rows = catalog_rows(read(catalog), code)
    candidates = [(url, row) for url, row in rows.items() if '2026年第3季度报告' in row['TITLE']]
    if len(candidates) != 1:
        raise ValueError(f'Ambiguous quarterly document: {code}')
    relative_url, row = candidates[0]
    if (row['SSEDATE'] != PUBLICATION.isoformat()
            or not re.fullmatch(r'/disclosure/fund/announcement/c/new/2026-10-27/'
                                + code + r'_20261027_[A-Z0-9]+\.pdf', relative_url)):
        raise ValueError(f'Quarterly notice identity differs: {code}')
    path, request = successful(documents, 'q3_' + code)
    if request['url'] != 'https://www.sse.com.cn' + relative_url or not path.read_bytes().startswith(b'%PDF-'):
        raise ValueError(f'PDF does not belong to the selected notice: {code}')
    return path, dict(portfolio_source(path, request), title=row['TITLE'],
                      catalog=dict(path=catalog.relative_to(ROOT).as_posix(), url=catalog_request['url'],
                                   sha256=catalog_request['sha256']))


def section(text, start, end):
    start_match = re.search(rf'(?m)^\s*{re.escape(start)}(?![\d.])', text)
    if not start_match:
        raise ValueError(f'Missing disclosure section {start}')
    end_match = re.search(rf'(?m)^\s*{re.escape(end)}(?![\d.])', text[start_match.end():])
    if not end_match:
        raise ValueError(f'Missing disclosure section {end}')
    return text[start_match.end():start_match.end() + end_match.start()]


def position(code, name, qty, fair, reported, nav, market, rank=None, role='primary'):
    if qty <= 0 or fair <= 0 or pct(fair, nav) != reported:
        raise ValueError(f'Holding fails NAV weight reconciliation: {code}')
    return dict(code=code, name=name, quantity=qty, fair_value_cny=fair, reported_nav_pct=reported,
                nav_fraction=fair / nav, market=market, disclosure_rank=rank, role=role)


def line_positions(table, nav, market, count, role='primary'):
    rows = []
    code_pattern = r'[A-Za-z0-9]+' if market == 'SGE' else r'[0-9]{6}'
    pattern = (r'^[ \t]*(\d+)[ \t]+(' + code_pattern + r')[ \t]+(.+?)[ \t]+([\d,]+)'
               r'[ \t]+([\d,]+\.\d{2})[ \t]+(\d+\.\d{2})[ \t]*$')
    for rank, code, name, qty, fair, reported in re.findall(pattern, table, re.M):
        rows.append(position(code, name, num(qty), num(fair), D(reported), nav, market, int(rank), role))
    if [row['disclosure_rank'] for row in rows] != list(range(1, count + 1)):
        raise ValueError(f'Unexpected filing row ranks in {market} {role}')
    return rows


def overseas_positions(text, nav, market):
    compact = ''.join(section(text, '5.4.1', '5.4.2' if market == 'US' else '5.5').split())
    if market == 'HK':
        geography = '香港联合交易所中国香港'
        if re.findall(r'(\d{5})' + geography, compact) != [code for code, _ in HK_TECH]:
            raise ValueError('Unexpected Hang Seng Tech disclosure rows')
        return [position(code, name, *published_row(compact, code, geography), nav, market, rank)
                for rank, (code, name) in enumerate(HK_TECH, 1)]
    geography = '纳斯达克美国'
    if re.findall(r'([A-Z]{2,5})US' + geography, compact) != [code for code, _ in NASDAQ]:
        raise ValueError('Unexpected Nasdaq 100 disclosure rows')
    ranks = (1, 2, 3, 3, 4, 5, 6, 7, 8, 9, 10)
    rows = []
    for rank, (code, name) in zip(ranks, NASDAQ, strict=True):
        match = re.search(code + 'US' + geography + r'(\d{1,3}(?:,\d{3})*)'
                          + NUMBER + r'(\d{1,2}\.\d{2})', compact)
        if not match:
            raise ValueError(f'Cannot read disclosed Nasdaq security {code}')
        rows.append(position(code, name, *(num(s) for s in match.groups()), nav, market, rank))
    return rows


def industry_rows(text, nav, domestic):
    tables = ([section(text, '5.2.1', '5.2.2'), section(text, '5.2.2', '5.2.3')] if domestic
              else [section(text, '5.3.1', '5.3.2') if re.search(r'(?m)^\s*5\.3\.1', text)
                    else section(text, '5.3', '5.4')])
    pattern = (r'^[ \t]*([A-S])[ \t]+(.+?)[ \t]+([\d,]+\.\d{2})[ \t]+(\d+\.\d{2})[ \t]*$'
               if domestic else r'^[ \t]*()([^\s\d]+)[ \t]+([\d,]+\.\d{2})[ \t]+(\d+\.\d{2})[ \t]*$')
    industries = {}
    for table in tables:
        total = re.findall(r'^[ \t]*(?:[A-S][ \t]+)?合计[ \t]+([\d,]+\.\d{2})[ \t]+(\d+\.\d{2})[ \t]*$', table, re.M)
        rows = re.findall(pattern, table, re.M)
        visible = sum((num(fair) for _, label, fair, _ in rows if label != '合计'), D(0))
        if len(total) != 1 or num(total[0][0]) != visible or pct(visible, nav) != D(total[0][1]):
            raise ValueError('Industry disclosure total differs')
        for identifier, name, fair, reported in rows:
            if name == '合计':
                continue
            value = num(fair)
            if pct(value, nav) != D(reported):
                raise ValueError(f'Industry NAV ratio differs: {name}')
            industries[name] = industries.get(name, D(0)) + value
    return {name: value / nav for name, value in sorted(industries.items())}


def candidate_fund(code, catalogs, documents):
    path, metadata = candidate_source(code, catalogs, documents)
    pages = [p.extract_text() for p in PdfReader(path).pages]
    compact = re.sub(r'\s+', '', '\n'.join(pages[:3]))
    if not re.search(r'2026年0?9月30日', compact) or not re.search(r'基金(?:主)?代码' + code, compact):
        raise ValueError(f'Quarter or fund identity differs inside PDF: {code}')
    text = '\n'.join(pages)
    nav_match, = re.findall(r'期末基金资产净值\s*([\d,]+\.\d+)', text)
    nav = num(nav_match)
    sectors = {}
    extra = {}
    if code in CN_EQUITY:
        market, kind = 'CN', 'equity'
        rows = line_positions(section(text, '5.3.1', '5.3.2'), nav, market, 10)
        rows += line_positions(section(text, '5.3.2', '5.4'), nav, market, 5, 'active')
        sectors = industry_rows(text, nav, domestic=True)
    elif code in (*US_EQUITY, *HK_EQUITY):
        market, kind = ('US' if code in US_EQUITY else 'HK'), 'equity'
        rows = overseas_positions(text, nav, market)
        sectors = industry_rows(text, nav, domestic=False)
        if code == '513180':
            underlying = re.search(r'华夏恒生科技指数ETFQDII交易型开放式华夏基金[（(]香港[）)]有限公司'
                                   + NUMBER + r'(\d{1,2}\.\d{2})', re.sub(r'\s+', '', section(text, '5.9', '5.10')))
            if not underlying:
                raise ValueError('Nested HK fund disclosure differs')
            value, reported = (num(s) for s in underlying.groups())
            if pct(value, nav) != reported:
                raise ValueError('Nested HK fund NAV ratio differs')
            extra['nested_fund'] = dict(name='华夏恒生科技指数ETF', fair_value_cny=value,
                                        nav_fraction=value / nav, underlying_positions=None)
    elif code in GOVERNMENT:
        market, kind = 'CN', 'government_bonds'
        rows = line_positions(section(text, '5.5', '5.6'), nav, market, 5)
    else:
        market, kind = 'SGE', 'gold'
        rows = line_positions(section(text, '5.7', '5.8'), nav, market, 1)
    return fund_record(nav, metadata, kind, rows, sectors, extra)


def fund_record(nav, metadata, kind, rows, sectors, extra=None):
    by_role = {role: sum((row['fair_value_cny'] for row in rows if row['role'] == role), D(0)) / nav
               for role in sorted({row['role'] for row in rows})}
    disclosed = sum(by_role.values())
    if not D(0) < disclosed <= 1 or len({(row['code'], row['role']) for row in rows}) != len(rows):
        raise ValueError('Known holdings exceed NAV or repeat within the same disclosure sleeve')
    return dict(kind=kind, net_assets_cny=nav, source=metadata, positions=rows,
                disclosure_nav_fraction_by_role=by_role, disclosed_nav_fraction=disclosed,
                remaining_nav_fraction=1 - disclosed, industry_nav_fractions=sectors,
                industry_classification=('证监会行业' if rows[0]['market'] == 'CN' else 'GICS') if sectors else None,
                index_top_ten=None, complementary_disclosure=extra or {})


def original_funds():
    initial = extract()['funds']
    funds = {}
    for code, kind in [('510300', 'equity'), ('511010', 'government_bonds')]:
        record = initial[code]
        nav = D(record['nav'])
        sectors = {row['name']: D(row['nav_fraction']) for row in record['sectors'].values()}
        rows = [position(row['code'], row['name'], D(row['quantity']), D(row['fair_value']),
                         D(row['reported_percent']), nav, 'CN', row['rank']) for row in record['listed_positions']]
        path = ROOT / record['pdf_path']
        request, = (row for row in read(path.parent / 'requests.json') if row['name'] == f'quarterly_{code}')
        if (request['status'] != 200 or request['url'] != request['final_url']
                or request['url'] != record['official_url'] or request['sha256'] != record['pdf_sha256']):
            raise ValueError(f'Original holding source changed: {code}')
        metadata = portfolio_source(path, request)
        funds[code] = fund_record(nav, metadata, kind, rows, sectors)
    items = evidence()
    for code, market in [('513500', 'US'), ('159920', 'HK')]:
        key = 'q3_' + code
        record = foreign_fund(items, code)
        nav = record['nav']
        rows = [position(row['code'], row['name'], row['quantity'], row['fair_value'], row['percent'], nav, market)
                for row in record['positions']]
        sectors = {name: row['fair_value'] / nav for name, row in record['sectors'].items()}
        funds[code] = fund_record(nav, portfolio_source(source(items, key), items[key][1]), 'equity', rows, sectors)
    return funds


def bond_identities():
    archive, _ = checked_folder(OLD_BOND)
    identities = identity_map(archive)
    fields = ('BOND_CODE', 'BANK_CODE', 'BOND_FULL', 'ISSUE_OWNER', 'START_DATE', 'END_DATE')
    records = {}
    fresh = checked_responses(BOND_CAPTURE)
    for key, (path, _) in fresh.items():
        successful(fresh, key)
        row, = read(path)['result']
        if key != 'identity_' + row['BOND_CODE'] or row['ISSUE_OWNER'] != '财政部':
            raise ValueError(f'Bond identifier differs: {key}')
        for code in (row['BOND_CODE'], row['BANK_CODE']):
            name = identities.setdefault(code, row['BOND_FULL'])
            if name != row['BOND_FULL']:
                raise ValueError(f'Conflicting bond aliases for {code}')
        records[row['BOND_FULL']] = {**{field: row[field] for field in fields}, 'source': path.relative_to(ROOT).as_posix()}
    for file in sorted(archive.glob('identity_*.body')):
        if '_attempt_' in file.name:
            continue
        row, = read(file)['result']
        records[row['BOND_FULL']] = {**{field: row[field] for field in fields}, 'source': file.relative_to(ROOT).as_posix()}
    return identities, records


def portfolio_exposure(funds, weights, identities):
    target = {}
    for code, value in weights.items():
        try:
            weight = D(str(value))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f'Invalid weight: {code}') from exc
        if code not in funds or not weight.is_finite() or not 0 < weight <= 1:
            raise ValueError(f'Unknown ETF or invalid weight: {code}')
        target[code] = weight
    if sum(target.values()) != 1:
        raise ValueError('Portfolio weights must sum to one')
    groups = {}
    industries = {}
    coverage = {}
    markets = {}
    for code, weight in sorted(target.items()):
        fund = funds[code]
        for row in fund['positions']:
            market, symbol = row['market'], row['code']
            name = row['name']
            if fund['kind'] == 'government_bonds':
                name = identities[symbol]
                identity = 'GB:' + name
            elif market == 'US' and symbol in ('GOOG', 'GOOGL'):
                identity = 'US:Alphabet'
            else:
                identity = AH_KEYS.get((market, symbol), f'{market}:{symbol}')
            group = groups.setdefault(identity, dict(name=name, funds={}))
            contribution = group['funds'].setdefault(code, dict(securities=[], portfolio_fraction=D(0)))
            contribution['securities'].append(symbol)
            contribution['portfolio_fraction'] += weight * row['nav_fraction']
            markets[market] = markets.get(market, D(0)) + weight * row['nav_fraction']
        covered = weight * fund['disclosed_nav_fraction']
        coverage[code] = dict(weight=weight, disclosed_portfolio_fraction=covered, remaining_portfolio_fraction=weight - covered)
        for name, fraction in fund['industry_nav_fractions'].items():
            sector = f"{fund['industry_classification']}:{name}"
            contributors = industries.setdefault(sector, {})
            contributors[code] = weight * fraction
    for group in groups.values():
        group['portfolio_fraction'] = sum(row['portfolio_fraction'] for row in group['funds'].values())
    covered = sum(row['disclosed_portfolio_fraction'] for row in coverage.values())
    if abs(sum(group['portfolio_fraction'] for group in groups.values()) - covered) > D('1e-24'):
        raise ValueError('Position attribution does not reconcile to portfolio coverage')
    ordered = sorted(groups, key=lambda key: (-groups[key]['portfolio_fraction'], key))
    return dict(weights=target, known_portfolio_fraction=covered, remaining_portfolio_fraction=1 - covered,
                coverage_by_fund=coverage, direct_positions={key: groups[key] for key in ordered},
                repeated_across_funds=[key for key in ordered if len(groups[key]['funds']) > 1],
                disclosed_markets=markets, sector_contributions=industries)


@lru_cache(maxsize=1)
def verified_fund_data():
    """Extract the sealed quarter once per process. Allocation math stays request-local."""
    catalogs, documents = checked_responses(CATALOG), checked_responses(REPORTS)
    funds = original_funds()
    funds.update({code: candidate_fund(code, catalogs, documents) for code in CANDIDATES})
    identities, bond_records = bond_identities()
    for code in GOVERNMENT:
        for row in funds[code]['positions']:
            issuer = bond_records[identities[row['code']]]
            row['government_issue'] = dict(issuer, residual_days=(date.fromisoformat(issuer['END_DATE']) - PERIOD).days)
    return funds, identities


def evidence_available(as_of, observed):
    return observed >= EVIDENCE_READY and as_of >= EVIDENCE_READY.astimezone(TZ).date()


def build(as_of, weights=None, *, observed=None):
    usable = PUBLICATION + timedelta(days=1)
    metadata = dict(period_end=PERIOD.isoformat(), published_date=PUBLICATION.isoformat(),
                    earliest_as_of=usable.isoformat(), as_of=as_of.isoformat())
    if observed is not None:
        metadata.update(observedAt=observed.isoformat(), readyAt=EVIDENCE_READY.isoformat())
    if as_of < usable or (observed is not None and not evidence_available(as_of, observed)):
        return dict(metadata, status='not_yet_available', funds={}, portfolios={})
    # A cold cache can otherwise parse the same sealed reports for several requests.
    with _fund_data_lock:
        funds, identities = verified_fund_data()
    if observed is not None:
        # Preserve legacy sealed JSON and add accurately named timing fields to point-in-time reads.
        funds = {code: dict(fund, source=dict(fund['source'],
                                             requested_at=fund['source']['captured_at_utc'], received_at=None))
                 for code, fund in funds.items()}
    cases = {'requested': weights} if weights is not None else EXAMPLE_PORTFOLIOS
    return dict(metadata, status='verified_fund_disclosures', funds=funds,
                portfolios={name: portfolio_exposure(funds, w, identities) for name, w in cases.items()},
                scope=dict(secondary_source_index_top_ten='unknown_in_fund_disclosure_dataset',
                           denominators='fund_net_assets_and_total_portfolio_value',
                           full_position_concentration=None, intraday_publication_time=None))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', type=date.fromisoformat, required=True)
    parser.add_argument('--weights', type=lambda text: json.loads(text, parse_float=D))
    args = parser.parse_args()
    if args.weights is not None and not isinstance(args.weights, dict):
        parser.error('--weights must be a JSON object mapping fund codes to decimal weights')
    print(json.dumps(build(args.as_of, args.weights), ensure_ascii=False, default=str, indent=2))


if __name__ == '__main__':
    main()
