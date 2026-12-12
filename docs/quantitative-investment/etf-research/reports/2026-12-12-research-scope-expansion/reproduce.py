"""Find the stock research names already disclosed by domestic ETF holdings."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT/'src'))
DIRECT = ROOT/'reports/2026-12-12-cn-h1-full-direct-equity'
STOCKS = ROOT/'config/a_share_research.json'
EQUITY_FUND, BOND_FUND = '510300', '511010'
REFERENCE_EQUITY_FRACTION = D('.50')


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def build(observed):
    helper = run_path(DIRECT/'reproduce.py')
    primary = helper['PRIOR']
    if sha(primary) != helper['PRIOR_SHA']:
        raise ValueError('The certified comparative interim-filing summary changed')
    prior = read(primary)
    audited = read(DIRECT/'results.json')
    if audited['periodEnd'] != prior['junePeriodEnd'] or audited['periodEnd'] != '2026-06-30':
        raise ValueError('Expected the single disclosed interim reporting date')
    parser = run_path(helper['QUARTER_DIR']/'reproduce.py')
    names = read(STOCKS)
    groups = {
        '长江电力': [(names['symbol'], names['name'])],
        '水电同业': [(row['code'], row['name']) for row in names['peers']],
        '四大行': [(row['code'], row['name']) for row in names['banks']],
    }
    chosen = {item[0] for members in groups.values() for item in members}
    if len(chosen) != 9:
        raise ValueError('The perimeter should contain the same nine A-share companies as the stock study')

    facts = {}
    for fund in helper['CODES']:
        meta, holdings = helper['fund_record'](fund, prior['funds'][fund], parser)
        baseline = json.loads(json.dumps(meta, default=str))
        if baseline != audited['funds'][fund]:
            raise ValueError('Raw filing reconstruction differs from its reviewed baseline: '+fund)
        nav = meta['netAssetsCny']
        positions = {}
        for code in sorted(chosen):
            classified = {role: rows[code]['fair_value_cny'] for role, rows in holdings.items() if code in rows}
            fair_value = sum(classified.values(), D(0))
            positions[code] = dict(fairValueCny=fair_value, fundNavFraction=fair_value/nav,
                                   fairValueByInvestmentRole=classified)
        facts[fund] = dict(netAssetsCny=nav, source=meta['source'],
                           reconciledDirectStockNavFraction=meta['allDisclosedStockFairValueCny']/nav,
                           namedPositions=positions)
    securities = []
    grouped = {}
    for group, members in groups.items():
        total = D(0)
        for symbol, label in members:
            by_fund = {fund: data['namedPositions'][symbol] for fund, data in facts.items()}
            reference = by_fund[EQUITY_FUND]['fundNavFraction']*REFERENCE_EQUITY_FRACTION
            total += reference
            securities.append(dict(code=symbol, name=label, group=group, byFund=by_fund,
                                   referenceDirectStockFraction=reference))
        grouped[group] = total
    return dict(schemaVersion=1, periodEnd=audited['periodEnd'], checkedAt=observed,
                existingDisclosureVerifiedAt=audited['checkedAt'],
                sourceInputs={p.relative_to(ROOT).as_posix():sha(p) for p in (DIRECT/'results.json',primary,STOCKS)},
                scope='direct_disclosed_domestic_a_share_positions_only',
                referencePortfolio={EQUITY_FUND:REFERENCE_EQUITY_FRACTION,BOND_FUND:D('0.50')},
                referencePortfolioGroupFractions=grouped,
                referencePortfolioNamedStockFraction=sum(grouped.values()),
                allFundSources={code:{k:v for k,v in row.items() if k!='namedPositions'} for code,row in facts.items()},
                stocks=securities)


def main():
    cmd=argparse.ArgumentParser(description=__doc__)
    group=cmd.add_mutually_exclusive_group()
    group.add_argument('--check',action='store_true')
    group.add_argument('--output',type=Path)
    args=cmd.parse_args()
    output=HERE/'direct-stock-overlap.json'
    observed=read(output)['checkedAt'] if args.check else datetime.now(timezone.utc).isoformat()
    body=(json.dumps(build(observed),ensure_ascii=False,indent=2,default=str)+'\n').encode()
    if args.check:
        if body!=output.read_bytes():
            raise ValueError('The named-stock exposure report differs')
        print('PASS: 4 filings and 9 named stocks reconcile; fixed stock/bond exposure reproduced')
    elif args.output:
        with args.output.open('xb') as stream:
            stream.write(body)
    else:
        sys.stdout.buffer.write(body)


if __name__ == '__main__':
    main()
