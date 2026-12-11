import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {join} from 'node:path';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [mode, base, screenshots, day = '2026-12-11'] = process.argv.slice(2);
if (!['fixture','live'].includes(mode) || !base || !/^\d{4}-\d{2}-\d{2}$/.test(day)) {
  throw Error('Usage: node tests/etf_expansion_close_checks.mjs <fixture|live> <workbench-base> [screenshots] [date]');
}
const host = new URL(base);
if (mode==='fixture' && !['localhost','127.0.0.1','[::1]'].includes(host.hostname)) {
  throw Error('The simulated status must be served from an isolated local workbench');
}
if (screenshots) await mkdir(screenshots,{recursive:true});

const api = '/api/v1/research/etf-expansion/';
const target = new URL('/workbench/#/etf-expansion',base).href;
const labels = {upcoming:'未到时点', awaiting_receipt:'待回执'};
const codes = ['510300','513500','159920','511010','510500','512100',
  '510880','513180','513100','511160','511130','518880'];
const capturedAt = day+'T17:30:17+08:00';
const nextDay = new Date(Date.parse(day+'T00:00:00Z')+86_400_000).toISOString().slice(0,10);

function fixtureStatus(state) {
  const status = {
    observedAt:state==='awaiting_receipt' ? nextDay+'T08:15:10+08:00' : day+'T17:31:00+08:00',
    firstScheduledDay:null,targetTradingDays:30,calendarVerifiedThrough:'2026-12-31',
    tradingDaysInWindow:0,scheduledPairs:0,weeklyPeriods:[],sessionLedger:[],attemptsByDay:{},
    latestScheduledSession:null,
  };
  if (state==='preview') return status;

  const names = ['official','sina','sohu'];
  const closeChecks = Object.fromEntries(codes.map(code=>[code,{
    threeSourceOhlc:code!=='510300',
    receivedSources:code==='510300' ? names.slice(0,2) : names,
    volume:{status:code==='159920'?'unknown':'confirmed'},
    catalog:code==='511010' ? {status:'blocked'} : {status:'complete',count:code==='513500'?2:0},
  }]));
  const evidence = {
    fundCount:codes.length,scheduledPrices:codes.length-1,reconciledPrices:codes.length,
    benchmarkAdmission:'blocked',allAdmission:'blocked',
    funds:Object.fromEntries(Object.entries(closeChecks).map(([code,check])=>[code,{
      scheduledPrice:check.threeSourceOhlc,price:check.threeSourceOhlc?'scheduled':'supplemental',
      volume:check.volume.status,catalog:check.catalog.status,noticeCount:check.catalog.count??null,
      registration:'pending',admission:code==='511010'?'blocked':'unreviewed',
      reasons:code==='511010'?['catalog_conflict','register_waiting']:['register_waiting'],
    }])),
  };
  status.latestScheduledSession = {
    day,
    phases:{
      close:{state:'captured',coverage:'partial',dueAt:day+'T17:30:00+08:00',readyAt:capturedAt,receipt:'fixture-close'},
      register:{state,coverage:null,dueAt:nextDay+'T08:15:00+08:00',readyAt:null,receipt:null},
    },
    closeChecks,evidence,
  };
  status.attemptsByDay[day] = [{
    id:'fixture-close',phase:'close',scheduled:true,state:'evidence_collected',
    startedAt:day+'T17:30:00+08:00',finishedAt:capturedAt,
  }];
  return status;
}

function statusResponse(page) {
  return page.waitForResponse(response=>new URL(response.url()).pathname===api+'status'
    && response.request().method()==='GET');
}

async function result(response) {
  assert.equal(response.status(),200,await response.text());
  return response.json();
}

function checkCounter(status) {
  assert.equal(status.firstScheduledDay,null);
  assert.equal(status.tradingDaysInWindow,0);
  assert.equal(status.targetTradingDays,30);
  assert.equal(status.scheduledPairs,0);
  assert.deepEqual(status.weeklyPeriods,[]);
}

async function checkNotStarted(panel) {
  await panel.getByText('0 / 30',{exact:true}).waitFor();
  await panel.getByText(/等待首个交易日的收盘和跨日登记回执齐备/).waitFor();
  await panel.getByText('预告 · 首个验收交易日确认后开始第 1 期。',{exact:true}).waitFor();
}

async function verifyCaptured(panel, status) {
  checkCounter(status);
  await checkNotStarted(panel);
  const current = status.latestScheduledSession;
  assert.equal(current?.day,day);
  assert.equal(current.phases.close.state,'captured');
  assert.ok(current.phases.close.receipt);
  assert.ok(Object.hasOwn(labels,current.phases.register.state));
  assert.equal(current.phases.register.receipt,null);
  assert.equal(current.phases.register.readyAt,null);
  const section = panel.getByRole('region',{name:day+' 定时取证',exact:true});
  const partial = current.phases.close.coverage==='partial' ? ' · 部分来源' : '';
  await section.getByText('收盘 已收证据'+partial+' · 跨日登记 '+labels[current.phases.register.state]+'。',{exact:true}).waitFor();
  const clocks = section.locator('.phase-clock');
  assert.equal(await clocks.count(),2);
  for(const [index,phase] of ['close','register'].entries()){
    const timing=current.phases[phase];
    const card=clocks.nth(index);
    const times=card.locator('time');
    assert.equal(await times.nth(0).getAttribute('datetime'),timing.dueAt);
    await card.getByText(/北京时间/).first().waitFor();
    if(timing.readyAt){
      assert.equal(await times.nth(1).getAttribute('datetime'),timing.readyAt);
      assert.equal(await card.locator('code').innerText(),timing.receipt);
      await card.getByText('实际收报',{exact:true}).waitFor();
    }else{
      assert.equal(await times.count(),1);
      assert.equal(await card.locator('code').count(),0);
      assert.equal(await card.getByText('实际收报',{exact:true}).count(),0);
    }
  }
  return section;
}

async function verifyTable(section, current) {
  const rows = Object.entries(current.closeChecks ?? {});
  assert.equal(rows.length,codes.length,'Latest close must expose all captured fund checks');
  const all = new Set(rows.map(([code])=>code));
  assert.deepEqual(all,new Set(codes));
  const count = predicate => rows.filter(([,row])=>predicate(row)).length;
  await section.getByText([
    '定时三源价格 '+count(row=>row.threeSourceOhlc)+' / '+rows.length,
    '成交量额 '+count(row=>row.volume?.status==='confirmed')+' / '+rows.length,
    '公告目录 '+count(row=>row.catalog?.status==='complete')+' / '+rows.length+'。',
  ].join(' · '),{exact:true}).waitFor();
  const summary = section.locator('summary').filter({hasText:'逐基金收盘证据'});
  const scroll = section.getByRole('region',{name:'逐基金收盘证据表',exact:true});
  if (!(await scroll.isVisible())) {
    await summary.focus();
    await summary.press('Enter');
  }
  await scroll.waitFor();
  const table = scroll.getByRole('table');
  assert.deepEqual(await table.getByRole('columnheader').allTextContents(),['基金','三源价格','成交量额','公告目录']);
  assert.equal(await table.getByRole('row').count(),rows.length+1);
  for (const [code,item] of rows) {
    const row = table.getByRole('row').filter({hasText:code});
    await row.getByRole('rowheader',{name:new RegExp(code+'$')}).waitFor();
    assert.deepEqual(await row.getByRole('cell').allTextContents(),[
      item.threeSourceOhlc ? '一致' : '待核 ('+item.receivedSources.length+' / 3)',
      item.volume?.status==='confirmed' ? '已核验' : '待核验',
      item.catalog?.status==='complete' ? '已核验 · '+item.catalog.count+' 条' : '待核验',
    ]);
  }
  await scroll.focus();
  assert.ok(await scroll.evaluate(element=>document.activeElement===element));
  const measured = await scroll.evaluate(element=>{
    const width = element.getBoundingClientRect().width;
    const overflow = element.scrollWidth-element.clientWidth;
    element.scrollLeft = Math.max(0,overflow);
    const scrollLeft = element.scrollLeft;
    element.scrollLeft = 0;
    return {width,overflow,scrollLeft};
  });
  assert.ok(measured.width>0);
  if (measured.overflow>1) assert.ok(measured.scrollLeft>0);
  return measured;
}

async function verifyDailyEvidence(page, section, status) {
  const evidence = status.latestScheduledSession.evidence;
  assert.ok(evidence,'Daily admission and price reconciliation are available before the first pair');
  const summary = section.getByText(day+' 逐基金覆盖与准入',{exact:true});
  const scroll = section.getByRole('region',{name:day+' 逐基金证据与准入',exact:true});
  if (!(await scroll.isVisible())) {
    await summary.focus();
    await summary.press('Enter');
  }
  await scroll.waitFor();
  const table = scroll.getByRole('table');
  assert.equal(await table.getByRole('row').count(),evidence.fundCount+1);
  await section.getByText(
    `定时三源价格 ${evidence.scheduledPrices} / ${evidence.fundCount} · 当前三源价格 ${evidence.reconciledPrices} / ${evidence.fundCount}。`,
    {exact:true},
  ).waitFor();
  const waitingRows = Object.values(evidence.funds).filter(row=>row.registration==='pending').length;
  assert.equal(await table.getByText('待登记回执',{exact:true}).count(),waitingRows);
  assert.equal(await table.getByText('待跨日登记',{exact:true}).count(),
    Object.values(evidence.funds).filter(row=>row.reasons.includes('register_waiting')).length);
  assert.ok(Object.values(evidence.funds).every(row=>row.admission!=='admitted'));

  const url = new URL(await section.getByRole('link',{name:/Agent 当日证据 JSON/}).getAttribute('href'),base);
  assert.equal(url.pathname,api+'day');
  assert.deepEqual(Object.fromEntries(url.searchParams),{day,asOf:status.observedAt});
  if (mode==='live') {
    const agent = await result(await page.request.get(url.href));
    assert.deepEqual(agent.evidence,evidence);
  }
}

async function installFixture(context, state) {
  await context.route('**/api/**', route=>{
    const url = new URL(route.request().url());
    if (url.pathname===api+'status') return route.fulfill({json:fixtureStatus(state.value)});
    if (url.pathname===api+'holdings') return route.fulfill({json:{as_of:day,funds:{},portfolios:{}}});
    if (url.pathname===api+'index') return route.fulfill({json:{verifiedIndexes:0,requestedIndexes:8,indexes:{}}});
    if (url.pathname===api+'comparisons') return route.fulfill({json:{comparisons:[],waiting:[]}});
    return route.fulfill({json:{}});
  });
}

const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
try {
  for (const width of [1440,390,320]) {
    const context = await browser.newContext({viewport:{width,height:900},hasTouch:width<500});
    const state = {value:'preview'};
    if (mode==='fixture') await installFixture(context,state);
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error=>errors.push(error.message));
    page.setDefaultTimeout(20000);
    const initial = statusResponse(page);
    await page.goto(target);
    const initialStatus = await result(await initial);
    const panel = page.getByRole('region',{name:'交易日运行验收',exact:true});
    const refresh = panel.getByRole('button',{name:'刷新回执',exact:true});
    const agent = panel.getByRole('link',{name:/Agent 运行回执 JSON/});
    if (mode==='fixture') {
      checkCounter(initialStatus);
      assert.equal(initialStatus.latestScheduledSession,null);
      await checkNotStarted(panel);
      assert.equal(await panel.getByRole('heading',{name:day+' 定时取证'}).count(),0);
      state.value = 'upcoming';
    }
    const pending = statusResponse(page);
    await refresh.click();
    const refreshed = await result(await pending);
    const section = await verifyCaptured(panel,refreshed);
    const agentUrl = new URL(await agent.getAttribute('href'),base);
    assert.equal(agentUrl.pathname,api+'status');
    assert.deepEqual(Object.fromEntries(agentUrl.searchParams),{asOf:refreshed.observedAt});
    const table = await verifyTable(section,refreshed.latestScheduledSession);
    await verifyDailyEvidence(page,section,refreshed);
    let finalState = refreshed;
    if (mode==='fixture') {
      state.value = 'awaiting_receipt';
      const pendingRegistration = statusResponse(page);
      await refresh.click();
      finalState=await result(await pendingRegistration);
      await verifyCaptured(panel,finalState);
      await verifyTable(section,finalState.latestScheduledSession);
      await verifyDailyEvidence(page,section,finalState);
    } else {
      const agentStatus = await result(await page.request.get(agentUrl.href,{timeout:20000}));
      checkCounter(agentStatus);
      assert.equal(agentStatus.observedAt,refreshed.observedAt);
      assert.deepEqual(agentStatus.latestScheduledSession,refreshed.latestScheduledSession);
    }
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.deepEqual(errors,[]);
    if (screenshots) {
      await page.evaluate(()=>document.activeElement?.blur());
      const panelHeight = await panel.evaluate(element=>Math.ceil(element.getBoundingClientRect().height));
      if (panelHeight>900) await page.setViewportSize({width,height:panelHeight+100});
      await panel.screenshot({path:join(screenshots,mode+'-close-'+width+'.png')});
    }
    console.log(JSON.stringify({mode,width,day,
      state:finalState.latestScheduledSession.phases.register.state,
      funds:codes.length,scheduledPairs:finalState.scheduledPairs,tradingDaysInWindow:finalState.tradingDaysInWindow,
      tableOverflowPx:table.overflow,refreshVerified:true,agentLinkVerified:true,phaseClocksVerified:true,
      liveAgentCompared:mode==='live',
    }));
    await context.close();
  }
} finally {
  await browser.close();
}

