"""Reconcile the disclosed June portfolios against verified issuer share classes."""
import argparse
from datetime import UTC, datetime
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
REPORTS = HERE.parent
sys.path[:0] = [str(HERE.parents[1] / 'scripts'), str(HERE.parents[1] / 'src')]
PERIOD_END = '2026-06-30'
SOURCES = {
    'domestic': ('2026-12-12-cn-h1-full-direct-equity/results.json',
                 '0dde36daf72cc436e4df30e8f8334feea0b43b8d22843f5a0912c88d046b9a13'),
    'hongKong': ('2026-12-12-hk-h1-full-direct-equity/results.json',
                 '794d66c1d3623f5efe804a0596536cf2833124207861006e2cc9beb8828e8a6e'),
    'leadingPositions': ('2026-12-11-etf-holdings-quarter-change/results.json',
                         '17ee99a1da3a00bd7a55daa5c56baacf7746efc794b977e01d4b4349f94e9b29'),
    'earlierClassReview': ('2026-11-08-three-markets/holdings.json',
                          'c64554431a0549261ef48a801a27df7ce781dff1c8803f2f83ef5ba82a1b4038'),
}
PAIRS = {
    'mainland_300_hang_seng': ('510300', '159920'),
    'mainland_300_hang_seng_tech': ('510300', '513180'),
    'mainland_500_hang_seng': ('510500', '159920'),
    'mainland_hong_kong': ('510500', '513180'),
}
ETF_WEIGHT = D('0.25')


def json_text(value):
    return json.dumps(value, indent=2, ensure_ascii=False, default=str)+'\n'


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def extract_sources():
    data = {}
    for key, (path, expected_sha) in SOURCES.items():
        original = REPORTS / path
        assert digest(original) == expected_sha
        data[key] = read(original)
    return data


def check_identities():
    path = HERE / 'identities.json'
    file = read(path)
    ids = file['verified']
    assert file['periodEnd'] == PERIOD_END
    assert len({row['aCode'] for row in ids}) == len({row['hkCode'] for row in ids}) == len(ids)
    for row in ids:
        source = file['sources'][row['source']]
        location = urlsplit(source['url'])
        assert location.scheme == 'https' and location.username is None
        assert source['status'] == 200 and len(source['sha256']) == 64
        assert row['aCode'] in row['proof'] and row['hkCodePrinted'] in row['proof']
        assert row['hkCodePrinted'].zfill(5) == row['hkCode'] and row['page'] >= 1
        assert all(row[key] for key in ('company', 'domesticClass', 'hongKongClass'))
        if source['receivedAt'] is None:
            original = HERE.parents[1] / source['preservedOriginal']
            assert digest(original) == source['sha256']
        else:
            assert datetime.fromisoformat(source['receivedAt']) >= datetime.fromisoformat(source['requestedAt'])
    return file


def original_holdings(data):
    prior = data['leadingPositions']
    assert prior['junePeriodEnd'] == PERIOD_END
    for market in ('domestic', 'hongKong'):
        assert data[market]['periodEnd'] == PERIOD_END
    earlier = data['earlierClassReview']
    assert earlier['earlier_ah_date'] == PERIOD_END
    prior_parser = run_path(REPORTS / SOURCES['leadingPositions'][0].replace('results.json', 'reproduce.py'))
    domestic_parser = run_path(REPORTS / SOURCES['domestic'][0].replace('results.json', 'reproduce.py'))
    hkg_parser = run_path(REPORTS / SOURCES['hongKong'][0].replace('results.json', 'reproduce.py'))
    hk_full = hkg_parser['current_result'](data['hongKong']['checkedAt'])
    assert json.loads(json_text(hk_full)) == data['hongKong']

    domestic_rows = {}
    refs = {}
    for code in ('510300', '510500'):
        summary, holdings = domestic_parser['fund_record'](code, prior['funds'][code], prior_parser)
        assert json.loads(json_text(summary)) == data['domestic']['funds'][code]
        refs[code] = {'netAssetsCny': summary['netAssetsCny'], 'source': summary['source'],
                      'coverageCny': summary['allDisclosedStockFairValueCny'],
                      'indexRows': len(holdings['index']), 'activeRows': len(holdings['active'])}
        domestic_rows[code] = holdings
    hk_rows = {}
    for code, fund in hk_full['funds'].items():
        refs[code] = {'netAssetsCny': fund['netAssetsCny'], 'source': fund['source'],
                      'coverageCny': fund['directEquityFairValueCny'], 'directRows': fund['directEquityCount']}
        hk_rows[code] = {row['code']: row['fairValueCny'] for row in fund['rows']}
    leading = {code: {symbol for row in prior['funds'][code]['rows'] if row['june'] for symbol in row['june']['codes']}
               for code in refs}
    return refs, domestic_rows, hk_rows, leading


def issuer_weight(fund, security, fair_value, net_assets):
    return dict(fund=fund, security=security, fairValueCny=fair_value, fundNavFraction=fair_value/net_assets,
                portfolioFraction=ETF_WEIGHT*fair_value/net_assets)


def summary(issuers):
    return dict(issuerCount=len(issuers), contribution=sum((row['portfolioFraction'] for row in issuers), D(0)),
                matchedLowerContribution=sum((row['matchedLowerFraction'] for row in issuers), D(0)))


def compare(pair, identities, refs, domestic_rows, hk_rows, leading):
    domestic, hk = pair
    issuers = []
    for item in identities:
        a_code, hk_code = item['aCode'], item['hkCode']
        included = {role: rs[a_code]['fair_value_cny'] for role, rs in domestic_rows[domestic].items() if a_code in rs}
        if not included or hk_code not in hk_rows[hk]:
            continue
        a = issuer_weight(domestic, a_code, sum(included.values()), refs[domestic]['netAssetsCny'])
        h = issuer_weight(hk, hk_code, hk_rows[hk][hk_code], refs[hk]['netAssetsCny'])
        a['fairValueByRole'] = included
        pieces = (a['portfolioFraction'], h['portfolioFraction'])
        issuers.append(dict(company=item['company'], issuerId='CNHK:'+a_code, identitySource=item['source'],
                            byFund={domestic:a,hk:h}, portfolioFraction=sum(pieces),
                            matchedLowerFraction=min(pieces),
                            inBothPriorLeadingPositions=a_code in leading[domestic] and hk_code in leading[hk]))
    issuers.sort(key=lambda row:(-row['portfolioFraction'], row['issuerId']))
    prior_both = [row for row in issuers if row['inBothPriorLeadingPositions']]
    return dict(weights={domestic:ETF_WEIGHT,hk:ETF_WEIGHT,'511010':D('0.50')},
                verifiedDirect=summary(issuers), priorBothLeading=summary(prior_both), issuers=issuers)


def build():
    data = extract_sources()
    identity = check_identities()
    refs, domestic_rows, hk_rows, leading = original_holdings(data)
    comparisons = {name:compare(pair, identity['verified'], refs, domestic_rows, hk_rows, leading)
                   for name, pair in PAIRS.items()}
    old = data['earlierClassReview']['earlier_verified_pairs_lower_bound']
    old_ids = {'CNHK:'+row['a_code'] for row in old}
    csi_hk = comparisons['mainland_300_hang_seng']['issuers']
    assert old_ids <= {row['issuerId'] for row in csi_hk}
    return dict(schemaVersion=1, periodEnd=PERIOD_END,
                scope='verified_cross_market_issuers_in_official_interim_direct_holdings',
                sources={k:{'path':'reports/'+path,'sha256':sha} for k,(path,sha) in SOURCES.items()},
                identitySha256=digest(HERE/'identities.json'), verifiedIdentityCount=len(identity['verified']),
                issuerUniverseCoverage=None, indirectExposure=None, funds=refs, comparisons=comparisons,
                earlier20IssuerBaseline=dict(
                    originalCount=len(old), originalFundWeight='1/6',
                    originalRoundedContributionPct=sum(D(row['equal_portfolio_pct_from_printed_weights']) for row in old),
                    sameScopeAtNewWeights=summary([row for row in csi_hk if row['issuerId'] in old_ids]),
                    additionalVerified=summary([row for row in csi_hk if row['issuerId'] not in old_ids])),
                excludedRelations=identity['excluded'])


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--check', action='store_true')
    args = cli.parse_args()
    saved = HERE / 'results.json'
    result = build()
    result['checkedAt'] = read(saved)['checkedAt'] if args.check else datetime.now(UTC).isoformat()
    output = json_text(result).encode()
    if args.check:
        assert output == saved.read_bytes()
        print('PASS: June position evidence, issuer shares and comparable overlap')
    else:
        sys.stdout.buffer.write(output)
