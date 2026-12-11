import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {join} from 'node:path';

const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_PACKAGE??'playwright');
const [mode,base,archive]=process.argv.slice(2);
if(!['fixture','live'].includes(mode)||!base){
  throw Error('Usage: node tests/etf_expansion_nasdaq_scope_checks.mjs <fixture|live> <workbench-base> [release-directory]');
}
if(mode==='fixture'&&!['127.0.0.1','localhost','[::1]'].includes(new URL(base).hostname)){
  throw Error('Fixtures require an isolated workbench.');
}

const api='/api/v1/research/etf-expansion/';
const endpoint=new URL(api+'nasdaq-scope',base).href;
const worstEndpoint=new URL(api+'nasdaq-scope-worst',base).href;
const preEndpoint=new URL(api+'nasdaq-pre-gap',base).href;
const preWorst=years=>new URL(api+'nasdaq-pre-gap-worst?years='+years,base).href;
const summaryPath='reports/2026-12-11-expansion-prices/README.md';
const github='https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/';
const start='2025-04-09';
const end='2026-04-09';
const empty={count:0};
const period={count:167,profitable:150,reached:130,worstPnl:'-250.12',maximumDrawdown:'-0.12',
  worstStart:start,worstEnd:end,drawdownWindow:{recovery:null}};
const fixture={
  admission:'qualified_scope',globalHistory:'blocked',firstSession:'2025-04-08',lastSession:'2026-12-10',
  sessionCount:409,opening:{blockedOrders:230,windows:150,distinctSessions:35},
  comparison:{name:'nasdaq_100',periods:{candidate:{'1':period,'2':empty},reference:{'1':{...period,profitable:148,reached:127},'2':empty}}},
  sources:[{label:'原价与停牌',path:summaryPath}],
};
const fakeLine=(pnl,drawdown)=>[{date:start,equity:'100000',drawdown:'0'},
  {date:end,equity:String(100000+pnl),drawdown}];
const detailFixture={
  comparison:'nasdaq_100',duration:1,start,end,
  lines:{candidate:fakeLine(-250.12,'-0.0025012'),reference:fakeLine(102.34,'0')},
  orders:{candidate:[{day:end,symbol:'513100',requested:500,filled:0,reason:'opening_halt'}],reference:[]},
};
const preFirst='2023-01-03';
const preLast='2025-04-03';
const preWaiting={
  admission:'waiting_evidence',globalHistory:'blocked',firstSession:preFirst,lastSession:preLast,
  sessionCount:544,comparison:null,reason:'样本期的分红、折算和停牌公告仍待核验。',sources:fixture.sources,
};
const prePeriods={
  '1':{...period,count:303,profitable:280,reached:260,worstPnl:'-1010.15',worstStart:preFirst,worstEnd:'2024-01-03'},
  '2':{...period,count:60,profitable:55,reached:50,worstPnl:'2120.32',worstStart:preFirst,worstEnd:'2025-01-03'},
};
const preQualified={
  ...preWaiting,admission:'qualified_scope',comparison:{name:'nasdaq_100',
    periods:{candidate:prePeriods,reference:{'1':{...prePeriods['1'],profitable:250},'2':{...prePeriods['2'],profitable:56}}}},
  openingByYears:{'1':{blockedOrders:0,windows:0,distinctSessions:0},'2':{blockedOrders:0,windows:0,distinctSessions:0}},
};
function preReplay(years){
  const row=prePeriods[years];
  const first={date:row.worstStart,equity:'100000',drawdown:'0'};
  const last={date:row.worstEnd,equity:String(100000+Number(row.worstPnl)),drawdown:years===1?'-0.0101015':'0'};
  return {...detailFixture,start:row.worstStart,end:row.worstEnd,duration:years,
    lines:{candidate:[first,last],reference:[first,{...last,equity:'102000',drawdown:'0'}]},
    orders:{candidate:[],reference:[]}};
}
const money=(value)=>Number(value).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const [archivedSummary,archivedDetail]=archive
  ? await Promise.all(['comparison.json','worst.json'].map(async name=>JSON.parse(await readFile(join(archive,name),'utf8'))))
  : [fixture,detailFixture];

const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    let preEvidenceReady=false;
    if(mode==='fixture'){
      await page.route(endpoint,route=>route.fulfill({json:archivedSummary}));
      await page.route(worstEndpoint,route=>route.fulfill({json:archivedDetail}));
      await page.route(preEndpoint,route=>route.fulfill({json:preEvidenceReady?preQualified:preWaiting}));
      for(const years of [1,2]) await page.route(preWorst(years),route=>route.fulfill({json:preReplay(years)}));
    }
    const ready=page.waitForResponse(endpoint);
    await page.goto(new URL('#/etf-expansion',base).href);
    const response=await ready;
    assert.ok(response.ok());
    const report=await response.json();
    assert.equal(report.admission,'qualified_scope');
    assert.equal(report.globalHistory,'blocked');
    assert.deepEqual([report.firstSession,report.lastSession,report.sessionCount],['2025-04-08','2026-12-10',409]);
    const candidate=report.comparison.periods.candidate;
    const reference=report.comparison.periods.reference;
    assert.deepEqual([candidate['1'].count,candidate['2'].count,reference['1'].count,reference['2'].count],[167,0,167,0]);
    const panel=page.getByRole('region',{name:'纳指 ETF 限定区间回测',exact:true});
    await panel.getByText('全历史仍受阻',{exact:true}).waitFor();
    await panel.getByText('两年样本不足',{exact:true}).waitFor();
    await panel.getByText(/2025-04-07 成交额存在 0\.40 元差异/).waitFor();
    await panel.getByText(/2025-04-08 至 2026-12-10，共 409 个交易日/).waitFor();
    const mainLink=panel.getByRole('link',{name:/Agent 限定区间 JSON/});
    assert.equal(new URL(await mainLink.getAttribute('href'),base).href,endpoint);
    const table=panel.getByRole('table',{name:'纳指与标普一年同起点对照'});
    for(const [title,key] of [['到期窗口','count'],['赚钱次数','profitable'],['年化达 4% 次数','reached']]){
      const row=table.getByRole('rowheader',{name:title,exact:true}).locator('..');
      assert.deepEqual(await row.getByRole('cell').allTextContents(),[candidate['1'][key],reference['1'][key]].map(String));
    }
    const worstRow=table.getByRole('rowheader',{name:'最差净盈亏',exact:true}).locator('..');
    assert.deepEqual(await worstRow.getByRole('cell').allTextContents(),[candidate['1'].worstPnl,reference['1'].worstPnl].map(v=>money(v)+' 元'));
    await panel.getByText(new RegExp('在 '+report.opening.windows+' 个满期窗口模拟拦单 '+report.opening.blockedOrders+' 笔')).waitFor();

    const request=page.waitForResponse(worstEndpoint);
    await panel.getByRole('button',{name:'回放纳指净盈亏最差一期',exact:true}).click();
    const replayResponse=await request;
    assert.ok(replayResponse.ok());
    const replay=await replayResponse.json();
    assert.equal(replay.start,candidate['1'].worstStart);
    assert.equal(replay.end,candidate['1'].worstEnd);
    assert.deepEqual(replay.lines.candidate.map(row=>row.date),replay.lines.reference.map(row=>row.date));
    assert.equal(money(Number(replay.lines.candidate.at(-1).equity)-100000),money(candidate['1'].worstPnl));
    await panel.getByRole('heading',{name:'纳指净盈亏最差一期的同窗回放',exact:true}).waitFor();
    await panel.getByRole('img',{name:'纳指与标普股债同窗权益和回撤'}).locator('canvas').first().waitFor();
    const link=panel.getByRole('link',{name:/Agent 最差一期 JSON/});
    assert.equal(new URL(await link.getAttribute('href'),base).href,worstEndpoint);
    const blocked=[...replay.orders.candidate,...replay.orders.reference].filter(row=>row.reason==='opening_halt');
    if(blocked.length){
      const orders=panel.getByRole('region',{name:'该期停牌拦单明细'});
      assert.equal(await orders.locator('tbody tr').count(),blocked.length);
      const sample=blocked[0];
      await orders.getByRole('rowheader',{name:sample.day,exact:true}).first().waitFor();
      assert.ok((await orders.getByRole('cell',{name:sample.requested+' / '+sample.filled,exact:true}).count())>0);
    }else await panel.getByText('该期两组均无开盘停牌拦单。',{exact:true}).waitFor();
    const rootSource=report.sources[0];
    assert.equal(await panel.getByRole('link',{name:rootSource.label+' ↗',exact:true}).getAttribute('href'),github+rootSource.path);
    if(width===390&&process.env.ETF_NASDAQ_SCOPE_SCREENSHOT){
      await panel.screenshot({path:process.env.ETF_NASDAQ_SCOPE_SCREENSHOT,style:'.skip:not(:focus){visibility:hidden}'});
    }

    const scope=panel.getByRole('combobox',{name:'研究区间',exact:true});
    const term=panel.getByRole('combobox',{name:'持有期限',exact:true});
    assert.equal(await scope.inputValue(),'post');
    assert.equal(await term.inputValue(),'1');
    await term.selectOption('2');
    await panel.getByText('当前持有期限暂无到期窗口。',{exact:true}).waitFor();
    assert.equal(await panel.getByRole('button',{name:'回放纳指净盈亏最差一期',exact:true}).count(),0);
    assert.equal(await panel.getByRole('img',{name:'纳指与标普股债同窗权益和回撤'}).count(),0);
    const olderReceipt=page.waitForResponse(preEndpoint);
    await scope.selectOption('pre');
    const olderResponse=await olderReceipt;
    assert.ok(olderResponse.ok());
    let preReport=await olderResponse.json();
    assert.deepEqual([preReport.firstSession,preReport.lastSession,preReport.sessionCount],[preFirst,preLast,544]);
    await panel.getByText(/2023-01-03 至 2025-04-03，共 544 个交易日/).waitFor();
    assert.equal(new URL(await mainLink.getAttribute('href'),base).href,preEndpoint);
    if(preReport.admission==='waiting_evidence'){
      assert.equal(preReport.comparison,null);
      await panel.getByText('缺口前待核验',{exact:true}).waitFor();
      assert.ok((await panel.getByRole('status').innerText()).includes(preReport.reason));
      assert.equal(await panel.getByRole('table').count(),0);
      assert.equal(await term.count(),0);
      if(mode==='fixture'){
        preEvidenceReady=true;
        const refreshed=page.waitForResponse(preEndpoint);
        await panel.getByRole('button',{name:'刷新缺口前证据',exact:true}).click();
        preReport=await (await refreshed).json();
      }
    }
    if(preReport.admission==='qualified_scope'){
      await term.waitFor();
      assert.equal(await term.inputValue(),'1');
      for(const [years,label,count] of [[1,'一年',303],[2,'两年',60]]){
        await term.selectOption(String(years));
        const comparison=panel.getByRole('table',{name:'纳指与标普'+label+'同起点对照',exact:true});
        const row=comparison.getByRole('rowheader',{name:'到期窗口',exact:true}).locator('..');
        assert.deepEqual(await row.getByRole('cell').allTextContents(),[String(count),String(count)]);
        const halt=preReport.openingByYears[years];
        await panel.getByText(new RegExp('在 '+halt.windows+' 个满期窗口模拟拦单 '+halt.blockedOrders+' 笔')).waitFor();
        assert.equal(new URL(await link.getAttribute('href'),base).href,preWorst(years));
        const incoming=page.waitForResponse(preWorst(years));
        await panel.getByRole('button',{name:'回放纳指净盈亏最差一期',exact:true}).click();
        const replayResponse=await incoming;
        assert.ok(replayResponse.ok());
        const replay=await replayResponse.json();
        const candidate=preReport.comparison.periods.candidate[years];
        assert.equal(Number(replay.duration),years);
        assert.deepEqual([replay.start,replay.end],[candidate.worstStart,candidate.worstEnd]);
        assert.equal(money(Number(replay.lines.candidate.at(-1).equity)-100000),money(candidate.worstPnl));
        await panel.getByRole('img',{name:'纳指与标普股债同窗权益和回撤'}).locator('canvas').first().waitFor();
      }
    }
    const returned=page.waitForResponse(endpoint);
    await scope.selectOption('post');
    assert.ok((await returned).ok());
    await panel.getByRole('table',{name:'纳指与标普一年同起点对照',exact:true}).waitFor();
    assert.equal(await term.inputValue(),'1');
    assert.equal(await panel.getByRole('img',{name:'纳指与标普股债同窗权益和回撤'}).count(),0);

    const previous=await page.request.get(new URL(api+'comparisons',base).href);
    assert.ok(previous.ok());
    const prior=await previous.json();
    assert.equal(prior.comparisons.length,7);
    assert.ok(prior.waiting.includes('nasdaq_100'));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({mode:archive?'archive':mode,width,scopedSessions:409,oneYearWindows:167,twoYearWindows:0,
      priorComparisons:7,globalBlocked:true,worstOrders:blocked.length,chart:true,agent:true,noOverflow:true,
      preGap:preReport.admission,preGapYears:preReport.comparison?[303,60]:null}));
    await page.close();
  }
}finally{
  await browser.close();
}
