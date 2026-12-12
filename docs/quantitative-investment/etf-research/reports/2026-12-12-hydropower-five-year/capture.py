import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

CODES = ('600900','600025','600886','600674','600236')
NOW = lambda: datetime.now(timezone.utc).isoformat()


def collect(folder, code, supplement):
    calls = []
    def fetch(name, url, form=None):
        start = NOW()
        data = urlencode(form).encode() if form else None
        headers = {'User-Agent':'Mozilla/5.0','Referer':'https://www.cninfo.com.cn/' if form else 'https://www.sse.com.cn/'}
        try:
            with urlopen(Request(url, data=data, headers=headers), timeout=18) as response:
                body, status = response.read(), response.status
        except HTTPError as error:
            body, status = error.read(), error.code
        except OSError as error:
            calls.append(dict(name=name,url=url,form=form,started=start,finished=NOW(),error=str(error)))
            return None
        with (folder/(code+'-'+name.lower())).open('xb') as out:
            out.write(body)
        calls.append(dict(name=name,url=url,form=form,started=start,finished=NOW(),status=status,sha256=sha256(body).hexdigest()))
        return body if status==200 else None
    if supplement:
        for year in range(2021,2027):
            fetch(f'tencent-{year}.json', f'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh{code},day,{year}-01-01,{year}-12-11,300,' if year==2026 else f'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh{code},day,{year}-01-01,{year}-12-31,300,')
        fetch('bonus.html', f'https://vip.stock.finance.sina.com.cn/corp/go.php/vISSUE_ShareBonus/stockid/{code}.phtml')
        if code != '600025':
            return code,calls
        issuer='9900030360'
    else:
        issuer='gssh0'+code
        fetch('sse.json',f'https://yunhq.sse.com.cn:32042/v1/sh1/dayk/{code}?begin=0&end=-1&period=day')
        fetch('sina.json','https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?'+urlencode(dict(symbol='sh'+code,scale=240,ma='no',datalen=1800)))
    query='https://www.cninfo.com.cn/new/hisAnnouncement/query'
    form=dict(stock=code+','+issuer,tabName='fulltext',pageSize='30',column='sse',plate='sh',category='',seDate='2021-12-01~2026-12-11',isHLtitle='false',sortName='announcementTime',sortType='asc',pageNum='1',searchkey='权益分派实施公告')
    raw=fetch('announcements.json',query,form)
    if raw:
        try:
            items=json.loads(raw).get('announcements') or []
            for row in items:
                path=row['adjunctUrl']
                if row['secCode']==code and path.startswith('finalpage/') and path.lower().endswith('.pdf'):
                    fetch(path.split('/')[-1],'https://static.cninfo.com.cn/'+path)
        except (ValueError,KeyError):
            pass
    return code,calls


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('destination',type=Path)
    parser.add_argument('--supplement',action='store_true')
    opts=parser.parse_args()
    opts.destination.mkdir(parents=True,exist_ok=False)
    with ThreadPoolExecutor(max_workers=5) as pool:
        records=dict(pool.map(lambda c:collect(opts.destination,c,opts.supplement),CODES))
    (opts.destination/'requests.json').write_text(json.dumps(records,indent=2,ensure_ascii=False),encoding='utf8')
    print({c:[x.get('status',x.get('error')) for x in rec] for c,rec in records.items()})
