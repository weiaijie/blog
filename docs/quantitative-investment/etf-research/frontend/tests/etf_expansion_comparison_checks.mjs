import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {join} from 'node:path';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [base,screenshots] = process.argv.slice(2);
if (!base) throw Error('Usage: node tests/etf_expansion_comparison_checks.mjs <workbench-base> [screenshots]');
if (screenshots) await mkdir(screenshots,{recursive:true});
const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});

try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:900}});
    const errors = [];
    page.on('pageerror',error=>errors.push(error.message));
    page.setDefaultTimeout(20000);
    await page.goto(new URL('/workbench/#/etf-expansion',base).href);
    const jump = page.getByRole('button',{name:'看候选回测对照'});
    await jump.click();
    const panel = page.getByRole('region',{name:'候选回测对照'});
    const heading = panel.getByRole('heading',{name:'候选回测对照'});
    assert.ok(await heading.evaluate(element=>document.activeElement===element));
    const choices = panel.getByRole('combobox',{name:'候选方案'});
    await choices.waitFor();
    assert.equal(await choices.locator('option').count(),7);
    await panel.getByText('仍待准入 1 只，纳斯达克100',{exact:false}).waitFor();
    const initial = await page.request.get(new URL('/api/v1/research/etf-expansion/comparisons?version=initial',base).href);
    assert.ok(initial.ok(),await initial.text());
    assert.equal((await initial.json()).comparisons.length,4);
    const table = panel.getByRole('region',{name:'持有期同起点回测指标'});
    await table.getByRole('cell',{name:'485',exact:true}).first().waitFor();
    assert.equal(await table.getByRole('cell',{name:'485',exact:true}).count(),2);

    const detailLink = await panel.getByRole('link',{name:/^Agent 同窗 JSON/}).getAttribute('href');
    assert.deepEqual(Object.fromEntries(new URL(detailLink,base).searchParams),{case:'csi_500',years:'1'});
    const agent = await page.request.get(new URL(detailLink,base).href);
    assert.ok(agent.ok(),await agent.text());
    const payload = await agent.json();
    await panel.getByRole('button',{name:'查看候选最差盈亏窗口'}).click();
    const worst = panel.getByRole('heading',{name:`最差盈亏同窗 · ${payload.start} 至 ${payload.end}`});
    await worst.waitFor();
    assert.equal(payload.lines.candidate.length,payload.lines.reference.length);
    const chart = panel.getByRole('img',{name:'同起点账户权益（元）与回撤（%）'});
    await chart.locator('canvas').first().waitFor();
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    if (screenshots) await panel.screenshot({path:join(screenshots,`comparison-${width}.png`)});

    await panel.getByRole('button',{name:'持有 2 年',exact:true}).click();
    await table.getByRole('cell',{name:'242',exact:true}).first().waitFor();
    assert.equal(await chart.count(),0);
    await choices.selectOption('short_government');
    await panel.getByText('共同区间中尚无满 2 年的同起点窗口',{exact:false}).waitFor();
    assert.equal(await panel.getByRole('link',{name:/^Agent 同窗 JSON/}).count(),0);
    assert.equal(await table.count(),0);
    await panel.getByRole('button',{name:'持有 1 年',exact:true}).click();
    await table.getByRole('cell',{name:'226',exact:true}).first().waitFor();
    for (const code of ['hang_seng_tech','long_government','gold']) {
      await choices.selectOption(code);
      await panel.getByRole('button',{name:'持有 2 年',exact:true}).click();
      const apiLink = await panel.getByRole('link',{name:/^Agent 同窗 JSON/}).getAttribute('href');
      assert.deepEqual(Object.fromEntries(new URL(apiLink,base).searchParams),{case:code,years:'2'});
      const sameWindow = await page.request.get(new URL(apiLink,base).href);
      assert.ok(sameWindow.ok(),await sameWindow.text());
      const paired = await sameWindow.json();
      await panel.getByRole('button',{name:'查看候选最差盈亏窗口'}).click();
      await panel.getByRole('heading',{name:`最差盈亏同窗 · ${paired.start} 至 ${paired.end}`}).waitFor();
      await chart.locator('canvas').first().waitFor();
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    }
    if (screenshots) await panel.screenshot({path:join(screenshots,`gold-two-years-${width}.png`)});
    assert.deepEqual(errors,[]);
    console.log(`${width}px · 七组同窗摘要、首批版本、三组新增最差窗口图、Agent 与短债两年样本门槛通过`);
    await page.close();
  }
} finally {
  await browser.close();
}
