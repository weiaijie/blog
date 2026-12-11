from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from threading import Barrier
from time import perf_counter, process_time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'scripts'),str(ROOT/'src')]
OBSERVED = datetime.fromisoformat('2026-12-11T18:40:00+00:00')
CASES = (None, {'159920':'.35','513180':'.1','511010':'.55'},
         {'513180':'1'}, {'510300':'.5','511010':'.5'})

def child(module_path):
    spec = importlib.util.spec_from_file_location('etf_expansion_holdings', module_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    from interactive_backtest import encode
    barrier = Barrier(len(CASES))

    def request(weights):
        barrier.wait()
        started = perf_counter()
        value = module.build(date(2026,12,12), weights, observed=OBSERVED)
        return {'sha256':sha256(encode(value)).hexdigest(), 'seconds':round(perf_counter()-started,4)}

    cpu = process_time()
    start = perf_counter()
    with ThreadPoolExecutor(max_workers=len(CASES)) as pool:
        outputs = list(pool.map(request,CASES))
    print(json.dumps({'moduleSha256':sha256(Path(module_path).read_bytes()).hexdigest(),
                      'wallSeconds':round(perf_counter()-start,4),
                      'cpuSeconds':round(process_time()-cpu,4),
                      'cache':module.verified_fund_data.cache_info()._asdict(),
                      'requests':outputs}))

def main():
    if len(sys.argv)==2:
        child(sys.argv[1])
        return
    old, new = sys.argv[1:3]
    versions = {}
    for label, module in [('before',old),('after',new)]:
        result = subprocess.check_output([sys.executable,'-B',__file__,module],timeout=240)
        versions[label] = json.loads(result)
    before, after = versions['before'], versions['after']
    assert before['cache']['misses'] == 4
    assert after['cache']['misses'] == 1 and after['cache']['hits'] == 3
    assert [r['sha256'] for r in before['requests']] == [r['sha256'] for r in after['requests']]
    print(json.dumps({'schemaVersion':1,'checkedAt':datetime.now(timezone.utc).isoformat(),
                      'observedAt':OBSERVED.isoformat(),'asOf':'2026-12-12','concurrentRequests':4,
                      'allResponsesByteIdentical':True,'cases':CASES,**versions},ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
