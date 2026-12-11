import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [mode,base] = process.argv.slice(2);
if (!['fixture','live'].includes(mode) || !base) {
  throw Error('Usage: node tests/etf_dec10_changes_checks.mjs <fixture|live> <workbench-base>');
}
if (mode === 'fixture' && !['127.0.0.1','localhost','[::1]'].includes(new URL(base).hostname)) {
  throw Error('Fixtures require an isolated workbench.');
}

const endpoint = version => new URL('/api/'+version+'/backtest/data-change',base).href;
const route = path => new URL('#/changes'+path,base).href;
const archive = async folder => JSON.parse(await readFile(new URL('../../reports/'+folder+'/comparison.json',import.meta.url),'utf8'));
const count = value => value > 0 ? '+'+value : String(value);
const money = value => Number(value).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const cents = value => Math.round(Number(value)*100);

const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:960},reducedMotion:'reduce'});
    const errors = [];
    page.on('pageerror',error=>errors.push(error.message));
    if (mode === 'fixture') {
      const fixtures = await Promise.all([
        archive('2026-12-11-dec10-version-change'),archive('2026-11-23-six-session-change'),
        archive('2026-11-13-data-change'),
      ]);
      // Distinct fixture value confirms the page derives the count from the payload.
      fixtures[0].scenarios[0].newHaltBlockedOrders = 7;
      for (const [index,api] of ['v8','v3','v2'].entries()) {
        await page.route(endpoint(api),request=>request.fulfill({json:fixtures[index]}));
      }
    }
    const receipt = page.waitForResponse(endpoint('v8'));
    await page.goto(route('/dec10'));
    const response = await receipt;
    assert.ok(response.ok());
    const result = await response.json();
    assert.equal(result.oldThrough,'2026-12-09');
    assert.equal(result.newThrough,'2026-12-10');
    assert.deepEqual(result.newSessions,['2026-12-10']);
    assert.equal(result.scenarios.length,11);
    const link = page.getByRole('link',{name:'Agent：版本对比JSON',exact:true});
    await link.waitFor();
    assert.equal(new URL(await link.getAttribute('href'),base).href,endpoint('v8'));
    await page.getByRole('heading',{name:'新增1个交易日，结果改变了什么'}).waitFor();
    await page.getByText(/12月9日版 → 12月10日版/).waitFor();
    const blocked = result.scenarios.reduce((sum,scenario)=>sum+scenario.newHaltBlockedOrders,0);
    assert.equal(blocked,mode === 'fixture' ? 7 : 0);
    await page.getByText(new RegExp('合计新增 11 个一年窗口、11 个两年窗口。新增满期窗口共 '+blocked+' 笔')).waitFor();

    for (const [group,expected] of [['domestic',7],['markets',4]]) {
      await page.getByRole('combobox',{name:'比较范围',exact:true}).selectOption(group);
      const scenarios = result.scenarios.filter(scenario=>scenario.group === group);
      assert.equal(scenarios.length,expected);
      for (const year of ['1','2']) {
        await page.getByRole('combobox',{name:'持有期限',exact:true}).selectOption(year);
        const rows = page.locator('.change-table tbody tr');
        assert.equal(await rows.count(),expected);
        for (const [index,scenario] of scenarios.entries()) {
          const period = scenario.periods[year];
          assert.equal(period.addedMaturities,1);
          assert.equal(period.newWindows.length,1);
          const row = rows.nth(index);
          assert.equal(await row.locator('button').innerText(),scenario.label);
          const cells = row.locator('td');
          for (const [column,key] of ['count','profitable','reached'].entries()) {
            const value = await cells.nth(column).innerText();
            assert.ok(value.includes(period.before[key]+' → '+period.after[key]));
            assert.ok(value.includes('（'+count(period.delta[key])+'）'));
          }
          assert.ok((await cells.nth(3).innerText()).includes(money(period.before.worstPnl)+' → '+money(period.after.worstPnl)));
        }
      }
    }

    assert.equal(result.controls.length,2);
    await page.getByRole('columnheader',{name:'12月10日权益差（元）',exact:true}).waitFor();
    const announcement = page.getByRole('link',{name:'2026-12-10 停牌公告 ↗',exact:true});
    assert.equal(await announcement.getAttribute('href'),result.haltNotices[0].url);
    for (const [quantity,effect] of [[19600,5418],[6500,1800]]) {
      const control = result.controls.find(row=>row.order.requested===quantity);
      assert.equal(control.order.filled,0);
      assert.equal(cents(control.endingEffect),effect);
      await page.getByText(quantity+' / 0',{exact:true}).waitFor();
      if (mode === 'fixture') continue;
      const detailUrl = endpoint('v8')+'-detail?'+new URLSearchParams({case:control.case});
      const waiting = page.waitForResponse(detailUrl);
      await page.getByRole('button',{name:control.order.day+' · '+control.label,exact:true}).click();
      const detailResponse = await waiting;
      assert.ok(detailResponse.ok());
      const detail = await detailResponse.json();
      assert.equal(detail.case.dataVersion,'verified-2026-12-10');
      assert.equal(cents(detail.counterfactual.effect),effect);
      assert.equal(cents(detail.counterfactual.contribution.totals.net),effect);
      assert.equal(detail.counterfactual.dailyGap.days.reduce((sum,row)=>sum+cents(row.change),0),effect);
      await page.getByText('按公告执行 减 假设忽略新增停牌：+'+money(effect/100)+'元。',{exact:false}).waitFor();
      await page.getByRole('heading',{name:'整个区间的条件差额',exact:true}).waitFor();
      await page.locator('.order-list').getByText(/开盘停牌/).waitFor();
      await page.getByRole('img',{name:/同区间权益/}).locator('canvas').first().waitFor();
      const detailLink = page.getByRole('link',{name:'Agent：区间明细JSON',exact:true});
      assert.equal(new URL(await detailLink.getAttribute('href'),base).href,detailUrl);
      assert.equal(await page.getByRole('combobox',{name:'核对交易日'}).inputValue(),'2026-12-10');
      if (width === 390 && quantity === 19600 && process.env.ETF_DEC10_CHANGES_SCREENSHOT) {
        await page.getByRole('heading',{name:'整个区间的条件差额',exact:true}).scrollIntoViewIfNeeded();
        await page.screenshot({path:process.env.ETF_DEC10_CHANGES_SCREENSHOT});
      }
    }
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    for (const [month,api] of [['11月20日','v3'],['11月12日','v2']]) {
      const next = page.waitForResponse(endpoint(api));
      await page.getByRole('link',{name:'查看'+month+'版对比',exact:true}).click();
      assert.ok((await next).ok());
      await link.waitFor();
      assert.equal(new URL(await link.getAttribute('href'),base).href,endpoint(api));
    }
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({mode,width,modelAndBenchmarkRows:22,newMatureWindows:22,
      blocked,controls:result.controls.length,liveAttribution:mode==='live',legacyRoutes:true,noOverflow:true}));
    await page.close();
  }
} finally {
  await browser.close();
}
