"""Read-only acceptance cases for the dashboard and its Agent API."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = ('2026-10-30', '2026-11-12', '2026-11-20', '2026-11-23', '2026-11-26', '2026-11-27',
            '2026-12-09', '2026-12-10')
API = '/api/v6/backtest'
STANDARD = dict(start='2026-11-23', end='2026-11-27', capital='100000',
                fees='base', weights='1,0,0,1', rebalance='hold')
D = Decimal


def check(base):
    def get(path, params=None, status=200):
        url = base + path + ('?' + urlencode(params) if params else '')
        try:
            request = urlopen(url, timeout=90)
        except HTTPError as exc:
            request = exc
        with request as response:
            if response.status != status:
                raise AssertionError(f'{path}: expected HTTP {status}, got {response.status}')
            return json.load(response)

    def require(test, case):
        if not test:
            raise AssertionError(case)

    options = {}
    for v, through in enumerate(VERSIONS, 1):
        opt = get(f'/api/v{v}/backtest/options')
        require(opt['last'] == through, f'v{v} date drift')
        if v > 1:
            require(opt['dataVersion'] == 'verified-' + through, f'v{v} identity drift')
        options[f'v{v}'] = through

    market = get('/api/v6/market-data')
    coverage = market['coverage']
    require(set(coverage) == {'510300','511010','513500','159920'}, 'Four tickers required')
    for symbol, item in coverage.items():
        bars = market['candles'][symbol]
        dates = [r[0] for r in bars]
        require(dates == sorted(set(dates)) and len(bars) == item['quotes'], f'{symbol}: invalid bars')
        require(item['backtestWindows'][-1][1] == options['v6'], f'{symbol}: invalid admitted horizon')
    require(len(coverage['513500']['backtestWindows']) == 2, 'S&P split discontinuity')
    require(market['sessions'] == len(market['curve']) and market['asOf'] == market['curve'][-1][0],
            'Forward curve identity')
    invalid = [
        dict(STANDARD, end='2026-11-30'),
        dict(STANDARD, capital='0'),
        dict(STANDARD, weights='0,0,0,0'),
        dict(STANDARD, start='2022-03-28', end='2022-03-31', weights='0,1,0,1'),
    ]
    for params in invalid:
        require('error' in get(API, params, 400), 'Missing input rejection')

    require('error' in get('/api/v5/backtest', STANDARD, 400), 'Old version must reject November 27')

    scenarios = {
        'allocation':'hold', 'installments':'hold', 'trend_120':'monthly',
        'multifactor_v1':'signal', 'multifactor_volume_v1':'signal',
        'multifactor_kdj_v1':'signal', 'multifactor_adx_v1':'signal',
    }
    models = {}
    for model, order in scenarios.items():
        args = dict(STANDARD, model=model, rebalance=order)
        if model == 'installments':
            args['installments'] = '3'
        first = get(API+'/replay', dict(args,step='1'))
        all_days = get(API+'/replay', dict(args,step='all'))
        require(first['frames'] == all_days['frames'][:1], f'{model}: first frame depends on run mode')
        require(len(all_days['frames']) == 5 and all_days['frames'][-1]['date'] == '2026-11-27',
                f'{model}: replay date mismatch')
        count = 0
        for frame in all_days['frames']:
            marked = sum(D(frame['bars'][s]['close'])*units for s,units in frame['holdings'].items())
            require(D(frame['equity']) == marked+D(frame['cash'])+D(frame['receivables']),
                    f'{model}: equity reconciliation')
            for fill in frame['orders']:
                require(fill['signal'] < frame['date'] and not fill['filled'] % 100,
                        f'{model}: execution time or lot size')
                count += bool(fill['filled'])
        models[model] = dict(frames=len(all_days['frames']), fills=count, endingEquity=all_days['frames'][-1]['equity'])

    halts = {}
    for last_day, start in [('2026-11-24','2026-11-23'),('2026-11-25','2026-11-24'),('2026-11-26','2026-11-25'),('2026-11-27','2026-11-26')]:
        orders = get(API,dict(STANDARD,start=start,end=last_day,weights='0,1,0,1'))['orders']
        sp = next(o for o in orders if o['symbol']=='513500')
        treasury = next(o for o in orders if o['symbol']=='511010')
        require(treasury['filled'] > 0, 'Treasury leg should execute independently')
        expected = last_day in ('2026-11-24', '2026-11-25')
        require((sp['reason']=='opening_halt' and sp['filled']==0) if expected else sp['filled']>0,
                'Opening halt or primary redemption incorrectly applied')
        halts[last_day] = dict(sp500=sp['filled'],treasury=treasury['filled'],reason=sp['reason'])

    defaults = {}
    for filename, op in [('default-methods.json','method-windows'),('default-technical.json','technical-factors')]:
        saved = json.loads((ROOT/'reports/2026-11-30-nov27-replay'/filename).read_bytes())
        result = get(API+'/'+op, saved['parameters'])
        require(result == saved, f'{op} archive differs')
        defaults[op] = {year:next(iter(rows.values()))['count'] for year,rows in result['periods'].items()}

    params = dict(STANDARD,start='2021-10-29',end='2022-11-04',weights='1,0,0,1|0,0,0,1')
    comparison = get(API+'/compare', params)
    detail = get(API+'/overlay', comparison['overlays']['A']['1'])
    a,b = detail['portfolios']
    delta = D(b['summary']['pnl'])-D(a['summary']['pnl'])
    holding = detail['attribution']['holding']['differences']['B-A']['totals']
    gap = detail['attribution']['dailyGaps']['B-A']['days']
    require(delta == D(holding['net']) == sum(D(row['change']) for row in gap) == D(gap[-1]['cumulative']),
            'Daily and full-period PnL differences do not reconcile')
    require(delta == sum(D(holding[k]) for k in ('price','dividend','commission','slippage')),
            'ETF attribution components do not reconcile')

    catalog = get('/strategy-catalog.json')
    graph = catalog['graph']
    ids = {node['id'] for node in graph['nodes']}
    require(len(catalog['entries'])==11 and all(e['source'] in ids and e['target'] in ids for e in graph['edges']),
            'Strategy catalog or graph references are invalid')
    archived = {k:get(p) for k,p in {
        'olderChange':'/api/v2/backtest/data-change',
        'newerChange':'/api/v3/backtest/data-change',
        'newWindowAttribution':'/api/v2/backtest/new-window-attribution',
    }.items()}
    require(len(archived['olderChange']['newSessions'])==9 and len(archived['newerChange']['newSessions'])==6,
            'Archived versions must retain their dated evidence')

    newest = get('/api/v7/market-data')
    evidence = get('/api/v7/backtest/evidence')
    added = evidence['addedSessions']
    require(len(added) == 8 and added[-1] == options['v7'], 'December evidence scope')
    require(newest['asOf'] == market['asOf'] and newest['curve'] == market['curve'],
            'Historical version must not alter the forward account')
    for symbol, candles in newest['candles'].items():
        old = [row for row in market['candles'][symbol] if row[0] <= options['v6']]
        require(candles[:-len(added)] == old and
                [row[0] for row in candles[-len(added):]] == added, f'{symbol}: December price prefix')
    new_halts = {}
    for start, end in zip((options['v6'], *added[:-1]), added, strict=True):
        orders = get('/api/v7/backtest', dict(STANDARD, start=start, end=end, weights='0,1,0,1'))['orders']
        stop = next(order for order in orders if order['symbol'] == '513500')
        treasury = next(order for order in orders if order['symbol'] == '511010')
        require(treasury['filled'] > 0, f'{end}: treasury leg blocked')
        if end in evidence['openingHalts']:
            require(stop['reason'] == 'opening_halt' and stop['filled'] == 0, f'{end}: invalid halt handling')
            new_halts[end] = stop['reason']
        else:
            require(stop['filled'] > 0, f'{end}: unexpected blocked order')
    require('error' in get('/api/v7/backtest', dict(STANDARD, end='2026-12-10'), 400),
            'v7 accepted an unadmitted day')
    new_defaults = {}
    for filename, op in [('default-methods.json', 'method-windows'), ('default-technical.json', 'technical-factors')]:
        saved = json.loads((ROOT/'reports/2026-12-11-dec09-replay'/filename).read_bytes())
        result = get('/api/v7/backtest/' + op, saved['parameters'])
        require(result == saved, f'{op} December archive differs')
        new_defaults[op] = {year: next(iter(rows.values()))['count'] for year, rows in result['periods'].items()}

    dec10 = options['v8']
    v8_market = get('/api/v8/market-data')
    v8_audit = get('/api/v8/backtest/evidence')
    require(v8_audit['addedSessions'] == v8_audit['openingHalts'] == [dec10], 'December 10 admission scope')
    require(v8_market['asOf'] == newest['asOf'] and v8_market['curve'] == newest['curve'],
            'December 10 historical admission changed the forward account')
    require({symbol for symbol in v8_market['candles']} == set(newest['candles']), 'December 10 quote symbols')
    for symbol, rows in v8_market['candles'].items():
        require(rows[:-1] == newest['candles'][symbol] and rows[-1][0] == dec10,
                f'{symbol}: December 10 append-only prefix')
    params = dict(STANDARD, start=options['v7'], end=dec10, weights='0,1,0,1')
    orders = {row['symbol']: row for row in get('/api/v8/backtest', params)['orders']}
    require(orders['513500']['filled'] == 0 and orders['513500']['reason'] == 'opening_halt',
            'December 10 S&P opening order must stay blocked')
    require(orders['511010']['filled'] > 0, 'December 10 treasury order must execute independently')
    require('error' in get('/api/v8/backtest', dict(params, end='2026-12-11'), 400),
            'v8 accepted an unadmitted day')
    dec10_defaults = {}
    for filename, op in [('default-methods.json', 'method-windows'), ('default-technical.json', 'technical-factors')]:
        saved = json.loads((ROOT/'reports/2026-12-11-dec10-replay'/filename).read_bytes())
        result = get('/api/v8/backtest/' + op, saved['parameters'])
        require(result == saved, f'{op} December 10 archive differs')
        dec10_defaults[op] = {year: next(iter(rows.values()))['count'] for year, rows in result['periods'].items()}
    return dict(versions=options, newSessions=added, newOpeningHalts=new_halts, newDefaultWindowCounts=new_defaults,
                december10=dict(through=dec10, openingOrders=orders, windowCounts=dec10_defaults),
                forwardAsOf=market['asOf'], forwardSessions=market['sessions'],
                marketCoverage=coverage, rejectedInputs=len(invalid), replay=models,
                openingOrders=halts, defaultWindowCounts=defaults,
                sameWindow=dict(start=detail['parameters']['start'],end=detail['parameters']['end'],
                                days=len(gap),pnlGap=str(delta),parts=holding),
                catalog=dict(entries=len(catalog['entries']),nodes=len(ids),edges=len(graph['edges'])),
                archiveEndpoints=list(archived))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True, help='URL of the internal read-only dashboard')
    args = parser.parse_args()
    print(json.dumps(check(args.base.rstrip('/')),ensure_ascii=False,indent=2))
