import json, sys
from hashlib import sha256
from pathlib import Path
from datetime import date

from etf_research.admission import parse_prices
from etf_research.official_history import parse_dayk
from etf_research.policy_events import instant
from etf_research.publication import verify_bundle

root=Path.cwd()
fields=('open','high','low','close')
summaries=[]
for folder in sorted(Path(sys.argv[1]).glob('2026-12-04-sohu-query-window-*')):
    verify_bundle(folder)
    comparison=json.loads((folder/'query-comparison.json').read_bytes())
    day=date.fromisoformat(comparison['target'])
    official_manifest=root/comparison['officialComparisonManifest']
    verify_bundle(official_manifest.parent)
    assert sha256(official_manifest.read_bytes()).hexdigest()==comparison['officialComparisonManifestSha256']
    baseline=json.loads((root/'data/snapshots/20261204T161001-7384321a-prices/requests.json').read_bytes())
    initial_folder=root/'data/snapshots/20261204T161001-7384321a-prices'
    verify_bundle(initial_folder)
    first={row['name']:row for row in baseline}
    requests={row['name']:row for row in json.loads((folder/'requests.json').read_bytes())}
    sources={}
    for item in comparison['rows']:
        key=f"sohu_{item['symbol']}_{item['start']}"
        claim=requests[key]
        body=(folder/(key+'.body')).read_bytes()
        assert sha256(body).hexdigest()==claim['sha256']==item['rawSha256']
        assert claim['requested_at_utc']==item['requestedAt'] and instant(item['requestedAt'])>=instant(comparison['observedAt'])
        assert claim['status']==item['httpStatus'] and claim['curl_exit']==item['curlExit']
        bars={}
        error=None
        if claim['status']==200 and claim['curl_exit']==0:
            try: bars=parse_prices(body,'sohu',day)
            except (ValueError,KeyError,TypeError,ArithmeticError) as exc: error=str(exc)
        assert item['parseError']==error and item['lastDate']==(str(max(bars)) if bars else None)
        assert len(bars)==item['rows'] and item['targetPresent']==(day in bars)
        market=parse_dayk((official_manifest.parent/f"sse_dayk_{item['symbol']}.body").read_text(),item['symbol'])[day]
        assert item['matchesOfficialTargetOhlc']==(all(getattr(bars[day],k)==market[k] for k in fields) if day in bars else None)
        assert item['targetOhlc']==({k:str(getattr(bars[day],k)) for k in fields} if day in bars else None)
        sources[item['symbol'],item['start']]=bars
    overlaps=[]
    for item in comparison['rows']:
        bars=sources[item['symbol'],item['start']]
        standard=sources[item['symbol'],'20260101']
        overlap=bars.keys() & standard.keys()
        diff=sorted(str(d) for d in overlap if any(getattr(bars[d],k)!=getattr(standard[d],k) for k in fields))
        assert item['commonDates']==len(overlap) and item['differingOhlcDates']==diff
        if item['start']=='20240101':
            filename='sohu_'+item['symbol']
            initial=(initial_folder/(filename+'.body')).read_bytes()
            assert sha256(initial).hexdigest()==first[filename]['sha256']
            first_bars=parse_prices(initial,'sohu',day)
            common=bars.keys() & first_bars.keys()
            overlaps.append(dict(symbol=item['symbol'],commonRows=len(common),
                differentRows=sum(any(getattr(bars[d],k)!=getattr(first_bars[d],k) for k in fields) for d in common)))
    summaries.append(dict(snapshot=folder.name,verifiedResponses=len(requests),
        manifestSha256=sha256((folder/'manifest.json').read_bytes()).hexdigest(),
        standardFirstAttemptComparison=overlaps,hasTarget=sum(row['targetPresent'] for row in comparison['rows'])))
print(json.dumps(dict(schemaVersion=1,status='verified',sessions=summaries),ensure_ascii=False))
