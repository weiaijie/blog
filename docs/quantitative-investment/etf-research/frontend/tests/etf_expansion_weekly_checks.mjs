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
const registerDays = ['2026-12-12','2026-12-15','2026-12-16','2026-12-17','2026-12-18'];
const captured = {
  state:'captured',coverage:'partial',dueAt:'2026-12-18T08:15:00+08:00',
  readyAt:'2026-12-18T08:15:12+08:00',receipt:'test-fixture',
};
const firstDayEvidence = {
  fundCount:2,scheduledPrices:1,reconciledPrices:2,benchmarkAdmission:'unreviewed',allAdmission:'blocked',
  funds:{
    '510300':{scheduledPrice:false,price:'supplemental',volume:'confirmed',catalog:'complete',noticeCount:0,
      registration:'query_empty',admission:'unreviewed',reasons:['release_pending']},
    '513500':{scheduledPrice:true,price:'scheduled',volume:'confirmed',catalog:'complete',noticeCount:1,
      registration:'conflict',admission:'blocked',reasons:['register_conflict']},
  },
};
const ledger = sessions.map((day,i)=>({
  day, phases:{
    close:{...captured,coverage:i===0?'partial':'complete',dueAt:day+'T17:30:00+08:00',readyAt:day+'T17:30:03+08:00'},
    register:{
      ...captured,dueAt:registerDays[i]+'T08:15:00+08:00',
      ...(i===2 ? {state:'failed',coverage:null,readyAt:null,receipt:null} :
        {readyAt:registerDays[i]+(i===1?'T08:26:12+08:00':'T08:15:12+08:00')}),
    },
  },
  ...(i===0?{evidence:firstDayEvidence}:{}),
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
    counts:{expectedSessions:5,scheduledPairs:4,closeCaptured:5,registerCaptured:4,completeMarketSessions:3,
      completePriceSessions:5,admittedBenchmarkSessions:0,unknownAdmissionSessions:4,blockedAdmissionSessions:1,
      requestCount:125,failedRequests:1,retryRequests:1,manualAttempts:0,missingPhases:1,latePhases:1,admittedSessions:null},
    funds:[{code:'510300',name:'沪深300',threeSourceDays:4,catalogDays:5,volumeDays:5,
      missingQuoteDays:[sessions[0]],missingCatalogDays:[]}],
    days:ledger.map((row,i)=>({...row,attempts:i===0?[closeAttempt]:[],admission:'unreviewed'})),
    research:{comparisonSha256:null,pairedCases:4,holdingsSha256:null,holdingsFunds:12,indexSha256:null,indexesVerified:1},
  },
};
const commonWindowEvidence={
  through:'2026-12-10',sha256:'c'.repeat(64),
  cohorts:{'1':{windowCount:226,comparisonCount:7},'2':{windowCount:171,comparisonCount:6}},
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
        const sealed = mode==='sealed'||mode==='legacy';
        const schedulePairs = shown.filter(day=>ledger.find(row=>row.day===day).phases.register.state==='captured').length;
        return route.fulfill({json:{
          observedAt,firstScheduledDay:shown[0] ?? null,
          targetTradingDays:30,calendarVerifiedThrough:'2026-12-31',tradingDaysInWindow:shown.length,
          scheduledPairs:schedulePairs, attemptsByDay:{}, sessionLedger:ledger.slice(0,shown.length),
          weeklyPeriods:shown.length ? [{review:1,sessions:shown,schedulePairs,reviewStatus:sealed?maturity:{
            state:mode,dueAt:captured.dueAt,sealedAt:null,reportSha256:null,manifestSha256:null,
          }}] : [],
        }});
      }
      if (url.pathname===prefix+'review') {
        queries++;
        suppliedQuery = Object.fromEntries(url.searchParams);
        return route.fulfill({json:mode==='legacy'?{
          ...report,report:{...report.report,counts:{...report.report.counts,missingPhases:undefined,latePhases:null}},
        }:{
          ...report,report:{...report.report,research:{...report.report.research,commonWindowEvidence}},
        }});
      }
      if (url.pathname===prefix+'holdings') return route.fulfill({json:{as_of:'2026-12-18',funds:{},portfolios:{}}});
      if (url.pathname===prefix+'index') return route.fulfill({json:{verifiedIndexes:0,requestedIndexes:8,indexes:{}}});
      if (url.pathname===prefix+'comparisons') return route.fulfill({json:{comparisons:[],waiting:[]}});
      return route.fulfill({json:{}});
    });
    const visit = ()=>page.goto(new URL('/workbench/?fixture='+mode+'#/etf-expansion',base).href);
    const checkDay = async expectedAsOf=>{
      const daily = page.getByText(sessions[0]+' 逐基金覆盖与准入',{exact:true});
      await daily.focus();
      await daily.press('Enter');
      const table = page.getByRole('region',{name:sessions[0]+' 逐基金证据与准入',exact:true});
      await table.waitFor();
      await table.getByText('补证核验一致',{exact:true}).waitFor();
      await table.getByText('当次查询为空',{exact:true}).waitFor();
      await table.getByText('待发布准入版本',{exact:true}).waitFor();
      assert.equal(await table.getByText('登记结果冲突',{exact:true}).count(),2);
      const dayLink = await page.getByRole('link',{name:/Agent 当日证据 JSON/}).getAttribute('href');
      assert.deepEqual(Object.fromEntries(new URL(dayLink,base).searchParams),{day:sessions[0],asOf:expectedAsOf});
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    };
    await visit();
    await page.getByText('预告 · 首个验收交易日确认后开始第 1 期。',{exact:true}).waitFor();
    await page.getByText(/定时双回执\s*0\s*日/).waitFor();
    assert.equal(await page.locator('dl[aria-label="复盘执行与来源覆盖"]').count(),0);
    for (const [state,label] of [['collecting','采集中'],['awaiting_register','等待跨日登记'],['awaiting_seal','待复盘']]) {
      mode=state;
      await visit();
      const summary = page.locator('summary').filter({hasText:`第 1 期 · ${label}`});
      await summary.waitFor();
      await summary.focus();
      await summary.press('Enter');
      await page.getByRole('table',{name:'当期逐日取证'}).waitFor();
      assert.equal(queries,0);
      if (state==='collecting') await checkDay(observedAt);
    }
    mode='sealed';
    await visit();
    const summary = page.locator('summary').filter({hasText:'第 1 期 · 已封存'});
    await summary.waitFor();
    await summary.getByText(/定时双回执 4 \/ 5 日/).waitFor();
    assert.equal(queries,0);
    await summary.focus();
    await summary.press('Enter');
    await page.getByText('尚无结论',{exact:true}).waitFor();
    const coverage = page.locator('dl[aria-label="复盘执行与来源覆盖"]');
    for (const [title,value] of [
      ['定时双回执','4 / 5 日'],
      ['定时收盘齐全且收到登记','3 / 5 日'],
      ['三源价格齐全日（含补证）','5 / 5 日'],
      ['缺失环节','1 / 10 个环节'],
      ['逾时环节','1 / 10 个环节'],
      ['传输失败请求','1 / 125 次'],
    ]) {
      const stat = coverage.getByText(title,{exact:true}).locator('..');
      assert.equal(await stat.locator('dd').innerText(),value);
    }
    const failedDay = page.getByRole('table',{name:'当期逐日取证'}).getByRole('row').filter({hasText:'2026-12-15'});
    await failedDay.getByText('失败',{exact:true}).waitFor();
    await checkDay(report.report.asOf);
    assert.equal(queries,1);
    assert.deepEqual(suppliedQuery,{period:'1',asOf:observedAt});
    const link = await page.getByRole('link',{name:/Agent 第 1 期 JSON/}).getAttribute('href');
    assert.deepEqual(Object.fromEntries(new URL(link,base).searchParams),suppliedQuery);
    await page.getByText('逐日请求、重试与失败明细',{exact:true}).click();
    await page.getByText('失败来源 sohu_510300',{exact:true}).waitFor();
    await page.getByText('逐基金概况（1 只）',{exact:true}).click();
    await page.getByText('缺行情 2026-12-11',{exact:true}).waitFor();
    await page.getByText('定时三源行情 4 / 5 日 · 定时公告目录 5 / 5 日',{exact:true}).waitFor();
    await page.getByText('定时成交量额核验 5 / 5 日',{exact:true}).waitFor();
    await page.getByText('封存校验和研究范围',{exact:true}).click();
    await page.getByText(maturity.reportSha256,{exact:true}).waitFor();
    const denominator=page.locator('dl[aria-label="封存共同窗口分母"]');
    for(const [years,value] of Object.entries(commonWindowEvidence.cohorts)){
      const group=denominator.getByText(years+' 年共同窗口',{exact:true}).locator('..');
      assert.equal(await group.locator('dd').innerText(),'每组 '+value.windowCount+' 期 · '+value.comparisonCount+' 组');
    }
    await page.getByText(commonWindowEvidence.sha256,{exact:true}).waitFor();
    assert.equal(await page.getByRole('table',{name:'当期逐日取证'}).getByRole('row').count(),6);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.deepEqual(problems,[]);
    if (screenshots) {
      await page.getByRole('region',{name:'每 5 个交易日复盘'}).screenshot({
        path:join(screenshots,`mock-weekly-${width}.png`),
        style:'.skip:not(:focus) {visibility:hidden}',
      });
    }
    mode='legacy';
    await visit();
    await summary.click();
    await page.getByText('尚无结论',{exact:true}).waitFor();
    assert.equal(await coverage.getByText('缺失环节',{exact:true}).count(),0);
    assert.equal(await coverage.getByText('逾时环节',{exact:true}).count(),0);
    await page.getByText('封存校验和研究范围',{exact:true}).click();
    await page.getByText(maturity.reportSha256,{exact:true}).waitFor();
    assert.equal(await denominator.count(),0);
    assert.deepEqual(problems,[]);
    await page.close();
    console.log(`${width}px · 双回执、缺失/逾时、来源覆盖、旧版封存及 Agent 时点核验通过（隔离测试）`);
  }
} finally {
  await browser.close();
}
