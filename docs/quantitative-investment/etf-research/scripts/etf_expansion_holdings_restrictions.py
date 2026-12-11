"""Publish the independently reconciled Q3 disclosure of restricted underlying shares."""
from decimal import Decimal
import re

from etf_expansion_holdings import PERIOD, build
from etf_expansion_qualifications import checked_report
from etf_research.policy_events import TZ, instant
from market_holdings import pct


REPORT = 'reports/2026-12-12-expansion-pilot-underlying-liquidity/evidence.json'
REPORT_SHA = '64983666d1a4c2c8de0a08be45f51ea0482c2d25c692ab635b532512d4d0a79e'
READY_AT = instant('2026-12-11T21:25:46.086807+00:00')
EQUITY_CODES = ('510500', '512100', '510880')
BOND_CODE = '511160'
NO_RESTRICTIONS = 'no_restricted_stock_reported'
NO_STOCKS = 'not_applicable_no_stocks'


def fund_restrictions(code, evidence, holding):
    source = evidence['source']
    nav = Decimal(evidence['netAssetsCny'])
    if (nav != holding['net_assets_cny']
            or any(source[key] != holding['source'][key] for key in ('url', 'sha256'))
            or type(source['page']) is not int or source['page'] < 1):
        raise ValueError(f'ETF equity restriction source disagrees with the quarter filing of {code}')

    disclosed = evidence['activeRestrictedPositions']
    equity = code in EQUITY_CODES
    if not equity:
        if (holding['kind'] != 'government_bonds' or evidence['indexTopTenStatus'] != NO_STOCKS
                or disclosed['rows'] or disclosed['knownFairValueCny'] is not None
                or disclosed['knownNavFraction'] is not None):
            raise ValueError(f'ETF restriction evidence disagrees with the non-equity scope of {code}')
        matched = []
        total, fraction = None, None
    else:
        holdings = {row['code']: row for row in holding['positions'] if row['role'] == 'active'}
        primary = sum(row['role'] == 'primary' for row in holding['positions'])
        if (holding['kind'] != 'equity' or evidence['indexTopTenStatus'] != NO_RESTRICTIONS
                or primary != 10 or len(holdings) != 5 or len(disclosed['rows']) != 5):
            raise ValueError(f'ETF equity restriction evidence has an incomplete sleeve for {code}')
        matched = []
        for row in disclosed['rows']:
            security = row['code']
            holding_row = holdings.pop(security, None)
            amount = Decimal(row['restrictedFairValueCny'])
            restriction = row['restrictionAsReported']
            shares = row['holdingQuantityShares']
            if (holding_row is None or re.sub(r'\s+', '', row['name']) != re.sub(r'\s+', '', holding_row['name'])
                    or type(shares) is not int or shares != holding_row['quantity']
                    or Decimal(row['holdingFairValueCny']) != holding_row['fair_value_cny']
                    or not 0 < amount <= holding_row['fair_value_cny'] or not restriction
                    or row['restrictedQuantityShares'] is not None
                    or Decimal(row['reportedNavPercent']) != pct(amount, nav)
                    or Decimal(row['restrictedNavFraction']) != amount / nav):
                raise ValueError(f'ETF restricted security {security} disagrees with the filing of {code}')
            matched.append(dict(
                code=security, name=row['name'], reason=restriction,
                holdingQuantityShares=shares, restrictedQuantityShares=None,
                restrictedFairValueCny=row['restrictedFairValueCny'], navFraction=row['restrictedNavFraction'],
            ))
        amount = sum(Decimal(row['restrictedFairValueCny']) for row in matched)
        total, fraction = disclosed['knownFairValueCny'], disclosed['knownNavFraction']
        if holdings or Decimal(total) != amount or Decimal(fraction) != amount / nav:
            raise ValueError(f'ETF restricted fund totals disagree with the filing of {code}')
    return dict(
        equityApplicable=equity, indexTopTenRestrictedCount=0 if equity else None,
        restrictedActivePositions=matched, activeRestrictedFairValueCny=total,
        activeRestrictedNavFraction=fraction, netAssetsCny=evidence['netAssetsCny'],
        source={key: source[key] for key in ('url', 'page', 'sha256')},
    )


def restrictions_report(root, day, observed):
    clock = dict(periodEnd=PERIOD.isoformat(), asOf=day.isoformat(), observedAt=observed.isoformat(),
                 readyAt=READY_AT.isoformat())
    if day < READY_AT.astimezone(TZ).date() or observed < READY_AT:
        return dict(status='not_yet_available', funds={}, **clock)
    evidence = checked_report(root, REPORT, REPORT_SHA)
    pilot = (*EQUITY_CODES, BOND_CODE)
    if (evidence['schemaVersion'] != 1 or evidence['periodEnd'] != PERIOD.isoformat()
            or instant(evidence['checkedAt']) != READY_AT or set(evidence['funds']) != set(pilot)):
        raise ValueError('ETF equity restriction evidence is outside its verified quarter')
    quarter = build(day, observed=observed)
    if quarter['status'] != 'verified_fund_disclosures' or quarter['period_end'] != evidence['periodEnd']:
        raise ValueError('ETF equity restriction evidence and verified holdings periods differ')
    funds = {code: fund_restrictions(code, evidence['funds'][code], quarter['funds'][code]) for code in pilot}
    return dict(status='verified', funds=funds, reportPath=REPORT, **clock)
