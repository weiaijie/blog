import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {mkdir} from 'node:fs/promises';
import {join} from 'node:path';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [base,screenshots] = process.argv.slice(2);
if (!base) throw Error('Usage: node tests/etf_expansion_weekly_checks.mjs <workbench-base> [screenshots]');
if (screenshots) await mkdir(screenshots,{recursive:true});

const prefix = '/api/v1/research/etf-expansion/';
const observedAt = '2026-12-18T12:00:00+08:00';
const sessions = ['2026-12-11','2026-12-14','2026-12-15','2026-12-16','2026-12-17'];
const captured = {
  state:'captured',coverage:'complete',dueAt:'2026-12-18T08:20:00+08:00',
  readyAt:'2026-12-18T08:20:12+08:00',receipt:'test-fixture',
};
const ledger = sessions.map((day,i)=>({
  day, phases:{close:{...captured, coverage:i===0?'partial':'complete'},register:captured},
}));
const closeAttempt = {
  id:'fixture-close',phase:'close',scheduled:true,state:'evidence_collected',
  startedAt:'2026-12-11T16:40:00+08:00',finishedAt:'2026-12-11T16:41:00+08:00',
  requestCount:25,retryCount:1,failedAttempts:['sohu_510300'],
};
const maturity = {
  state:'sealed',dueAt:captured.dueAt,sealedAt:'2026-12-18T10:00:00+08:00',
  reportSha256:'a'.repeat(64),manifestSha256:'b'.repeat(64),
};
const report = {
  ...maturity,period:1,sessions,
  report:{
    period:1,sessions,asOf:'2026-12-18T09:00:00+08:00',
    counts:{expectedSessions:5,scheduledPairs:5,closeCaptured:5,registerCaptured:5,completeMarketSessions:4,
      requestCount:125,failedRequests:1,retryRequests:1,manualAttempts:0,admittedSessions:null},
    funds:[{code:'510300',name:'沪深300',threeSourceDays:4,catalogDays:5,
      missingQuoteDays:[sessions[0]],missingCatalogDays:[]}],
    days:ledger.map((row,i)=>({...row,attempts:i===0?[closeAttempt]:[],admission:'unreviewed'})),
    research:{comparisonSha256:null,pairedCases:4,holdingsSha256:null,holdingsFunds:12,indexSha256:null,indexesVerified:1},
  },
};

const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:900}});
    const problems = [];
    page.on('pageerror', error=>problems.push(error.message));
    let mode = 'preview';
    let queries = 0;
    let suppliedQuery;
    await page.route('**/api/**',route=>{
      const url = new URL(route.request().url());
      if (url.pathname===prefix+'status') {
        const shown = mode==='collecting' ? sessions.slice(0,2) : (mode==='preview' ? [] : sessions);
        const sealed = mode==='sealed';
        return route.fulfill({json:{
          observedAt,firstScheduledDay:shown[0] ?? null,
          targetTradingDays:30,calendarVerifiedThrough:'2026-12-31',tradingDaysInWindow:shown.length,
          scheduledPairs:shown.length, attemptsByDay:{}, sessionLedger:ledger.slice(0,shown.length),
          weeklyPeriods:shown.length ? [{review:1,sessions:shown,schedulePairs:shown.length,reviewStatus:sealed?maturity:{
            state:mode,dueAt:captured.dueAt,sealedAt:null,reportSha256:null,manifestSha256:null,
          }}] : [],
        }});
      }
      if (url.pathname===prefix+'review') {
        queries++;
        suppliedQuery = Object.fromEntries(url.searchParams);
        return route.fulfill({json:report});
      }
      if (url.pathname===prefix+'holdings') return route.fulfill({json:{as_of:'2026-12-18',funds:{},portfolios:{}}});
      if (url.pathname===prefix+'index') return route.fulfill({json:{verifiedIndexes:0,requestedIndexes:8,indexes:{}}});
      if (url.pathname===prefix+'comparisons') return route.fulfill({json:{comparisons:[],waiting:[]}});
      return route.fulfill({json:{}});
    });
    const visit = ()=>page.goto(new URL('/workbench/?fixture='+mode+'#/etf-expansion',base).href);
    await visit();
    await page.getByText('预告 · 首个验收交易日确认后开始第 1 期。',{exact:true}).waitFor();
    for (const [state,label] of [['collecting','采集中'],['awaiting_register','等待跨日登记'],['awaiting_seal','待复盘']]) {
      mode=state;
      await visit();
      const summary = page.locator('summary').filter({hasText:`第 1 期 · ${label}`});
      await summary.waitFor();
      await summary.focus();
      await summary.press('Enter');
      await page.getByRole('table',{name:'当期逐日取证'}).waitFor();
      assert.equal(queries,0);
    }
    mode='sealed';
    await visit();
    const summary = page.locator('summary').filter({hasText:'第 1 期 · 已封存'});
    await summary.waitFor();
    assert.equal(queries,0);
    await summary.focus();
    await summary.press('Enter');
    await page.getByText('尚无结论',{exact:true}).waitFor();
    assert.equal(queries,1);
    assert.deepEqual(suppliedQuery,{period:'1',asOf:observedAt});
    const link = await page.getByRole('link',{name:/Agent 第 1 期 JSON/}).getAttribute('href');
    assert.deepEqual(Object.fromEntries(new URL(link,base).searchParams),suppliedQuery);
    await page.getByText('逐日请求、重试与失败明细',{exact:true}).click();
    await page.getByText('失败来源 sohu_510300',{exact:true}).waitFor();
    await page.getByText('逐基金概况（1 只）',{exact:true}).click();
    await page.getByText('缺行情 2026-12-11',{exact:true}).waitFor();
    await page.getByText('封存校验和研究范围',{exact:true}).click();
    await page.getByText(maturity.reportSha256,{exact:true}).waitFor();
    assert.equal(await page.getByRole('table',{name:'当期逐日取证'}).getByRole('row').count(),6);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.deepEqual(problems,[]);
    if (screenshots) {
      await page.getByRole('region',{name:'每 5 个交易日复盘'}).screenshot({path:join(screenshots,`mock-weekly-${width}.png`)});
    }
    await page.close();
    console.log(`${width}px · 预告、采集中、等登记、待复盘、封存展开与同一 Agent 参数通过（状态模拟）`);
  }
} finally {
  await browser.close();
}
