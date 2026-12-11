import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {join} from 'node:path';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [base,screenshots] = process.argv.slice(2);
if (!base) throw Error('Usage: node tests/etf_expansion_browser_checks.mjs <workbench-base> [screenshots]');
if (screenshots) await mkdir(screenshots,{recursive:true});
const prefix = '/api/v1/research/etf-expansion/';
const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});

try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:900}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.setDefaultTimeout(15000);
    await page.goto(new URL('/workbench/#/etf-expansion',base).href);
    await page.getByRole('heading',{name:'ETF 扩容与持仓穿透'}).waitFor();
    await page.getByRole('heading',{name:'交易日运行验收'}).waitFor();
    const fund = page.getByRole('combobox',{name:'选择 ETF',exact:true});
    await fund.waitFor();
    assert.equal(await fund.locator('option').count(),12);
    if (width <= 760) await page.getByText('更多',{exact:true}).click();
    assert.ok(await page.getByRole('navigation').getByRole('link',{name:'ETF 持仓穿透',exact:true}).isVisible());
    if (width <= 760) await page.getByText('更多',{exact:true}).click();
    await page.getByText('2026-11-30 的官方指数权重',{exact:false}).waitFor();
    await fund.selectOption('513100');
    const table = page.getByRole('region',{name:'指数成分和基金权重对照'});
    await table.waitFor();
    assert.match((await table.getByRole('row').filter({hasText:'NVDA'}).innerText()),/8\.36%\s+7\.55%/);
    assert.equal(await table.getByRole('row').count(),11);
    assert.ok(await page.getByRole('link',{name:'官方季度报告',exact:false}).getAttribute('href'));
    if (screenshots) await page.screenshot({path:join(screenshots,`fund-${width}.png`),fullPage:true});

    await page.getByRole('button',{name:'组合穿透',exact:true}).click();
    const exposure = page.getByRole('region',{name:'组合穿透'});
    await exposure.getByText('9 项',{exact:true}).waitFor();
    await exposure.getByRole('button',{name:/Alphabet/}).click();
    const parts = exposure.getByRole('list',{name:'逐基金贡献'});
    await parts.getByText('证券代码 GOOGL、GOOG',{exact:true}).first().waitFor();
    assert.equal(await parts.getByText('证券代码 GOOGL、GOOG',{exact:true}).count(),2);
    await page.getByRole('combobox',{name:'选择组合'}).selectOption('hk_equity');
    await exposure.getByText('3 项',{exact:true}).waitFor();

    const editor = page.getByRole('region',{name:'自定义配比'});
    const fund1=editor.getByRole('group',{name:'基金 1',exact:true});
    const fund2=editor.getByRole('group',{name:'基金 2',exact:true});
    const fund3=editor.getByRole('group',{name:'基金 3',exact:true});
    await fund1.getByRole('combobox').selectOption('510500');
    await fund2.getByRole('combobox').selectOption('513100');
    await fund3.getByRole('combobox').selectOption('511010');
    await fund1.getByRole('textbox',{name:'权重（%）'}).fill('25');
    await fund2.getByRole('textbox',{name:'权重（%）'}).fill('25');
    await fund3.getByRole('textbox',{name:'权重（%）'}).fill('45');
    await editor.getByRole('button',{name:'计算组合敞口'}).click();
    await editor.getByText(/合计须为 100%/).waitFor();
    await fund3.getByRole('textbox',{name:'权重（%）'}).fill('50');
    const requestedWeights = {510500:'0.25',511010:'0.5',513100:'0.25'};
    const decode = text => Object.fromEntries(text.split(',').map(pair=>pair.split(':')));
    const response = page.waitForResponse(result => {
      const url = new URL(result.url());
      return url.pathname === prefix+'holdings' && url.searchParams.has('weights');
    });
    await editor.getByRole('button',{name:'计算组合敞口'}).click();
    const result = await response;
    assert.ok(result.ok(),await result.text());
    assert.deepEqual(decode(new URL(result.url()).searchParams.get('weights')),requestedWeights);
    const report = await result.json();
    await editor.getByText('已更新上方的自定义组合。',{exact:true}).waitFor();
    const link = await exposure.getByRole('link',{name:'Agent 当前组合 JSON',exact:false}).getAttribute('href');
    const agent = new URL(link,base);
    assert.equal(agent.searchParams.get('asOf'),report.as_of);
    assert.deepEqual(decode(agent.searchParams.get('weights')),requestedWeights);
    assert.deepEqual((await (await page.request.get(agent.href)).json()).portfolios.requested,report.portfolios.requested);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    if (screenshots) await page.screenshot({path:join(screenshots,`portfolio-${width}.png`),fullPage:true});

    await page.getByLabel('历史查询日').fill('2026-10-27');
    await page.getByRole('button',{name:'查询当天可见证据'}).click();
    await page.getByText('选定日期尚无可用季度持仓证据。',{exact:true}).waitFor();
    assert.equal(await page.getByRole('combobox',{name:'选择 ETF',exact:true}).count(),0);
    assert.deepEqual(errors,[]);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.ok((await page.request.get(new URL('/api/v8/backtest/options',base).href,{timeout:90000})).ok());
    console.log(`${width}px · 12 只基金、同期指数对照、重复敞口、自定义 Agent 参数与历史限制通过`);
    await page.close();
  }
} finally {
  await browser.close();
}
