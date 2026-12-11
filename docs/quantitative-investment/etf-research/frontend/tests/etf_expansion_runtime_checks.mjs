import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';

const [base,mode]=process.argv.slice(2);
if (!base || (mode && mode!=='--fixture')) {
  throw Error('Usage: node frontend/tests/etf_expansion_runtime_checks.mjs <workbench-base> [--fixture]');
}
const fixture=mode==='--fixture';
if (fixture && !['127.0.0.1','localhost','[::1]'].includes(new URL(base).hostname)) {
  throw Error('Runtime fixtures require an isolated workbench.');
}
const root='/api/v1/research/etf-expansion';
const endpoint=root+'/runtime';
const day='2026-12-11';
const triggerAt='2026-12-12T00:15:00+00:00';
const startedAt='2026-12-12T00:15:01+00:00';
const exitedAt='2026-12-12T00:15:06+00:00';
const nextAt='2026-12-14T09:30:00+00:00';
const observedAt='2026-12-12T00:15:08+00:00';
const snapshot={state:'observed',observedAt,
  timer:{activeState:'active',enabled:true,lastTriggerAt:triggerAt,nextTriggerAt:nextAt},
  service:{activeState:'inactive',subState:'dead',invocationId:'a'.repeat(32),startedAt,exitedAt,result:'success'},
  latestTrigger:{day,phase:'register',triggeredAt:triggerAt,state:'captured',attempt:'test-only-sealed-attempt'}};
const archivedStatus={observedAt,firstScheduledDay:null,targetTradingDays:30,calendarVerifiedThrough:'2026-12-31',
  tradingDaysInWindow:0,scheduledPairs:0,weeklyPeriods:[],attemptsByDay:{[day]:[
    {id:'test-only-started-record',phase:'register',startedAt,scheduled:true,state:'unsealed'},
  ]}};
const cases=[
  ['running','已关联触发，服务运行中'],
  ['awaiting_started_record','已见触发，等待启动记录'],
  ['exited_failed','服务失败退出'],
  ['exited_unsealed','服务已退出，回执待封存'],
  ['uncorrelated','暂未关联到同一次服务'],
  ['outside_slot','实际触发偏离计划时点'],
  ['exchange_closed','目标日期休市'],
];
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_PACKAGE??'playwright');
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});

try {
  for (const width of [1440,390,320]) {
    const page=await browser.newPage({viewport:{width,height:900},hasTouch:width<600,isMobile:width<600});
    const errors=[],requested=[];
    page.on('pageerror',error=>errors.push(error.message));
    page.on('request',request=>{if (new URL(request.url()).pathname===endpoint) requested.push(new URL(request.url()));});
    let current=snapshot;
    if (fixture) {
      const holdings=JSON.parse(await readFile(new URL('../../reports/2026-12-11-etf-holdings-pilot/holdings.json',import.meta.url),'utf8'));
      await page.route(url=>url.pathname===root+'/holdings',request=>{
        const asOf=new URL(request.request().url()).searchParams.get('asOf')??'2026-12-12';
        return request.fulfill({json:{...holdings,as_of:asOf}});
      });
      await page.route(url=>url.pathname===root+'/status',request=>request.fulfill({json:archivedStatus}));
      await page.route(url=>url.pathname===endpoint,request=>request.fulfill({json:current}));
    }
    try {
      await page.goto(new URL('/workbench/#/etf-expansion',base).href);
      const progress=page.getByRole('region',{name:'交易日运行验收',exact:true});
      const runtime=progress.locator('.expansion-runtime');
      await runtime.locator('summary').waitFor();
      assert.equal(requested.length,0,'Runtime must not be fetched for a closed section.');

      async function readOn(action) {
        const pending=page.waitForResponse(res=>new URL(res.url()).pathname===endpoint);
        await action();
        const response=await pending;
        assert.equal(response.status(),200);
        return response.json();
      }
      const first=await readOn(()=>runtime.locator('summary').click());
      await runtime.locator('time').first().waitFor();
      assert.equal(await runtime.locator('time').first().getAttribute('datetime'),first.observedAt);
      assert.equal(await runtime.getByRole('link',{name:'Agent 实时运行 JSON ↗',exact:true}).getAttribute('href'),endpoint);
      if (first.state==='observed' && first.timer?.nextTriggerAt) {
        assert.ok((await runtime.locator('time').evaluateAll(items=>items.map(item=>item.getAttribute('datetime')))).includes(first.timer.nextTriggerAt));
      }
      if (fixture) {
        await runtime.getByText(/已关联并封存回执/).waitFor();
        const runtimeTimes=await runtime.locator('time').evaluateAll(items=>items.map(item=>item.getAttribute('datetime')));
        assert.deepEqual(runtimeTimes,[observedAt,nextAt,triggerAt,startedAt,exitedAt]);
        await runtime.getByText('test-only-sealed-attempt',{exact:true}).waitFor();
        const reload=()=>readOn(()=>runtime.getByRole('button',{name:'刷新 Ubuntu 状态',exact:true}).click());
        for (const [state,label] of cases) {
          current={...snapshot,latestTrigger:{...snapshot.latestTrigger,state,
            ...(state==='outside_slot'?{day:null,phase:null,attempt:null}:{}),
            ...(state==='exited_unsealed'?{pendingTerminal:'failure'}:{}),
            ...(state==='exited_failed'?{attemptState:'invalid_receipt'}:{}),
          }};
          await reload();
          await runtime.getByText(new RegExp(label)).waitFor();
          if (state==='exited_unsealed') await runtime.getByText('原始失败记录已写入，尚未封存',{exact:true}).waitFor();
          if (state==='exited_failed') await runtime.getByText('回执完整性核对失败。',{exact:true}).waitFor();
          if (state==='outside_slot') assert.equal(await runtime.getByText(/目标日 2026/).count(),0);
          if (state!=='running') assert.equal(await runtime.getByText(/已关联触发，服务运行中/).count(),0);
        }
        current={state:'unavailable',observedAt,timer:null,service:null,latestTrigger:null};
        await reload();
        await runtime.getByText('Ubuntu 运行状态暂不可用。',{exact:true}).waitFor();
        assert.equal(await runtime.getByText(/服务运行中/).count(),0);
        await progress.getByText('最近三天的取证记录',{exact:true}).click();
        await progress.getByText(/跨日登记 · 已核定时 · 待封存/).waitFor();
        assert.equal(await runtime.getByText(/服务运行中/).count(),0);
      }

      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      const beforeHistory=requested.length;
      await page.getByLabel('历史查询日').fill(day);
      await page.getByRole('button',{name:'查询当天可见证据'}).click();
      await runtime.waitFor({state:'detached'});
      assert.equal(requested.length,beforeHistory);
      await page.getByRole('button',{name:'返回当前证据',exact:true}).click();
      await runtime.locator('summary').waitFor();
      assert.equal(requested.length,beforeHistory,'Returning to current evidence must leave the runtime section closed.');
      assert.ok(requested.every(url=>!url.search),'The current status endpoint does not take a historical cutoff.');
      assert.deepEqual(errors,[]);
      console.log(JSON.stringify({width,fixture,triggerStates:fixture?cases.length+1:1,
        lazyRead:true,historyHidden:true,agentEndpointMatches:true,noOverflow:true}));
    } finally { await page.close(); }
  }
} finally { await browser.close(); }
