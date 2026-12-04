from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import json, shutil, sys, time

from etf_research.admission import completed_date, parse_prices
from etf_research.http_capture import fetch, load_policy, save_transport
from etf_research.official_history import parse_dayk
from etf_research.publication import create, seal, sha, verify_bundle

day=date(2026,12,4)
zone=ZoneInfo('Asia/Shanghai')
target=datetime(2026,12,4,17,0,tzinfo=zone)
print(f"waiting_until {target.isoformat()}",flush=True)
while (remaining:=(target-datetime.now(zone)).total_seconds())>0:
    time.sleep(min(15,remaining))
now=datetime.now(zone)
assert completed_date(now)>=day
out=Path(sys.argv[1])/now.strftime('2026-12-04-sohu-before-last-timer-%H%M%S')
out.mkdir()
official=Path.cwd()/'data/snapshots/20261204T161001-7384321a-official'
verify_bundle(official)
policy=load_policy()
save_transport(out,policy)
symbols=('510300','511010')
def collect(symbol):
    name=f'sohu_{symbol}'
    url=f'https://q.stock.sohu.com/hisHq?code=cn_{symbol}&start=20260101&end=20261204&stat=1&order=D&period=d&rt=json'
    return fetch(out,name,url,policy)
with ThreadPoolExecutor(max_workers=2) as pool:
    requests=list(pool.map(collect,symbols))
create(out/'requests.json',requests)
summary=[]
for symbol,row in zip(symbols,requests,strict=True):
    body=out/(row['name']+'.body')
    assert sha(body)==row['sha256']
    status=row['status']
    bars={}
    error=None
    if status==200 and row['curl_exit']==0:
        try: bars=parse_prices(body.read_bytes(),'sohu',day)
        except (ValueError,KeyError,TypeError,ArithmeticError) as exc: error=str(exc)
    comparison=parse_dayk((official/f'sse_dayk_{symbol}.body').read_text(),symbol)[day]
    last=bars.get(day)
    fields=('open','high','low','close')
    summary.append(dict(symbol=symbol,httpStatus=status,lastDate=str(max(bars)) if bars else None,
        targetPresent=last is not None,requestedAt=row['requested_at_utc'],responseSha256=row['sha256'],
        error=error,targetOhlc={k:str(getattr(last,k)) for k in fields} if last is not None else None,
        officialMatch=all(getattr(last,k)==comparison[k] for k in fields) if last is not None else None))
result=dict(schemaVersion=1,type='diagnostic_only',observedAt=now.isoformat(),day=str(day),
        officialManifest=(official/'manifest.json').relative_to(Path.cwd()).as_posix(),
        officialManifestSha256=sha(official/'manifest.json'),sources=summary)
create(out/'comparison.json',result)
shutil.copyfile(__file__,out/'probe.py')
seal(out)
verify_bundle(out)
print(json.dumps(dict(snapshot=str(out),**result),ensure_ascii=False),flush=True)
