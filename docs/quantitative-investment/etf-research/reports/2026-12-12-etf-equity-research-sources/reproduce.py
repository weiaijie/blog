"""Reproduce the June bank exposures and the monthly-start CYPC experiment."""
import argparse
from bisect import bisect_left
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import a_share_research as stock


INPUTS = {
    '2026-12-12-ah-interim-full-holdings/results.json':
        '8dfc265538cac71ac23fcdf75e3193407173e6405b8b4ba6fbe9955b1a0f2e68',
    '2026-12-12-hk-h1-full-direct-equity/results.json':
        '794d66c1d3623f5efe804a0596536cf2833124207861006e2cc9beb8828e8a6e',
    '2026-12-12-research-scope-expansion/direct-stock-overlap.json':
        'e51f76ea2176f4c87751062807d793f791aba5bf16bb13db213755460b0cbdf1',
}


def load_checked(path):
    data = (ROOT / 'reports' / path).read_bytes()
    if hashlib.sha256(data).hexdigest() != INPUTS[path]:
        raise ValueError(f'Disclosure snapshot changed: {path}')
    return json.loads(data)


def holdings():
    ah, hk, domestic = [load_checked(path) for path in INPUTS]
    if {r['periodEnd'] for r in (ah, hk, domestic)} != {'2026-06-30'}:
        raise ValueError('Reporting periods do not match')
    mainland = {r['code']: r for r in domestic['stocks']}
    comparison = ah['comparisons']['mainland_300_hang_seng']
    confirmed = {r['byFund']['510300']['security']: r['byFund']['159920']['security']
                 for r in comparison['issuers']}
    abc = json.loads((HERE / 'abc-identity-receipt.json').read_bytes())
    if (abc['sha256'] != '9cf16ff6adc7456d6e9cd4d6a434994da0c822f3745906d02b3fa3c8b99eab7d'
            or (abc['aCode'], abc['hCode'], abc['page'], abc['sourceRow']) != ('601288', '01288', 4, 50)):
        raise ValueError('ABC cross-listing evidence changed')
    confirmed[abc['aCode']] = abc['hCode']
    hk_fund = hk['funds']['159920']
    positions = {r['code']: D(r['fairValueCny']) for r in hk_fund['rows']}
    if len(positions) != 93 or sum(positions.values()) != D(hk_fund['marketTableFairValueCny']):
        raise ValueError('Hong Kong direct equities do not reconcile')
    cn_nav = D(domestic['allFundSources']['510300']['netAssetsCny'])
    hk_nav = D(hk_fund['netAssetsCny'])
    rows = []
    for a in ('601398', '601288', '601988', '601939'):
        h = confirmed[a]
        a_value = D(mainland[a]['byFund']['510300']['fairValueCny'])
        h_value = positions.get(h, D(0))
        a_weight = a_value / cn_nav
        h_weight = h_value / hk_nav
        rows.append(dict(a=a, h=h, issuer=mainland[a]['name'], aFairValueCny=str(a_value),
                         hFairValueCny=str(h_value), hDirectRow=h in positions,
                         baselineA=str(a_weight * D('.25')), baselineH=str(h_weight * D('.25')),
                         baselineCombined=str((a_weight + h_weight) * D('.25')),
                         withASleeve=str((a_weight + h_weight) * D('.225') + D('.0125'))))
    aggregate = {key: str(sum(D(r[key]) for r in rows)) for key in
                 ('baselineA', 'baselineH', 'baselineCombined', 'withASleeve')}
    return dict(periodEnd=ah['periodEnd'], weights=comparison['weights'],
                alternateWeights={'510300': '0.225', '159920': '0.225', '511010': '0.50',
                                  'eachOfFourDirectAShares': '0.0125'},
                navCny={'510300': str(cn_nav), '159920': str(hk_nav)},
                inputsSha256=INPUTS, banks=rows, sumOfFourIssuers=aggregate)


def monthly_entries():
    sessions, bars, quote_ready, calendar_hash = stock.verified_quotes()
    events, _, coverage = stock.verified_dividends()
    starts = [i for i, day in enumerate(sessions)
              if i == 0 or day.month != sessions[i - 1].month]
    by_horizon = {}
    for years in (1, 2):
        rows = []
        nonoverlap = []
        for i in starts:
            start = sessions[i]
            end_i = bisect_left(sessions, start.replace(year=start.year + years))
            if end_i == len(sessions):
                continue
            window = sessions[i:end_i + 1]
            end = window[-1]
            if not nonoverlap or str(start) > nonoverlap[-1]['end']:
                nonoverlap.append(dict(start=str(start), end=str(end)))
            row = dict(start=str(start), end=str(end), observations=len(window))
            for method, expected in [('single', 1), ('monthly', 3)]:
                account = stock.simulate(window, bars, events, stock.CAPITAL, method)
                orders = account['orders']
                if len(orders) != expected or sum(D(o['budgetCny']) for o in orders) != stock.CAPITAL:
                    raise ValueError('The schedule did not attempt the entire initial budget')
                end_equity = D(account['endingEquityCny'])
                ann = (end_equity / stock.CAPITAL) ** (D('365.25') / (end - start).days) - 1
                row[method] = {key: account[key] for key in (
                    'pnlCny', 'endingEquityCny', 'maxDrawdownPct', 'peak', 'trough', 'recovery',
                    'orders', 'attribution')}
                row[method].update(annualizedPct=str(ann * 100),
                                   profitable=end_equity > stock.CAPITAL, meets4=ann >= D('.04'))
            row['monthlyMinusSingleCny'] = stock.cny(D(row['monthly']['pnlCny']) - D(row['single']['pnlCny']))
            rows.append(row)
        summary = {}
        for method in ('single', 'monthly'):
            worst = min(rows, key=lambda r: D(r[method]['pnlCny']), default=None)
            summary[method] = dict(profitable=sum(r[method]['profitable'] for r in rows),
                                   meets4=sum(r[method]['meets4'] for r in rows),
                                   worstStart=worst['start'] if worst else None,
                                   worstEnd=worst['end'] if worst else None,
                                   worstPnlCny=worst[method]['pnlCny'] if worst else None)
        diffs = [D(r['monthlyMinusSingleCny']) for r in rows]
        by_horizon[str(years)] = dict(startCount=len(starts), matured=len(rows),
                                      immature=len(starts)-len(rows), nonOverlapping=nonoverlap,
                                      singleAhead=sum(n < 0 for n in diffs),
                                      monthlyAhead=sum(n > 0 for n in diffs), ties=diffs.count(0),
                                      byMethod=summary, windows=rows)
    return dict(symbol=stock.SYMBOL, initialCashCny=str(stock.CAPITAL),
                first=str(sessions[0]), through=str(sessions[-1]), sessions=len(sessions),
                sourceReadyAt=quote_ready.isoformat(), dividendsCheckedAt=coverage['checkedAt'],
                calendarSha256=calendar_hash, priceManifest=stock.PRICE_SEAL,
                dividendManifest=stock.NOTICE_SEAL, byYears=by_horizon)


def check_stock_values(report):
    """Reconstruct closing balances from completed orders and the published stock inputs."""
    stock_report = json.loads((ROOT / 'site/stock-research.json').read_bytes(), parse_float=D)
    by_day = {row[0]: row[4] for row in stock_report['candles']}
    events = stock_report['dividendEvents']
    checks = 0
    for horizon in report['changjiangMonthlyStarts']['byYears'].values():
        for pair in horizon['windows']:
            for method in ('single', 'monthly'):
                result = pair[method]
                peak = stock.CAPITAL
                max_drawdown = D(0)
                for day, close in by_day.items():
                    if not pair['start'] <= day <= pair['end']:
                        continue
                    orders = [o for o in result['orders'] if o['day'] <= day]
                    held = sum(o['shares'] for o in orders)
                    spent = sum(D(o['totalDebitCny']) for o in orders)
                    earned = sum(D(event['perShare']) * sum(
                        o['shares'] for o in orders if o['day'] <= event['recordDate']
                    ) for event in events if event['exDate'] <= day)
                    equity = stock.CAPITAL - spent + earned + held * close
                    peak = max(peak, equity)
                    max_drawdown = min(max_drawdown, equity / peak - 1)
                    checks += 1
                if (equity != D(result['endingEquityCny']) or
                        stock.pct(max_drawdown) != result['maxDrawdownPct']):
                    raise ValueError(f'Independent stock mark failed for {pair["start"]} {method}')
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = dict(holdings=holdings(), changjiangMonthlyStarts=monthly_entries())
    payload = (json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode()
    path = HERE / 'results.json'
    if args.check:
        if payload != path.read_bytes():
            raise ValueError('Generated results differ from saved results')
        checks = check_stock_values(report)
        print(f'Verified bank holdings and stock accounts using {checks} daily marks')
    else:
        with path.open('xb') as out:
            out.write(payload)


if __name__ == '__main__':
    main()
