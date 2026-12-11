"""Reconcile portfolio NAV, directly held stocks and disclosed fund investments."""
from decimal import Decimal as D

from etf_expansion_day import checked_json
from etf_expansion_holdings import AH_KEYS, EVIDENCE_READY as READY, build, evidence_available
from etf_research.policy_events import TZ, instant


ASSESSMENT = 'reports/2026-12-11-cross-market-company-sector/assessment.json'
ASSESSMENT_SHA = 'f0ca600d55ec06facf9d21b2989f39b2958b1c664cd077d770c7e766776deb45'
COVERAGE = 'reports/2026-12-11-etf-holdings-nav-coverage/coverage.json'
COVERAGE_SHA = '6ef2955f34c357acaa6120932288bd7a7ef23d29aca8d1126d4a7c77bd55aa42'
PERIOD = '2026-09-30'
TOLERANCE = D('1e-24')
STOCK_FIELDS = ('directFraction', 'namedFraction', 'unnamedFraction')
REPORTED_CLASSIFICATIONS = {'513500': '彭博提供的国际通用行业分类标准'}
LABEL_ALIGNMENT = '按披露行业名称对齐'
NESTED_HK_SEPTEMBER = 'reports/2026-12-12-hk-03088-september-top10/workbench.json'
NESTED_HK_SEPTEMBER_SHA = 'a209744a749aeb446e484035692f30de1582a9c3d78269fb31bcafcf16bea712'
NESTED_HK_READY = instant('2026-12-11T18:01:52.565154+00:00')
NESTED_HK_PARENT = '513180'


def total_by_fund(values):
    return dict(portfolioFraction=sum(values.values(), D(0)), byFund=values)


def same_value(left, right, subject):
    if abs(left - right) > TOLERANCE:
        raise ValueError('ETF look-through does not reconcile: ' + subject)


def stock_record(code, fund, nav, overseas):
    if fund['kind'] != 'equity':
        return None
    classified = overseas.get(code)
    source = nav['coverageOfNav']
    named = D(source['disclosedDirectSecurities'])
    unnamed = D(source['otherSecuritiesInMainSleeve'])
    direct = named + unnamed
    if classified is not None:
        market = classified['tradingMarket']
        sectors = {name: D(value) for name, value in classified['coveredIndustryNavFractions'].items()}
        if classified['source'] != fund['source'] or D(classified['netAssetsCny']) != fund['net_assets_cny']:
            raise ValueError('Cross-market report uses different fund disclosures')
        same_value(direct, D(classified['directEquityNavFraction']), code + ' listed stocks')
        same_value(named, D(classified['directStockDisclosureFraction']), code + ' named stocks')
    else:
        if fund['industry_classification'] != '证监会行业' or nav['mainSleeveValueSource'] != 'industry_details':
            raise ValueError('ETF direct stock market lacks evidence: ' + code)
        market, sectors = 'CN', fund['industry_nav_fractions']
    same_value(sum(sectors.values()), direct, code + ' industry totals')
    return market, fund['industry_classification'], sectors, dict(zip(STOCK_FIELDS, (direct, named, unnamed), strict=True))


def repeated_entities(portfolio):
    items = []
    for identity in portfolio['repeated_across_funds']:
        position = portfolio['direct_positions'][identity]
        by_fund = position['funds']
        items.append(dict(id=identity, name=position['name'],
                          kind='government_issue' if identity.startswith('GB:') else 'company',
                          portfolioFraction=position['portfolio_fraction'],
                          matchedLowerFraction=min(row['portfolio_fraction'] for row in by_fund.values()),
                          byFund=by_fund))
    issues = sum(item['kind'] == 'government_issue' for item in items)
    return dict(knownExposure=sum((item['portfolioFraction'] for item in items), D(0)),
                matchedLowerExposure=sum((item['matchedLowerFraction'] for item in items), D(0)),
                companies=len(items)-issues, governmentIssues=issues, items=items, fullOverlap=None)


def nested_hk_disclosure(portfolio, assets, evidence):
    weight = portfolio['weights'][NESTED_HK_PARENT]
    reference_weight = D(evidence['sampleWeights'][NESTED_HK_PARENT])
    wrapper_fraction = assets['fundInvestment']['byFund'][NESTED_HK_PARENT]
    same_value(wrapper_fraction,
               weight * D(evidence['wrapperPortfolioPercent']) / (100 * reference_weight),
               '513180 investment in 03088')
    companies = []
    seen = set()
    for disclosed in evidence['companies']:
        code = disclosed['codeIn513180']
        identity = AH_KEYS.get(('HK', code), f'HK:{code}')
        if identity in seen:
            raise ValueError('Duplicate 03088 disclosed issuer: ' + identity)
        seen.add(identity)
        position = portfolio['direct_positions'][identity]
        direct = {fund_code: row['portfolio_fraction'] for fund_code, row in position['funds'].items()}
        same_value(direct[NESTED_HK_PARENT],
                   weight * D(disclosed['directPortfolioPercent']) / (100 * reference_weight),
                   '513180 direct position ' + code)
        issuer_fraction = D(disclosed['fundPercent']) / 100
        indirect = wrapper_fraction * issuer_fraction
        companies.append(dict(id=identity, stockCode=code, name=disclosed['company'],
                              nestedFundFraction=issuer_fraction, nestedPortfolioFraction=indirect,
                              directByFund=direct,
                              knownCombinedFraction=position['portfolio_fraction'] + indirect))
    known_fraction = sum(row['nestedPortfolioFraction'] for row in companies)
    same_value(known_fraction,
               weight * D(evidence['reportedTopTenPortfolioPercent']) / (100 * reference_weight),
               '03088 reported issuers')
    sectors = {name: D(percent) / 100 * wrapper_fraction
               for name, percent in evidence['sectorPercentAsPrinted'].items()}
    return dict(parentFund=NESTED_HK_PARENT, nestedFund='03088', periodEnd=evidence['periodEnd'],
                checkedAt=evidence['checkedAt'], wrapperPortfolioFraction=wrapper_fraction,
                knownCompaniesPortfolioFraction=known_fraction,
                unallocatedCompaniesPortfolioFraction=wrapper_fraction - known_fraction,
                knownCompaniesInMultipleFunds=sum(len(row['directByFund']) > 1 for row in companies),
                industriesByPortfolioFraction=sectors,
                industryUnallocatedPortfolioFraction=wrapper_fraction - sum(sectors.values()),
                companies=companies, fullHoldings=evidence['fullHoldings'])


def portfolio_record(portfolio, funds, coverage, market_funds):
    asset_categories, market_fractions, by_industry, denominators = {}, {}, {}, {}
    reported_classifications = {}
    for code, weight in portfolio['weights'].items():
        fund, nav = funds[code], coverage[code]
        if fund['source'] != nav['source'] or fund['net_assets_cny'] != D(nav['netAssetsCny']):
            raise ValueError('ETF coverage differs from its fund disclosure: ' + code)
        for category, fraction in nav['coverageOfNav'].items():
            asset_categories.setdefault(category, {})[code] = weight * D(fraction)
        stocks = stock_record(code, fund, nav, market_funds)
        if stocks is None:
            continue
        market, classification, sectors, fractions = stocks
        market_fractions.setdefault(market, {})[code] = {key: weight * value for key, value in fractions.items()}
        denominators[classification] = denominators.get(classification, D(0)) + weight * fractions['directFraction']
        reported_classifications.setdefault(classification, {})[code] = REPORTED_CLASSIFICATIONS.get(code, classification)
        for sector, ratio in sectors.items():
            by_industry.setdefault((classification, sector), {})[code] = weight * ratio

    assets = {key: total_by_fund(values) for key, values in asset_categories.items()}
    same_value(sum(row['portfolioFraction'] for row in assets.values()), D(1), 'net assets')
    same_value(assets['disclosedDirectSecurities']['portfolioFraction'],
               portfolio['known_portfolio_fraction'], 'disclosed securities')

    industries = {}
    for (classification, sector), values in by_industry.items():
        row = total_by_fund(values)
        originals = reported_classifications[classification]
        schemes = set(originals.values())
        label = next(iter(schemes)) if len(schemes) == 1 else LABEL_ALIGNMENT
        item = dict(
            classification=label, name=sector, **row,
            directStockFraction=row['portfolioFraction'] / denominators[classification],
        )
        if label != classification:
            item['fundClassifications'] = originals
        industries[f'{label}:{sector}'] = item
    markets = {
        market: dict(**{key: sum(row[key] for row in values.values()) for key in STOCK_FIELDS}, byFund=values)
        for market, values in market_fractions.items()
    }
    return dict(weights=portfolio['weights'], assetCoverage=assets, stockMarkets=markets, industries=industries,
                repeatedEntities=repeated_entities(portfolio))


def lookthrough(root, as_of, observed, weights):
    result = dict(asOf=as_of.isoformat(), observedAt=observed.isoformat(), periodEnd=PERIOD,
                  readyAt=READY.isoformat(), status='not_yet_available', portfolios={})
    if not evidence_available(as_of, observed):
        return result
    assessment = checked_json(root, ASSESSMENT, ASSESSMENT_SHA)
    coverage = checked_json(root, COVERAGE, COVERAGE_SHA)
    holdings = build(as_of, weights)
    if (assessment['periodEnd'], coverage['periodEnd'], holdings['period_end']) != (PERIOD,) * 3:
        raise ValueError('ETF coverage evidence belongs to a different quarter')
    portfolios = {
        name: portfolio_record(value, holdings['funds'], coverage['funds'], assessment['funds'])
        for name, value in holdings['portfolios'].items()
    }
    sources = dict(stockMarkets=dict(path=ASSESSMENT, sha256=ASSESSMENT_SHA),
                   navCoverage=dict(path=COVERAGE, sha256=COVERAGE_SHA))
    if observed >= NESTED_HK_READY and as_of >= NESTED_HK_READY.astimezone(TZ).date():
        nested = checked_json(root, NESTED_HK_SEPTEMBER, NESTED_HK_SEPTEMBER_SHA)
        if (nested['periodEnd'] != PERIOD or instant(nested['checkedAt']) != NESTED_HK_READY
                or nested['fullHoldings'] is not None):
            raise ValueError('Unexpected scope for 03088 partial disclosure')
        for name, portfolio in portfolios.items():
            if NESTED_HK_PARENT in portfolio['weights']:
                portfolio['nestedFundDisclosure'] = nested_hk_disclosure(
                    holdings['portfolios'][name], portfolio['assetCoverage'], nested)
        sources['nestedFundDisclosure'] = dict(path=NESTED_HK_SEPTEMBER, sha256=NESTED_HK_SEPTEMBER_SHA)
    result.update(
        status='verified',
        sources=sources,
        portfolios=portfolios,
    )
    return result
