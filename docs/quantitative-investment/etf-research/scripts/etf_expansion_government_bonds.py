"""Reconcile disclosed government issue weights, exchange aliases and time to maturity."""
from datetime import date
from decimal import Decimal as D

from etf_expansion_day import checked_json
from etf_expansion_holdings import GOVERNMENT, build
from etf_expansion_lookthrough import COVERAGE, COVERAGE_SHA, PERIOD, READY, same_value
from etf_research.policy_events import TZ, instant


IDENTITIES = 'reports/2026-12-11-etf-bond-isins/identity.json'
IDENTITIES_SHA = '66c614a424226e29aa17d72010ac0f29ca656742938c387ad8197d40d7894af1'
IDENTITIES_READY = instant('2026-12-11T20:57:37.179069+08:00')
VALUATIONS = 'reports/2026-12-11-etf-bond-valuations/valuations.json'
VALUATIONS_SHA = '3f2e89f6bdc890669e8acdf19c962adfb3eef16c1c019453f7e5e00407de945a'
VALUATIONS_READY = instant('2026-12-11T12:57:23.451385+00:00')
DAYS_PER_YEAR = D('365.25')
ZERO = D(0)
ILLUSTRATIVE_CAPITAL = D('100000')
ONE_BASIS_POINT = D('0.0001')


def remaining_years(positions):
    weight = sum(value for value, _ in positions)
    return sum(value * days for value, days in positions) / weight / DAYS_PER_YEAR if weight else None


def available_evidence(root, observed, path, digest, ready):
    if observed < ready:
        return {}
    proof = checked_json(root, path, digest)
    if instant(proof['checkedAt']) != ready or any(instant(row['observedAt']) > ready for row in proof['issues'].values()):
        raise ValueError('Government issue review time differs from the archive')
    return proof


def bond_fund_positions(code, fund, evidence, weight, groups, isins, valuations):
    nav = fund['net_assets_cny']
    if (fund['source'] != evidence['source'] or D(evidence['netAssetsCny']) != nav
            or evidence['mainSleeveValueSource'] != 'national_treasury_category'):
        raise ValueError('Bond report coverage differs from fund disclosure: ' + code)
    government = D(evidence['mainSleeveTotalByDetailsCny']) / nav
    named = sum(row['nav_fraction'] for row in fund['positions'])
    remainder = D(evidence['coverageOfNav']['otherSecuritiesInMainSleeve'])
    same_value(named, D(evidence['coverageOfNav']['disclosedDirectSecurities']), code + ' disclosed government holdings')
    same_value(government, named + remainder, code + ' total government holdings')
    observations = []
    duration_weight, weighted_duration = ZERO, ZERO
    for row in fund['positions']:
        issue = row['government_issue']
        exchange, interbank = issue['BOND_CODE'], issue['BANK_CODE']
        if row['code'] not in (exchange, interbank):
            raise ValueError('ETF disclosed code does not belong to the government issue')
        residual = (date.fromisoformat(issue['END_DATE']) - date.fromisoformat(PERIOD)).days
        if residual <= 0 or residual != issue['residual_days']:
            raise ValueError('Government issue maturity conflicts with the reporting date')
        identity = isins.get(interbank)
        if identity is not None and (identity['exchangeCode'] != exchange or identity['interbankCode'] != interbank):
            raise ValueError('Government issue ISIN does not match the verified exchange aliases')
        identifier = 'GB:' + issue['BOND_FULL']
        valuation = valuations.get(interbank)
        if valuation is not None:
            duration = D(valuation['modifiedDurationYears'])
            if not duration.is_finite() or duration <= 0:
                raise ValueError('Government issue has an invalid modified duration')
            duration_weight += row['nav_fraction']
            weighted_duration += row['nav_fraction'] * duration
        item = groups.setdefault(identifier, dict(
            id=identifier, name=issue['BOND_FULL'], maturity=issue['END_DATE'], residualDays=residual,
            isin=identity['isin'] if identity else None, isinEvidence=identity, exchangeCode=exchange,
            interbankCode=interbank, identityPath=issue['source'], byFund={}, portfolioFraction=ZERO,
            interbankValuation=valuation,
        ))
        if (item['residualDays'], item['exchangeCode'], item['interbankCode']) != (residual, exchange, interbank):
            raise ValueError('Conflicting duplicate government issue')
        line = item['byFund'].setdefault(code, dict(portfolioFraction=ZERO, positions=[]))
        contribution = weight * row['nav_fraction']
        line['positions'].append(dict(code=row['code'], fundNavFraction=row['nav_fraction'],
                                      portfolioFraction=contribution, fairValueCny=row['fair_value_cny']))
        line['portfolioFraction'] += contribution
        item['portfolioFraction'] += contribution
        observations.append((row['nav_fraction'], residual))
    return dict(navWeight=weight, governmentFundNavFraction=government, namedFundNavFraction=named,
                namedGovernmentCoverage=named/government, weightedRemainingYears=remaining_years(observations),
                actualDurationYears=None, durationCoveredFundNavFraction=duration_weight,
                coveredModifiedDurationYears=weighted_duration/duration_weight if duration_weight else None,
                source=fund['source'])


def bond_portfolio(portfolio, funds, coverage, identities, valuations):
    groups, details = {}, {}
    weights = portfolio['weights']
    for code in GOVERNMENT:
        if code in weights:
            details[code] = bond_fund_positions(code, funds[code], coverage[code], weights[code],
                                               groups, identities, valuations)
    government = sum((row['governmentFundNavFraction'] * row['navWeight'] for row in details.values()), ZERO)
    named = sum((row['namedFundNavFraction'] * row['navWeight'] for row in details.values()), ZERO)
    same_value(sum((row['portfolioFraction'] for row in groups.values()), ZERO), named,
               'portfolio government issue contributions')
    issues = sorted(groups.values(), key=lambda item: (-item['portfolioFraction'],item['id']))
    sources = [dict(label='季度净资产与国债分类对账',path=COVERAGE.replace('coverage.json','README.md')),
               dict(label='国债 ETF 季度持仓与证券代码',path='reports/2026-12-11-etf-holdings-pilot/README.md')]
    if any(issue['isin'] for issue in issues):
        sources.append(dict(label='国债 ISIN 与市场代码逐项证据',path=IDENTITIES.replace('identity.json','README.md')))
    priced = [(row['portfolioFraction'], D(row['interbankValuation']['modifiedDurationYears']))
              for row in issues if row['interbankValuation'] is not None]
    duration_weight = sum((fraction for fraction,_ in priced), ZERO)
    weighted_duration = sum((fraction * duration for fraction,duration in priced), ZERO)
    if duration_weight:
        sources.append(dict(label='银行间同日收盘估值与修正久期',path=VALUATIONS.replace('valuations.json','README.md')))
    return dict(weights=weights, governmentPortfolioFraction=government, namedPortfolioFraction=named,
                unknownGovernmentPortfolioFraction=government-named,
                namedGovernmentCoverage=named/government if government else None,
                weightedRemainingYears=remaining_years([(row['portfolioFraction'],row['residualDays']) for row in issues]),
                actualDurationYears=None, durationCoveredPortfolioFraction=duration_weight,
                coveredModifiedDurationYears=weighted_duration/duration_weight if duration_weight else None,
                parallel1bpLossCnyPer100k=(weighted_duration * ILLUSTRATIVE_CAPITAL * ONE_BASIS_POINT
                                          if duration_weight else None),
                issues=issues, funds=details, sources=sources)


def government_bonds(root, as_of, observed, weights):
    result = dict(asOf=as_of.isoformat(), observedAt=observed.isoformat(), periodEnd=PERIOD,
                  readyAt=READY.isoformat(), status='not_yet_available', portfolios={})
    if observed < READY or as_of < READY.astimezone(TZ).date():
        return result
    coverage = checked_json(root, COVERAGE, COVERAGE_SHA)
    holdings = build(as_of, weights)
    if coverage['periodEnd'] != PERIOD or holdings['period_end'] != PERIOD:
        raise ValueError('Bond evidence belongs to a different quarter')
    identity_archive = available_evidence(root, observed, IDENTITIES, IDENTITIES_SHA, IDENTITIES_READY)
    valuation_archive = available_evidence(root, observed, VALUATIONS, VALUATIONS_SHA, VALUATIONS_READY)
    if valuation_archive and (valuation_archive['valuationDay'] != PERIOD or valuation_archive['market'] != 'interbank'):
        raise ValueError('Government issue valuation differs from the report date or market')
    result.update(status='verified', portfolios={
        name: bond_portfolio(value, holdings['funds'], coverage['funds'],
                             identity_archive.get('issues',{}), valuation_archive.get('issues',{}))
        for name, value in holdings['portfolios'].items()
    })
    return result
