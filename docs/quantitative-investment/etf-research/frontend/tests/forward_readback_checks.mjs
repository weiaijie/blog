// Run against a local build with an installed Playwright and Chromium.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const base = process.argv[2];
if (!base) throw Error('Usage: node tests/forward_readback_checks.mjs <local-workbench-base>');

const endpoint = '/api/v1/research/forward-milestones';
const commit = 'a'.repeat(40);
const hostReadyAt = '2026-12-09T08:10:36.923456+00:00';
const verifiedAt = '2026-12-10T00:26:02.168744+08:00';
const latest = '2026-12-10';
const checked = '2026-12-09';
const verify = {
  status:'verified', valuationThrough:checked, verifiedAt, hostReadyAt, commit,
  commitUrl:'https://github.com/weiaijie/blog/commit/' + commit,
  receiptUrl:'https://github.com/weiaijie/blog/blob/redesign-pc/mock-readback.json',
  invalidReceipts:0,
};
const cases = {
  '01:00:00':{ status:'awaiting_readback', invalidReceipts:0 },
  '02:00:00':verify,
  '03:00:00':{ status:'unverified', invalidReceipts:1 },
  '04:00:00':{ status:'conflicting_evidence', invalidReceipts:2 },
  '05:00:00':undefined,
};
const market = { asOf:latest, sessions:26, curve:[], coverage:{} };
const account = {
  netPnlCny:'21.30', netReturn:.008, netAnnualized:null, maxCloseDrawdown:0,
  totalCostCny:'2', commissionsCny:'1', taxCny:'0', slippageCny:'1', recovery:null,
};
const progress = Object.fromEntries([
  'cash','bond_hold','equity_hold','monthly_20_80','monthly_50_50','trend_120',
].map(strategy=>[strategy+'_base',{...account,strategy}]));

const browser = await chromium.launch({ executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE });
try {
  for (const width of [1440,390]) {
    const page = await browser.newPage({ viewport:{width,height:900} });
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/api/**', route => {
      const url = new URL(route.request().url());
      if (url.pathname === endpoint) {
        const query = url.searchParams.get('asOf');
        const githubReadback = query ? cases[query.slice(11,19)] : verify;
        return route.fulfill({json:{
          asOf:query ? checked : latest, anchorOn:'2026-11-05', valuationSessions:25,
          returnIntervals:24, firstReturnSession:'2026-11-06', progress, githubReadback,
          milestones:[{months:6,anniversary:'2027-05-05',endSession:null,state:'accumulating',accounts:null}],
          publication:{availableAt:'2026-12-09T16:10:36+08:00',mode:'published'},
        }});
      }
      if (url.pathname.endsWith('/market-data')) return route.fulfill({json:market});
      if (url.pathname.endsWith('/backtest/options')) return route.fulfill({json:{}});
      return route.fulfill({status:404,json:{error:'Outside this test fixture'}});
    });
    await page.goto(new URL('/workbench/#/', base).href);
    const section = page.getByRole('region',{name:'18 户前瞻模拟'});
    const readback = section.getByRole('region',{name:'GitHub 发布与读回'});
    const badge = readback.getByRole('status');
    const agent = section.getByRole('link',{name:'Agent 同源 JSON'});
    const older = readback.getByText('最新账户估值等待 GitHub 读回。',{exact:true});
    await older.waitFor();
    assert.equal(await badge.innerText(),'已通过 GitHub 读回核验');
    assert.equal(await section.getByText('账户估值截至', {exact:false}).innerText(),
      '账户估值截至 2026-12-10 · 25 个收盘估值日 · 24 个收益区间');
    assert.equal(await readback.locator('time[datetime="2026-12-09"]').innerText(),checked);
    assert.equal(await readback.locator(`time[datetime="${hostReadyAt}"]`).innerText(),'2026/12/9 16:10:36');
    assert.equal(await readback.locator(`time[datetime="${verifiedAt}"]`).innerText(),'2026/12/10 00:26:02');
    const commitLink = readback.getByRole('link',{name:/^GitHub 提交/});
    assert.equal(await commitLink.getAttribute('href'),verify.commitUrl);
    assert.equal(await commitLink.locator('code').getAttribute('title'),commit);
    assert.equal((await commitLink.locator('code').innerText()).trim(),commit.slice(0,12));
    await commitLink.focus();
    assert.ok(await commitLink.evaluate(element=>element===document.activeElement));
    assert.equal(await readback.getByRole('link',{name:'查看读回回执'}).getAttribute('href'),verify.receiptUrl);
    assert.equal(await agent.getAttribute('href'),endpoint);
    const bounds = await readback.boundingBox();
    assert.ok(bounds && bounds.x>=0 && bounds.x+bounds.width<=width+1);
    assert.ok(await readback.evaluate(element=>element.scrollWidth<=element.clientWidth+1));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.equal(await section.getByRole('rowheader',{name:'现金'}).count(),1);
    assert.equal(await section.getByText('观察中',{exact:true}).count(),1);

    async function historical(clock) {
      const query = '2026-12-10T'+clock+'+08:00';
      await section.getByLabel('按时点回看（北京时间）').fill('2026-12-10T'+clock);
      await section.getByRole('button',{name:'查看',exact:true}).click();
      await section.getByText('账户估值截至 '+checked,{exact:false}).waitFor();
      const href = new URL(await agent.getAttribute('href'),page.url());
      assert.equal(href.searchParams.get('asOf'),query);
    }

    await historical('01:00:00');
    assert.equal(await badge.innerText(),'最新账户估值等待 GitHub 读回');
    assert.equal(await readback.locator('time,a').count(),0);
    await historical('02:00:00');
    assert.equal(await badge.innerText(),'已通过 GitHub 读回核验');
    assert.equal(await older.count(),0);
    await historical('03:00:00');
    assert.equal(await badge.innerText(),'GitHub 回执待核验');
    assert.equal(await readback.getByText('1 份读回回执未通过校验。').count(),1);
    assert.equal(await readback.locator('time,a').count(),0);
    await historical('04:00:00');
    assert.equal(await badge.innerText(),'GitHub 回执证据有冲突');
    assert.equal(await readback.getByText('2 份读回回执未通过校验。').count(),1);
    await historical('05:00:00');
    assert.equal(await readback.count(),0);
    assert.equal(await section.getByRole('rowheader',{name:'现金'}).count(),1);
    await section.getByRole('button',{name:'回到最新'}).click();
    await older.waitFor();
    assert.equal(await agent.getAttribute('href'),endpoint);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({width,readbackCases:6,beijingTime:true,keyboardLink:true,valuationPreserved:true,overflow:false}));
    await page.close();
  }
} finally {
  await browser.close();
}
