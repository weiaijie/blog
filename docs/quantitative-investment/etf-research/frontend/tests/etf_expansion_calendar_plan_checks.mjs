import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {join} from 'node:path';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [mode,base,screenshots] = process.argv.slice(2);
if (!base || !['live','fixture'].includes(mode)) {
  throw Error('Usage: node tests/etf_expansion_calendar_plan_checks.mjs <live|fixture> <workbench-base> [screenshots]');
}
if (mode==='fixture' && !['127.0.0.1','localhost','[::1]'].includes(new URL(base).hostname)) {
  throw Error('Calendar fixtures require an isolated local workbench');
}
if (screenshots) await mkdir(screenshots,{recursive:true});
const prefix = '/api/v1/research/etf-expansion/';
const verifiedThrough = '2026-12-31';
const scheduled = ['2026-12-11','2026-12-14','2026-12-15','2026-12-16','2026-12-17',
  '2026-12-18','2026-12-21','2026-12-22','2026-12-23','2026-12-24',
  '2026-12-25','2026-12-28','2026-12-29','2026-12-30','2026-12-31'];

function fixture(basis) {
  const startDay = basis==='not_started' ? null : scheduled[0];
  const confirmed = basis==='confirmed';
  const reviewTargets = startDay ? Array.from({length:6},(_,index)=>{
    const sessions = scheduled.slice(index*5,index*5+5);
    const endDay = sessions.at(4) ?? null;
    const tomorrow = endDay ? new Date(Date.parse(endDay+'T00:00:00Z')+86_400_000).toISOString().slice(0,10) : null;
    return {period:index+1,sessions,endDay,registerDueAt:tomorrow ? tomorrow+'T08:15:00+08:00' : null};
  }) : [];
  return {
    observedAt:confirmed?'2026-12-12T08:16:00+08:00':'2026-12-11T19:34:13+08:00',
    firstScheduledDay:confirmed?startDay:null, calendarVerifiedThrough:verifiedThrough,
    targetTradingDays:30, tradingDaysInWindow:confirmed?1:0, scheduledPairs:confirmed?1:0,
    weeklyPeriods:[], sessionLedger:[], attemptsByDay:{}, latestScheduledSession:null,
    calendarPlan:{basis,startDay,verifiedThrough,targetTradingDays:30,plannedSessions:startDay?scheduled:[],
      awaitingCalendarDays:startDay?15:null,reviewTargets},
  };
}

async function checkPage(page,status) {
  const plan = status.calendarPlan;
  assert.ok(plan);
  assert.equal(plan.verifiedThrough,status.calendarVerifiedThrough);
  const panel = page.getByRole('region',{name:'交易日运行验收',exact:true});
  const calendar = panel.getByRole('region',{name:plan.targetTradingDays+' 个交易日安排',exact:true});
  await calendar.waitFor();
  await panel.getByText(status.tradingDaysInWindow+' / '+status.targetTradingDays,{exact:true}).waitFor();
  if (plan.basis==='not_started') {
    await calendar.getByText('等待首次定时收盘，起算日待确认。',{exact:true}).waitFor();
    assert.equal(await calendar.locator('summary').count(),0);
    return;
  }
  if (plan.basis==='awaiting_registration') {
    assert.equal(status.tradingDaysInWindow,0);
    assert.equal(status.scheduledPairs,0);
    await calendar.getByText(`预览从 ${plan.startDay} 的定时收盘排期，起算等该日登记回执确认。`,{exact:true}).waitFor();
  } else {
    assert.equal(plan.basis,'confirmed');
    assert.equal(plan.startDay,status.firstScheduledDay);
    await calendar.getByText('从 '+plan.startDay+' 排期。',{exact:true}).waitFor();
  }
  assert.ok(plan.plannedSessions.every(day=>day<=plan.verifiedThrough));
  await calendar.getByText(`已核验日历可排 ${plan.plannedSessions.length} / ${plan.targetTradingDays} 个交易日。`,{exact:false}).waitFor();
  if (plan.awaitingCalendarDays) {
    await calendar.getByText(`剩余 ${plan.awaitingCalendarDays} 个待官方交易日历。`,{exact:true}).waitFor();
  }
  if (plan.reviewTargets.length) {
    const toggle = calendar.getByText('查看每五日预计登记时点',{exact:true});
    await toggle.focus();
    await toggle.press('Enter');
    const periods = calendar.getByRole('list',{name:'五日复盘登记排期',exact:true}).getByRole('listitem');
    assert.equal(await periods.count(),plan.reviewTargets.length);
    for (const [i,target] of plan.reviewTargets.entries()) {
      const period = periods.nth(i);
      await period.getByText(`第 ${target.period} 期`,{exact:true}).waitFor();
      if (target.registerDueAt) {
        assert.equal(target.sessions.length,5);
        assert.equal(target.endDay,target.sessions.at(-1));
        assert.equal(await period.locator('time').getAttribute('datetime'),target.registerDueAt);
      } else {
        await period.getByText('待官方日历确认',{exact:true}).waitFor();
      }
    }
  }
}

const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:870}});
    const errors = [];
    page.on('pageerror',error=>errors.push(error.message));
    page.setDefaultTimeout(15000);
    let basis;
    if (mode==='fixture') await page.route('**/api/**',route=>{
      const path = new URL(route.request().url()).pathname;
      if (path===prefix+'status') return route.fulfill({json:fixture(basis)});
      if (path===prefix+'holdings') return route.fulfill({json:{as_of:'2026-12-11',funds:{},portfolios:{}}});
      if (path===prefix+'index') return route.fulfill({json:{indexes:{},verifiedIndexes:0,requestedIndexes:8}});
      if (path===prefix+'comparisons') return route.fulfill({json:{comparisons:[],waiting:[]}});
      return route.fulfill({json:{}});
    });
    for (const state of mode==='fixture' ? ['not_started','confirmed','awaiting_registration'] : [undefined]) {
      basis=state;
      const pending=page.waitForResponse(response=>new URL(response.url()).pathname===prefix+'status');
      const location = new URL('/workbench/#/etf-expansion',base);
      if (state) location.searchParams.set('calendar-fixture',state);
      await page.goto(location.href);
      const response=await pending;
      assert.equal(response.status(),200);
      const status=await response.json();
      await checkPage(page,status);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      assert.deepEqual(errors,[]);
      console.log(`${mode} ${width}px · ${status.calendarPlan.basis} · 排期 ${status.calendarPlan.plannedSessions.length} 日，实际 ${status.tradingDaysInWindow} 日 / ${status.scheduledPairs} 对`);
    }
    if (screenshots) {
      await page.mouse.move(1,1);
      await page.getByRole('region',{name:'30 个交易日安排',exact:true}).screenshot({
        path:join(screenshots,`calendar-${mode}-${width}.png`),style:'.skip:not(:focus) {visibility:hidden}',
      });
    }
    await page.close();
  }
} finally {
  await browser.close();
}
