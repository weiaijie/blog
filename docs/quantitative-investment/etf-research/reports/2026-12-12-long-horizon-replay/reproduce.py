"""Replay the seven fixed models and four benchmarks from the domestic common start."""
import argparse
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXED = ROOT / 'reports/2026-12-12-etf-v9-scheduled-release/runtime/comparison.json'
D = Decimal


def run(base, case, start, end):
    query = dict(start=start, end=end, capital='100000', fees='base', step='all',
                 weights=case['weights'], model=case['model'], rebalance=case['rebalance'])
    path = '/api/v9/backtest/replay?' + urlencode(query)
    try:
        with urlopen(base.rstrip('/') + path, timeout=180) as response:
            raw = response.read()
    except HTTPError as error:
        if error.code != 400:
            raise
        return dict(id=case['id'], query=query, status=400, reason=json.loads(error.read()))
    replay = json.loads(raw, parse_float=D)
    frames = replay['frames']
    if (frames[0]['date'], frames[-1]['date'], len(frames)) != (start,end,replay['totalSessions']):
        raise ValueError('Requested interval was truncated')
    peak = D('100000')
    lowest = D(0)
    previous = None
    for frame in frames:
        equity = D(frame['equity'])
        if previous and frame['date'] <= previous:
            raise ValueError('Replay dates are not strictly increasing')
        previous = frame['date']
        peak = max(peak,equity)
        drawdown = equity / peak - 1
        if abs(drawdown-D(frame['drawdown'])) > D('0.00000001'):
            raise ValueError('Drawdown differs from the equity path')
        lowest = min(lowest,drawdown)
    capital = D('100000')
    equity = D(frames[-1]['equity'])
    if D(frames[0]['equity']) != capital or equity-capital != D(frames[-1]['pnl']):
        raise ValueError('Cash or terminal P&L differs')
    elapsed = (date.fromisoformat(end)-date.fromisoformat(start)).days
    annual = (equity/capital)**(D('365.25')/elapsed)-1
    return dict(id=case['id'], query=query, status=200, sessions=len(frames), finalCny=str(equity),
                annualPercent=str(round(annual*100,4)), maxDrawdownPercent=str(round(-lowest*100,4)),
                responseSha256=sha256(raw).hexdigest())


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base', required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    fixed = json.loads(FIXED.read_bytes())
    rows = [run(a.base, case, '2019-03-20', fixed['newThrough']) for case in fixed['scenarios']]
    five_year_dates = [('2019-12-11', '2024-12-11'), ('2020-12-11', '2025-12-11'),
                       ('2021-12-10', '2026-12-10')]
    eligible = {row['id'] for row in rows if row['status'] == 200}
    five_year = [run(a.base, case, start, end) for case in fixed['scenarios'] if case['id'] in eligible
                 for start, end in five_year_dates]
    segments = [run(a.base, case, start, end) for case in fixed['scenarios'] if case['group'] == 'markets'
                for start, end in [('2019-03-20','2022-03-28'), ('2022-03-30',fixed['newThrough'])]]
    if any(r['status'] != 200 for r in five_year + segments):
        raise ValueError('A separately requested window was rejected')
    with a.out.open('x',encoding='utf-8',newline='\n') as f:
        f.write(json.dumps(dict(annualDays='365.25', scenarios=rows, fiveYearStarts=five_year, splitBenchmarks=segments),indent=2,ensure_ascii=False)+'\n')
    for row in rows:
        print(row['id'],row['status'],row.get('finalCny'),row.get('annualPercent'),row.get('maxDrawdownPercent'))
