"""Reproduce five years of cash-dividend buy-and-hold comparisons from the two captures."""
from datetime import date, datetime, timezone
from decimal import Decimal as D, ROUND_CEILING
from hashlib import sha256
import html
import json
from pathlib import Path
import re
import sys
import unicodedata
from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'scripts')]
from a_share_research import CAPITAL, CENT, COSTS, LOT, cny, pct, entry_schedule, shares_volume
from compare_three_markets import metrics
from etf_research.accounting import Dividend, InstrumentRules, Ledger
from etf_research.admission import sessions_between
from etf_research.baselines import debit, guard_reason
from etf_research.exchange_calendar import BASE_SHA, calendar_at
from etf_research.official_history import parse_dayk

PRIMARY = ROOT/'data/snapshots/2026-12-12-hydropower-five-year'
EXTRA = PRIMARY.with_name(PRIMARY.name+'-supplement')
START, END = date(2021,12,9), date(2026,12,11)
CODES = ['600900','600025','600886','600674','600236']


def need(check, reason):
    if not check:
        raise ValueError(reason)


def verified(folder, code):
    calls = json.loads((folder/'requests.json').read_bytes())[code]
    for row in calls:
        need(row.get('status') == 200 and sha256((folder/(code+'-'+row['name'].lower())).read_bytes()).hexdigest() == row['sha256'], 'Source receipt mismatch')
    return calls


def corporate_actions(code):
    source = EXTRA if code=='600025' else PRIMARY
    catalog = json.loads((source/(code+'-announcements.json')).read_bytes())
    rows = catalog['announcements']
    need(len(rows) == catalog['totalRecordNum'] and len(rows)>0,'Announcement list incomplete')
    events = []
    for row in rows:
        path = source/(code+'-'+Path(row['adjunctUrl']).name.lower())
        need(row['secCode']==code,'Wrong issuer')
        s = unicodedata.normalize('NFKC',''.join(PdfReader(path).pages[0].extract_text().split()))
        amount = re.search(r'每股现金红利([0-9.]+)元',s)
        pattern = r'A股(20\d\d/\d{1,2}/\d{1,2})[-—–－]+(20\d\d/\d{1,2}/\d{1,2})(20\d\d/\d{1,2}/\d{1,2})(?!\d)'
        dates = re.search(pattern,s)
        need(code in s and amount and dates, 'Unrecognised official notice '+path.name)
        stamp = row['adjunctUrl'].split('/')[1]
        events.append(Dividend(code, date.fromisoformat(stamp), *(datetime.strptime(d,'%Y/%m/%d').date() for d in dates.groups()), D(amount[1])))
    source_html=(EXTRA/(code+'-bonus.html')).read_bytes().decode('gb18030')
    tables=re.findall(r'<table\b.*?</table>',source_html,re.I|re.S)
    bonus, = [t for t in tables if '红股上市日' in t]
    rights, = [t for t in tables if '配股价格' in t]
    def plain(t):
        return ' '.join(html.unescape(re.sub(r'<[^>]+>',' ',t)).split())
    need(not any(str(START) <= day <= str(END) for day in re.findall(r'\d{4}-\d\d-\d\d',plain(rights))), 'Rights issue requires review')
    match=[]
    for tr in re.findall(r'<tr\b.*?</tr>', bonus, re.I|re.S):
        cols=[plain(x) for x in re.findall(r'<td\b.*?</td>',tr,re.I|re.S)]
        if len(cols)<7 or cols[4]!='实施' or not str(START)<=cols[5]<=str(END): continue
        need(D(cols[1])==D(cols[2])==0,'Bonus shares require separate accounting')
        match.append((cols[6],cols[5],D(cols[3])/10))
    need(sorted(match)==sorted((str(e.record_date),str(e.ex_date),e.per_share) for e in events),'Official and independent dividend records differ')
    return sorted(events,key=lambda e:e.record_date)


def market(code,days):
    raw=(PRIMARY/(code+'-sse.json')).read_bytes()
    bars=parse_dayk(raw,code)
    vol={str(r[0]):r[5] for r in json.loads(raw)['kline']}
    sina={date.fromisoformat(r['day']):r for r in json.loads((PRIMARY/(code+'-sina.json')).read_bytes())}
    tx={}
    for year in range(START.year,END.year+1):
        data=json.loads((EXTRA/f'{code}-tencent-{year}.json').read_bytes())['data']['sh'+code]
        for row in data['day']:
            day=date.fromisoformat(row[0])
            need(day not in tx,'Overlapping quote slices')
            tx[day]=row
    missing=[str(d) for d in days if d not in bars or d not in sina or d not in tx]
    need(not missing,'Missing prices on '+', '.join(missing))
    for d in days:
        official=tuple(bars[d][k] for k in ('open','high','low','close'))
        need(official==tuple(D(sina[d][k]) for k in ('open','high','low','close'))==tuple(D(tx[d][i]) for i in (1,3,4,2)), 'OHLC differs '+str(d))
        need(shares_volume(vol[d.strftime('%Y%m%d')])==shares_volume(sina[d]['volume']), 'Volume differs '+str(d))
    return bars


def account(code,days,bars,events,policy):
    ledger=Ledger(days,events,cash=CAPITAL,holdings={},costs=COSTS,lot_size=LOT,instruments={code:InstrumentRules(LOT,CENT,False)})
    planned=entry_schedule(days,policy,CAPITAL)
    rows,orders=[],[]
    for i,d in enumerate(days):
        ledger.open_session(d)
        if d in planned:
            b=bars[d]
            fill=(b['open']*(1+COSTS.slippage_bps/10000)).quantize(CENT,rounding=ROUND_CEILING)
            reason=guard_reason(b['open'],bars[days[i-1]]['close'],fill,ex_day=any(e.ex_date==d for e in events))
            if reason is None and (not b['low']<=fill<=b['high'] or b['low']==b['high']):
                reason='modeled_price_unconfirmed_in_daily_range'
            if reason:
                orders.append(dict(day=str(d),shares=0,fill=None,commission='0',transfer='0',reason=reason))
            else:
                budget=min(ledger.available_cash,planned[d])
                qty=int(budget//(LOT*fill))*LOT
                rate=D('0.00002') if d<date(2022,4,29) else D('0.00001')
                while qty and debit(qty,fill,COSTS)+D(cny(qty*fill*rate))>budget:
                    qty-=LOT
                need(qty>0,'Zero lots at entry')
                trade=ledger.trade(code,'buy',qty,b['open'],signal_date=days[i-1])
                need(trade['fill_price']==fill,'Inconsistent fill')
                fee=D(cny(trade['notional']*rate))
                ledger.cash-=fee
                orders.append(dict(day=str(d),shares=qty,fill=cny(fill),commission=cny(trade['commission']),transfer=cny(fee)))
        ledger.close_session()
        rows.append(dict(date=d,equity=ledger.equity({code:bars[d]['close']})))
    received=sum(r['amount'] for r in ledger.journal if r['kind']=='dividend_paid')
    units=ledger.holdings[code]
    cash=CAPITAL-sum(o['shares']*D(o['fill'])+D(o['commission'])+D(o['transfer']) for o in orders if o['shares'])+received
    need(not ledger.receivables and cash==ledger.cash and rows[-1]['equity']==cash+units*bars[days[-1]]['close'],'Ending account does not reconcile')
    m=metrics(rows)
    return dict(orders=orders,shares=units,dividends=cny(received),ending=cny(rows[-1]['equity']),
                annualPct=pct(m['annualized_return']),maxDrawdownPct=pct(m['max_drawdown']))


def run():
    days=tuple(sessions_between(calendar_at(ROOT,datetime(2026,12,12,tzinfo=timezone.utc),pinned=BASE_SHA).ranges,START,END))
    result={}
    for code in CODES:
        verified(PRIMARY,code)
        verified(EXTRA,code)
        events=corporate_actions(code)
        row=dict(dividendNotices=len(events),grossPerShare=str(sum(e.per_share for e in events)))
        try:
            bars=market(code,days)
            row['accounts']={mode:account(code,days,bars,events,mode) for mode in ('single','monthly')}
        except ValueError as exc:
            row['blocked']=str(exc)
        result[code]=row
    return dict(start=str(START),through=str(END),sessions=len(days),results=result)


if __name__=='__main__':
    print(json.dumps(run(),indent=2,ensure_ascii=False))
