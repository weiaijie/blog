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
    assert.equal(await choices.locator('option').count(),4);
    await panel.getByText('仍待准入 4 只',{exact:false}).waitFor();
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
    assert.deepEqual(errors,[]);
    console.log(`${width}px · 四组同窗摘要、最差窗口双曲线、Agent 链接与短债两年证据不足通过`);
    await page.close();
  }
} finally {
  await browser.close();
}
