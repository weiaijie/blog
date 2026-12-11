"""Reconcile the 03088 interim portfolio and allocate the 513180 fund holding."""

from argparse import ArgumentParser
from datetime import UTC, datetime
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
DIRECT = ROOT / 'reports/2026-12-12-hk-h1-full-direct-equity'
PRIOR_NESTED = ROOT / 'reports/2026-12-11-hk-03088-september-holdings/holdings-change.json'
PERIOD = '2026-06-30'
LISTING_PUBLICATION = '2026-08-26T18:00:00+08:00'
INTERIM_URL = 'https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0826/2026082600777.pdf'
INTERIM_SHA = '383645ce2c212ee03de9151e25a160b3b50f3c40efe75dd7acf6d46bdc3aeb64'
POSITION = re.compile(r'^([A-Za-z][\w .,&()\-]+?)[ \t]+([\d,]+)[ \t]+([\d,]+)[ \t]+(\d+\.\d{2})[ \t]*$', re.M)

# HK-listed security codes in the order shown in the June report. The same listed
# share class is checked against independent shares and fair values in 513180.
SYMBOLS = (
    '09863', '02513', '00100', '09988', '09888', '09626', '09618', '01024', '03690', '00700',
    '01698', '00780', '09961', '01810', '00241', '01211', '06690', '06618', '02015', '00300',
    '09866', '09868', '00285', '02382', '09660', '00992', '09999', '00981', '00020', '01347',
)


def read(path):
    return json.loads(path.read_bytes())


def checked(path, digest):
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError('Source SHA256 differs: ' + path.name)
    return path


def number(text):
    return int(text.replace(',', ''))


def extract_filing(path):
    actual = checked(path, INTERIM_SHA)
    pages = PdfReader(actual).pages
    identity = ' '.join(pages[1].extract_text().split())
    assert all(token in identity for token in ('03088', '09088', '83088', '30 June 2026'))
    statement_page = pages[6].extract_text()
    statement = ' '.join(statement_page.split())
    (net,) = re.findall(r'^[ \t]*NET ASSETS ATTRIBUTABLE TO UNITHOLDERS\s+([\d,]+)', statement_page, re.M)
    (assets,) = re.findall(r'TOTAL ASSETS ([\d,]+)', statement)
    (liabilities,) = re.findall(r'TOTAL LIABILITIES EXCLUDING NET ASSETS ATTRIBUTABLE TO UNITHOLDERS ([\d,]+)', statement)
    held = []
    for page in (14, 15):
        text = pages[page - 1].extract_text()
        assert 'As at 30 June 2026' in ' '.join(text.split())
        held.extend(dict(issuer=name.strip(), shares=number(shares), fairValueHkd=number(value),
                         reportedFundWeightPct=pct, pdfPage=page)
                    for name, shares, value, pct in POSITION.findall(text))
    (investment_total,) = re.findall(r'Total investments, at fair value\s+([\d,]+)', pages[14].extract_text())
    assert len(held) == len(SYMBOLS) == 30 and len({row['issuer'] for row in held}) == 30
    assert sum(row['fairValueHkd'] for row in held) == number(investment_total)
    assert number(assets) - number(liabilities) == number(net)
    return dict(reportPeriodEnd=PERIOD, currency='HKD', totalAssets=number(assets),
                liabilitiesExcludingNetAssets=number(liabilities), netAssets=number(net),
                listedEquityFairValue=number(investment_total), rows=held)


def parent_share_rows(direct_data):
    parser = run_path(str(DIRECT / 'reproduce.py'))
    source = direct_data['source']
    parent = PdfReader(checked(ROOT / source['path'], source['sha256']))
    text = '\n'.join(parser['position_page'](page.extract_text()) for page in parent.pages[4:])
    compact = ''.join(parser['section'](text, '7.4.1', '7.5').split())
    raw = re.findall(r'(\d{5})' + parser['HK_MARKET'] + parser['NUMBER'] + parser['NUMBER']
                     + r'(\d{1,2}\.\d{2})', compact)
    values = {code: (parser['num'](shares), parser['num'](fair)) for code, shares, fair, _ in raw}
    assert len(raw) == len(values) == len(direct_data['rows']) == 31
    assert all(values[row['code']][1] == D(row['fairValueCny']) for row in direct_data['rows'])
    return values


def build(checked_at):
    prior = read(checked(DIRECT / 'results.json', '794d66c1d3623f5efe804a0596536cf2833124207861006e2cc9beb8828e8a6e'))
    nested = read(checked(PRIOR_NESTED, '7455c2161b89f7e209fb7cfd63acbcef531b1d8d05990c8f2665a6b83800841f'))
    assert prior['periodEnd'] == PERIOD and nested['requiredNestedObservationDate'] == '2026-09-30'
    receipts = read(HERE / 'source-receipts.json')
    interim = receipts['interim']
    assert interim['url'] == INTERIM_URL and interim['sha256'] == INTERIM_SHA and interim['httpStatus'] == 200
    verified_at = datetime.fromisoformat(checked_at)
    for receipt in (receipts['listing'], interim, receipts['notice']):
        assert datetime.fromisoformat(receipt['requestedAt']) <= datetime.fromisoformat(receipt['receivedAt']) <= verified_at
    assert datetime.fromisoformat(LISTING_PUBLICATION) < datetime.fromisoformat(interim['requestedAt'])

    statement = read(HERE / 'statement.json')
    assert statement['reportPeriodEnd'] == PERIOD and statement['currency'] == 'HKD'
    positions = prior['funds']
    parent = nested['statusByPeriod'][PERIOD]
    parent_nav = D(parent['navCny'])
    fair = D(parent['nestedFairValueCny'])
    assert D(positions['513180']['netAssetsCny']) == parent_nav
    weights = {k: D(v) for k, v in prior['portfolio']['weights'].items()}
    assert weights == {'159920': D('0.25'), '513180': D('0.25'), '511010': D('0.50')}
    nav = D(statement['netAssets'])
    invested = D(statement['listedEquityFairValue'])
    assert invested == sum(row['fairValueHkd'] for row in statement['rows'])
    assert nav == D(statement['totalAssets'] - statement['liabilitiesExcludingNetAssets']) and nav > invested
    parent_share_data = parent_share_rows(positions['513180'])
    left = {row['code']: D(row['portfolioContribution']) for row in positions['159920']['rows']}
    right = {row['code']: D(row['portfolioContribution']) for row in positions['513180']['rows']}

    whole = weights['513180'] * fair / parent_nav
    fx_low, fx_high = D(0), D(2)
    rows, disclosure_differences = [], []
    for stock, code in zip(statement['rows'], SYMBOLS, strict=True):
        shares, value = D(stock['shares']), D(stock['fairValueHkd'])
        pshares, pvalue = parent_share_data[code]
        assert shares > 0 and value > 0
        fx_low = max(fx_low, (pvalue - D('.005')) * shares / (pshares * (value + D('.5'))))
        fx_high = min(fx_high, (pvalue + D('.005')) * shares / (pshares * (value - D('.5'))))
        fraction = value / nav
        computed = (fraction * 100).quantize(D('.01'), rounding=ROUND_HALF_UP)
        if D(stock['reportedFundWeightPct']) != computed:
            disclosure_differences.append(dict(code=code, reported=stock['reportedFundWeightPct'], computed=str(computed)))
        rows.append(dict(code=code, **stock, fundNavFraction=fraction,
                         impliedHkdPrice=(value / shares).quantize(D('.000001')),
                         nestedPortfolioContribution=whole * fraction,
                         byFund={'159920':left.get(code, D(0)), '513180Direct':right[code], '513180Via03088':whole*fraction},
                         totalKnownPortfolioFraction=left.get(code, D(0)) + right[code] + whole*fraction))
    assert fx_low <= D('0.86855') <= fx_high and fx_high-fx_low < D('0.00000001')
    indirect = {row['code']: row['nestedPortfolioContribution'] for row in rows}
    shared = [dict(code=code, directPortfolioFraction=left[code]+right[code],
                   through03088=indirect.get(code, D(0)), portfolioFraction=left[code]+right[code]+indirect.get(code,D(0)),
                   matchedLower=min(left[code],right[code]+indirect.get(code,D(0))))
              for code in left.keys() & right.keys()]
    shared.sort(key=lambda row:(-row['portfolioFraction'],row['code']))
    rows.sort(key=lambda row:(-row['fairValueHkd'],row['code']))
    assert len(indirect) == len(SYMBOLS) and set(indirect) < set(right) and len(shared) == prior['portfolio']['repeatedSecurityCount']
    stock_fraction = whole * invested / nav
    assert abs(sum(indirect.values()) - stock_fraction) < D('1e-37')
    return dict(
        schemaVersion=1, periodEnd=PERIOD, checkedAt=checked_at,
        scope='june_parent_etf_513180_with_03088_lookthrough',
        source=dict(**interim, exchangePublishedAt=LISTING_PUBLICATION, firstPublishedAt=None,
                    otherTradingCounters=['83088','09088'], currency='HKD'),
        fund=dict(code='03088', netAssetsHkd=statement['netAssets'], listedEquityFairValueHkd=statement['listedEquityFairValue'],
                  listedEquityCount=len(rows), listedEquityNavFraction=invested/nav, valuationRatioBounds=[fx_low, fx_high],
                  fundReportedWeightDifferences=disclosure_differences, rows=rows),
        portfolio=dict(weights=weights, parentFundHoldingFairValueCny=fair, holdingPortfolioFraction=whole,
                       portfolioFractionThroughListedEquities=stock_fraction, residualParentFundPortfolioFraction=whole-stock_fraction,
                       directEquityPortfolioFraction=D(prior['portfolio']['directEquityPortfolioFraction']),
                       knownEquityPortfolioFraction=D(prior['portfolio']['directEquityPortfolioFraction'])+stock_fraction,
                       repeatedSecuritiesCount=len(shared), allContributionsOfRepeatedSecurities=sum(x['portfolioFraction'] for x in shared),
                       matchedLowerContributions=sum(x['matchedLower'] for x in shared), repeatedSecurities=shared),
        september=dict(periodEnd='2026-09-30', verifiedNestedPositions=None, status='awaiting_same_date_fund_source'),
    )


def encoded(payload):
    return (json.dumps(payload,ensure_ascii=False,indent=2,default=str)+'\n').encode('utf-8')


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--check', action='store_true')
    cli.add_argument('--filing', type=Path, help='Independently verify the data against the original HKEX PDF.')
    cli.add_argument('--extract', type=Path, help='Extract and print factual tables from the exact HKEX PDF.')
    args = cli.parse_args()
    if args.extract:
        sys.stdout.buffer.write(encoded(extract_filing(args.extract)))
        raise SystemExit()
    if args.filing and (HERE / 'statement.json').read_bytes() != encoded(extract_filing(args.filing)):
        raise ValueError('The published statement data differ from the original HKEX PDF')
    archive = HERE / 'results.json'
    clock = read(archive)['checkedAt'] if args.check else datetime.now(UTC).isoformat()
    with localcontext() as context:
        context.prec = 48
        result = build(clock)
        if not args.check:
            result['checkedAt'] = datetime.now(UTC).isoformat()
        payload = encoded(result)
    if args.check:
        if archive.read_bytes() != payload:
            raise ValueError('The nested holdings did not reproduce')
        print('PASS 30 HKEX interim holdings, reconciled NAV and look-through contributions')
    else:
        sys.stdout.buffer.write(payload)
