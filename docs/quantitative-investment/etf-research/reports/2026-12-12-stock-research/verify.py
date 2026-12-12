from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_CEILING, ROUND_HALF_UP
from hashlib import sha256
import json, sys
from pathlib import Path

project=Path.cwd()
report=project/'site/stock-research.json'
body=json.loads(report.read_bytes())
quotes={day:tuple(D(str(x)) for x in prices) for day,*prices in body['candles']}
days=tuple(quotes)
params=body['assumptions']
initial=D(params['initialCashCny'])
CENT=D('.01')
def rounded(value): return value.quantize(CENT,rounding=ROUND_HALF_UP)
verified=[]
for scenario in body['scenarios']:
    cash, shares, top=initial,0,initial
    orders={item['day']:item for item in scenario['orders']}
    holdings_on_record={}
    worst=D(0)
    peak_date=days[0]
    loss_peak,loss_trough=days[0],days[0]
    for day, _, _ in scenario['daily']:
        if day in orders:
            order=orders[day]
            raw=quotes[day][0]
            fill=(raw*(1+D(params['slippageBps'])/10000)).quantize(CENT,rounding=ROUND_CEILING)
            assert days.index(day)==days.index(order['signalDay'])+1 and D(order['fillPrice'])==fill
            notional=fill*order['shares']
            commission=rounded(max(notional*D(params['commissionRate']),D(params['minimumCommissionCny'])))
            transfer=rounded(notional*D(params['transferRate']))
            assert order['shares']>0 and order['shares']%100==0
            assert D(order['commissionCny'])==commission and D(order['transferFeeCny'])==transfer
            assert D(order['totalDebitCny'])==notional+commission+transfer<=D(order['budgetCny'])
            additional_lot=(order['shares']+100)*fill
            assert additional_lot+rounded(max(additional_lot*D(params['commissionRate']),D(params['minimumCommissionCny'])))+rounded(additional_lot*D(params['transferRate']))>D(order['budgetCny'])
            cash-=notional+commission+transfer
            shares+=order['shares']
        holdings_on_record[day]=shares
        cash+=sum(D(e['perShare'])*holdings_on_record[e['recordDate']]
                  for e in body['dividendEvents'] if e['payDate']==day)
        equity=cash+shares*quotes[day][3]
        if equity>=top:
            top=equity
            peak_date=day
        dd=100*(equity/top-1)
        if dd<worst:
            worst,loss_peak,loss_trough=dd,peak_date,day
        obs=scenario['daily'][days.index(day)]
        assert D(obs[1])==equity and D(obs[2])==dd.quantize(D('.0001'),rounding=ROUND_HALF_UP)
    assert D(scenario['endingEquityCny'])==equity and D(scenario['pnlCny'])==equity-initial
    assert D(scenario['cashCny'])==cash and scenario['finalShares']==shares
    assert scenario['peak']==loss_peak and scenario['trough']==loss_trough
    assert D(scenario['maxDrawdownPct'])==worst.quantize(D('.0001'),rounding=ROUND_HALF_UP)
    recover_benchmark=D(scenario['daily'][days.index(loss_peak)][1])
    recover=next((d for d,e,_ in scenario['daily'][days.index(loss_trough)+1:] if D(e)>=recover_benchmark),None)
    assert scenario['recovery']==recover
    verified.append(dict(scenario=scenario['id'],sessions=len(days),orders=len(orders),
                         dividends=len(scenario['dividendPayments']),endingEquityCny=str(equity)))
delta = D(body['scenarios'][1]['endingEquityCny'])-D(body['scenarios'][0]['endingEquityCny'])
proof=dict(schemaVersion=1,status='verified',verifiedAt=datetime.now(timezone.utc).isoformat(),
           reportSha256=sha256(report.read_bytes()).hexdigest(),
           testedClosingObservations=sum(row['sessions'] for row in verified),
           installmentsMinusSingleCny=str(delta),verifiedScenarios=verified)
if len(sys.argv)>1:
    Path(sys.argv[1]).write_bytes((json.dumps(proof,indent=2)+'\n').encode())
print(json.dumps(proof))
