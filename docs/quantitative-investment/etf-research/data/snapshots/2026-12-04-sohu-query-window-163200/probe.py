import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
import shutil
import sys
from zoneinfo import ZoneInfo

from etf_research.admission import completed_date, parse_prices
from etf_research.http_capture import fetch, load_policy, save_transport
from etf_research.official_history import parse_dayk
from etf_research.publication import create, read, seal, sha, verify_bundle

root=Path(sys.argv[1])
base=Path(sys.argv[2])
day=date(2026,12,4)
now=datetime.now(ZoneInfo('Asia/Shanghai'))
assert completed_date(now)>=day
out=base/now.strftime('2026-12-04-sohu-query-window-%H%M%S')
out.mkdir()
policy=load_policy()
save_transport(out,policy)
symbols=('510300','511010')
starts=('20260101','20240101','20261204')
fields=('open','high','low','close')
jobs=[(f'sohu_{s}_{d}',f'https://q.stock.sohu.com/hisHq?code=cn_{s}&start={d}&end=20261204&stat=1&order=D&period=d&rt=json') for s in symbols for d in starts]
with ThreadPoolExecutor(max_workers=3) as pool:
    results=list(pool.map(lambda params: fetch(out,*params,policy),jobs))
create(out/'requests.json',results)
official=root/'data/snapshots/20261204T161001-7384321a-official'
verify_bundle(official)
raw={}
parsed={}
for row in results:
    _,symbol,start=row['name'].split('_')
    path=out/(row['name']+'.body')
    assert sha(path)==row['sha256']
    target_error=None
    values={}
    if row['status']==200 and row['curl_exit']==0:
        try: values=parse_prices(path.read_bytes(),'sohu',day)
        except (ValueError,KeyError,TypeError,ArithmeticError) as exc: target_error=str(exc)
    parsed[(symbol,start)]=values
    official_day=parse_dayk((official/f'sse_dayk_{symbol}.body').read_text(),symbol)[day]
    mark=values.get(day)
    raw[(symbol,start)]=dict(symbol=symbol,start=start,end=str(day),requestedAt=row['requested_at_utc'],
        httpStatus=row['status'],curlExit=row['curl_exit'],rawSha256=row['sha256'],targetPresent=mark is not None,
        lastDate=str(max(values)) if values else None,parseError=target_error,rows=len(values),
        targetOhlc={k:str(getattr(mark,k)) for k in fields} if mark else None,
        matchesOfficialTargetOhlc=all(getattr(mark,k)==official_day[k] for k in fields) if mark else None)
for (s,t), values in parsed.items():
    standard=parsed[(s,starts[0])]
    overlap=values.keys() & standard.keys()
    differing=[d for d in overlap if any(getattr(values[d],k)!=getattr(standard[d],k) for k in fields)]
    raw[(s,t)].update(commonDates=len(overlap),differingOhlcDates=sorted(map(str,differing)))
summary=dict(schemaVersion=1,kind='diagnostic_only',observedAt=now.isoformat(),target=str(day),
    officialComparisonManifest=str((official/'manifest.json').relative_to(root)),
    officialComparisonManifestSha256=sha(official/'manifest.json'), rows=list(raw.values()))
create(out/'query-comparison.json',summary)
shutil.copyfile(__file__,out/'probe.py')
seal(out)
verify_bundle(out)
print(out)
print(json.dumps(summary,ensure_ascii=False))
