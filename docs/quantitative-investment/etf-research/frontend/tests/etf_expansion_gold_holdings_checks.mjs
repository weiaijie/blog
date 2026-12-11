import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [base, mode] = process.argv.slice(2);
if (!base || (mode && mode !== '--fixture')) {
  throw Error('Usage: node tests/etf_expansion_gold_holdings_checks.mjs <workbench-base> [--fixture]');
}
const archive = JSON.parse(await readFile(
  new URL('../../reports/2026-12-12-518880-gold-asset-exposure/results.json', import.meta.url),
  'utf8',
));
const endpoint = '/api/v1/research/etf-expansion/holdings-gold';
const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
const cutoffQueryDay = '2026-12-11';
const cny = new Intl.NumberFormat('zh-CN', {minimumFractionDigits:2, maximumFractionDigits:2});

try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:900}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    if (mode === '--fixture') {
      await page.route('**' + endpoint + '?*', async route => {
        const query = new URL(route.request().url()).searchParams;
        const asOf = query.get('asOf');
        const observedAt = query.get('observedAt') ?? archive.checkedAt;
        if (asOf <= cutoffQueryDay || Date.parse(observedAt) < Date.parse(archive.checkedAt)) {
          const {scope,periodEnd,checkedAt} = archive;
          await route.fulfill({json:{status:'not_yet_available',scope,periodEnd,checkedAt,asOf,observedAt}});
        } else {
          await route.fulfill({json:{...archive,status:'verified',asOf,observedAt}});
        }
      });
    }
    await page.goto(new URL('/workbench/#/etf-expansion', base).href);
    const picker = page.getByRole('combobox',{name:'选择 ETF',exact:true});
    const panel = page.getByRole('region',{name:'黄金现货与延期交收',exact:true});
    assert.equal(await panel.count(),0);
    await picker.selectOption('518880');
    const table = panel.getByRole('table');
    await table.waitFor();
    assert.deepEqual((await table.getByRole('columnheader').allTextContents()).slice(1),['2026-06-30','2026-09-30']);
    const agentLink = panel.getByRole('link',{name:/^Agent 黄金持仓 JSON/});
    const link = new URL(await agentLink.getAttribute('href'),base);
    assert.equal(link.pathname,endpoint);
    assert.ok(link.searchParams.get('observedAt'));
    const shown = await page.evaluate(async url => (await fetch(url)).json(),link.pathname + link.search);
    assert.equal(shown.status,'verified');
    assert.deepEqual(shown.periods,archive.periods);

    async function row(label, values) {
      const heading = table.getByRole('rowheader',{name:label,exact:true});
      assert.deepEqual(await heading.locator('..').getByRole('cell').allTextContents(), values);
    }
    await row('Au9999 现货公允价值（元）', Object.values(shown.periods).map(p=>cny.format(Number(p.spot.fairValueCny))));
    await row('Au(T+D) 市值（元）', ['338,752,870.00','未知']);
    await row('Au(T+D) 公允价值变动（元）', ['60,586,546.69','未知']);
    await row('可抵销期货暂收款（元）', ['60,586,546.69','未知']);
    await row('衍生品账面列（元）', ['净额 0.00','横线，账面按 0.00 列示']);
    await row('报告期贵金属租借登记费（元）', ['59,200.00','未知']);
    await row('期末贵金属租出余额（元）', ['未知','未知']);
    assert.equal(await table.getByRole('link',{name:/^官方报告/}).count(),2);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));

    await picker.selectOption('510300');
    assert.equal(await panel.count(),0);
    await picker.selectOption('518880');
    await page.getByLabel('历史查询日').fill(cutoffQueryDay);
    await page.getByRole('button',{name:'查询当天可见证据'}).click();
    await panel.getByRole('status').filter({hasText:/证据|尚未就绪/}).filter({hasText:'尚未就绪'}).waitFor();
    assert.equal(await table.count(),0);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({width,fixture:mode==='--fixture',browser:browser.version(),
      comparedPeriods:Object.keys(shown.periods), verifiedRows:7, oldQueryShowsNoAmounts:true, noPageOverflow:true}));
    await page.close();
  }
} finally {
  await browser.close();
}
