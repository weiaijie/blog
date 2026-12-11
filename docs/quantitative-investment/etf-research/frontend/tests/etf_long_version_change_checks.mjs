import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [mode,base,fixturePath] = process.argv.slice(2);
if (!['fixture','live'].includes(mode) || !base || (mode === 'fixture' && !fixturePath)) {
  throw Error('Usage: node tests/etf_long_version_change_checks.mjs <fixture|live> <workbench-base> [summary-json]');
}
if (mode === 'fixture' && !['127.0.0.1','localhost','[::1]'].includes(new URL(base).hostname)) {
  throw Error('Fixtures require an isolated workbench.');
}

const shortEndpoint = new URL('/api/v8/backtest/data-change',base).href;
const longEndpoint = shortEndpoint+'-from-nov20';
const shortFixturePath = new URL('../../reports/2026-12-11-dec10-version-change/comparison.json',import.meta.url);
const [fixture,shortFixture] = mode === 'fixture'
  ? await Promise.all([fixturePath,shortFixturePath].map(async path=>JSON.parse(await readFile(path,'utf8'))))
  : [null,null];
const dates = ['2026-11-24','2026-11-25','2026-11-30','2026-12-01','2026-12-04','2026-12-09','2026-12-10'];
const precisePct = x=>(100*Number(x)).toFixed(6)+'%';
const cents = x=>Math.round(100*Number(x));

async function readDetail(page,button,caseId) {
  const detailUrl = longEndpoint+'-detail?'+new URLSearchParams({case:caseId});
  const waiting = page.waitForResponse(detailUrl);
  await button.click();
  const response = await waiting;
  assert.ok(response.ok());
  const detail = await response.json();
  const reference = page.getByRole('link',{name:'Agent：区间明细JSON',exact:true});
  await reference.waitFor();
  assert.equal(new URL(await reference.getAttribute('href'),base).href,detailUrl);
  const gap = detail.counterfactual;
  assert.equal(cents(gap.contribution.totals.net),cents(gap.effect));
  assert.equal(gap.dailyGap.days.reduce((sum,row)=>sum+cents(row.change),0),cents(gap.effect));
  await page.getByRole('img',{name:/同区间权益/}).locator('canvas').first().waitFor();
  return detail;
}

const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:960},reducedMotion:'reduce'});
    const errors = [];
    page.on('pageerror',error=>errors.push(error.message));
    if (mode === 'fixture') {
      await page.route(longEndpoint,route=>route.fulfill({json:fixture}));
      await page.route(shortEndpoint,route=>route.fulfill({json:shortFixture}));
    }
    const receipt = page.waitForResponse(longEndpoint);
    await page.goto(new URL('#/changes/nov20-dec10',base).href);
    const response = await receipt;
    assert.ok(response.ok());
    const report = await response.json();
    assert.equal(report.oldThrough,'2026-11-20');
    assert.equal(report.newThrough,'2026-12-10');
    assert.equal(report.newSessions.length,14);
    assert.deepEqual(report.openingHalts,dates);
    assert.equal(report.scenarios.length,11);
    const link = page.getByRole('link',{name:'Agent：版本对比JSON',exact:true});
    await link.waitFor();
    assert.equal(new URL(await link.getAttribute('href'),base).href,longEndpoint);
    await page.getByRole('heading',{name:'新增14个交易日，结果改变了什么',exact:true}).waitFor();
    await page.getByText(/11月20日版 → 12月10日版/).waitFor();
    await page.getByText('标普 ETF 新增开盘停牌 7 日，'+dates.join('、')+'。',{exact:true}).waitFor();
    await page.getByText(/合计新增 154 个一年窗口、154 个两年窗口。新增满期窗口共 30 笔/).waitFor();
    assert.equal(report.scenarios.reduce((sum,row)=>sum+row.newHaltBlockedOrders,0),30);
    assert.deepEqual(report.openingHaltBreakdown,[{day:'2026-12-01',symbol:'513500',blockedOrders:30}]);
    await page.getByText('满期拦单 2026-12-01 · ETF 513500 · 30 笔。',{exact:true}).waitFor();
    for (const row of report.scenarios) {
      for (const year of ['1','2']) assert.equal(row.periods[year].addedMaturities,14);
    }

    const sp500 = report.scenarios.find(row=>row.id==='market-sp500');
    const triggered = sp500.periods['1'].newWindows.filter(row=>row.haltTargetDelta);
    assert.equal(sp500.periods['1'].haltEffect.reached,1);
    assert.equal(triggered.length,1);
    const [window] = triggered;
    assert.equal(window.haltTargetDelta,1);
    assert.ok(Number(window.annualized_return)>=0.04);
    assert.ok(Number(window.withoutHaltAnnualizedReturn)<0.04);
    assert.deepEqual(window.orders.map(o=>[o.day,o.symbol,o.filled]),[['2026-12-01','513500',0]]);
    await page.getByText(/标普500.*1 年窗口的年化达标次数受停牌规则影响 \+1 次/).waitFor();
    await page.getByText('按公告 '+precisePct(window.annualized_return)+'，假设取消新增停牌 '
      +precisePct(window.withoutHaltAnnualizedReturn),{exact:true}).waitFor();
    const trigger = page.getByRole('button',{name:'查看达标变化窗口 '+window.start+' 至 '+window.end,exact:true});
    await trigger.waitFor();
    const diagnostics = page.getByRole('heading',{name:'未满期的开盘拦单诊断',exact:true});
    await diagnostics.waitFor();
    const diagnosticPanel = diagnostics.locator('..');
    assert.equal(report.controls.length,14);
    assert.equal(await diagnosticPanel.locator('tbody tr').count(),14);
    await diagnosticPanel.getByText(/持有期间可能经过其余停牌日/).waitFor();

    if (mode==='live') {
      const detail = await readDetail(page,trigger,window.case);
      assert.equal(detail.case.kind,'new');
      assert.equal(detail.case.start,window.start);
      assert.equal(cents(detail.counterfactual.effect),cents(window.haltEffectPnl));
      assert.equal(await page.getByRole('combobox',{name:'比较范围',exact:true}).inputValue(),'markets');
      assert.equal(await page.getByRole('combobox',{name:'持有期限',exact:true}).inputValue(),'1');
      assert.equal(await page.locator('.new-window-table tbody tr').count(),14);
      assert.equal(await page.getByRole('combobox',{name:'核对交易日'}).inputValue(),'2026-12-01');
      await page.locator('.order-list').getByText(/开盘停牌/).waitFor();
      if (width===390 && process.env.ETF_LONG_VERSION_SCREENSHOT) {
        await page.getByRole('heading',{name:/标普500.*区间核对/}).scrollIntoViewIfNeeded();
        await page.screenshot({path:process.env.ETF_LONG_VERSION_SCREENSHOT});
      }
      const first = report.controls[0];
      const diagnosticButton = diagnosticPanel.getByRole('button',{name:first.order.day+' · '+first.label,exact:true});
      const short = await readDetail(page,diagnosticButton,first.case);
      assert.equal(short.case.kind,'diagnostic');
      assert.equal(cents(short.counterfactual.effect),cents(first.endingEffect));
      await page.getByText(/此账户用于短区间规则诊断/).waitFor();
    }
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    const shortReceipt = page.waitForResponse(shortEndpoint);
    await page.getByRole('link',{name:'12月9日 → 12月10日对比',exact:true}).click();
    assert.ok((await shortReceipt).ok());
    await link.waitFor();
    assert.equal(new URL(await link.getAttribute('href'),base).href,shortEndpoint);
    const longReceipt = page.waitForResponse(longEndpoint);
    await page.getByRole('link',{name:'11月20日 → 12月10日对比',exact:true}).click();
    assert.ok((await longReceipt).ok());
    await link.waitFor();
    assert.equal(new URL(await link.getAttribute('href'),base).href,longEndpoint);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({mode,width,matureWindows:308,matureBlockedOrders:30,
      haltDates:7,thresholdDelta:1,shortCases:14,liveAttribution:mode==='live',linksTwoWay:true,noOverflow:true}));
    await page.close();
  }
} finally {
  await browser.close();
}
