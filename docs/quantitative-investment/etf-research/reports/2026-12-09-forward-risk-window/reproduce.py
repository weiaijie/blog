"""Apply the existing risk thresholds to the latest published forward ledger."""

import argparse
from decimal import Decimal
from itertools import pairwise
import json
from math import isclose
from pathlib import Path

from audit_forward_ledger import published_forward_inputs
from etf_research.policy_events import instant
from etf_research.publication import sha
from etf_research.risk_monitor import analyze, load_config
from etf_research.rolling_alerts import RULES, episodes, metrics as rolling_metrics, states


PROJECT = Path(__file__).resolve().parents[2]
CUTOFF = instant('2026-12-08T22:20:00.656876+08:00')
CONFIG = PROJECT/'config/research.json'


def daily_checks(rows, settings):
    equity = [Decimal(row['equity']) for row in rows]
    day_moves = [(row['date'], current/previous-1)
                 for (previous,current),row in zip(pairwise(equity),rows[1:],strict=True)]
    drawdowns, peak = [], equity[0]
    for amount in equity:
        peak = max(peak,amount)
        drawdowns.append(1-amount/peak)
    day, change = max(day_moves,key=lambda row:abs(row[1]))
    return dict(biggestDailyMove=dict(day=day,value=str(change)),
                dailyWarningDates=[day for day,move in day_moves if abs(move)>Decimal(str(settings['daily_move_warning']))],
                drawdownWarningDates=[row['date'] for row,dd in zip(rows,drawdowns,strict=True)
                                      if dd>Decimal(str(settings['drawdown_warning']))],
                maxDrawdown=str(max(drawdowns)), currentDrawdown=str(drawdowns[-1]))


def reproduce(observed=CUTOFF):
    state, metrics, prices, days, _ = published_forward_inputs(PROJECT,observed)
    settings = load_config(CONFIG,PROJECT)['risk']
    accounts = {}
    for name, account in state['portfolios'].items():
        rows = account['daily']
        dates = [row['date'] for row in rows]
        equity = [row['equity'] for row in rows]
        risk = analyze(dates,equity,settings)
        independent = daily_checks(rows,settings)
        references = (
            (risk['max_close_drawdown'], independent['maxDrawdown']),
            (risk['current_drawdown'], independent['currentDrawdown']),
            (risk['total_return'], metrics['progress'][name]['netReturn']),
            (risk['max_close_drawdown'], metrics['progress'][name]['maxCloseDrawdown']),
        )
        if any(not isclose(float(a),float(b),rel_tol=0,abs_tol=1e-12) for a,b in references):
            raise ValueError(f'Risk summary does not reconcile for {name}')
        daily = rolling_metrics(equity,dates,settings)
        rules = {}
        for key, (_,column,_,_) in RULES.items():
            flags = states(daily[column],key,settings)
            rules[key] = dict(endState=str(flags[-1]), warningEpisodes=episodes(name,key,dates,flags))
        if set(risk['alerts']) != {key for key,row in rules.items() if row['endState']=='active'}:
            raise ValueError(f'End-of-period risk warnings differ for {name}')
        accounts[name] = dict(risk, **independent, ruleEpisodes=rules)
    return dict(schemaVersion=1, accountThrough=state['as_of'], asOf=observed.isoformat(),
                checkpointSha256=state['checkpoint_sha256'], settingsSha256=sha(CONFIG), riskSettings=settings,
                storedValuations=len(days), observedReturnIntervals=len(days)-1,
                riskWindowShortfall=max(0,settings['lookback_returns']-len(days)+1),
                publicationReadyAt=prices['availableAt'], accounts=accounts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', type=instant, default=CUTOFF)
    args = parser.parse_args()
    print(json.dumps(reproduce(args.as_of), ensure_ascii=False, indent=2, allow_nan=False))
