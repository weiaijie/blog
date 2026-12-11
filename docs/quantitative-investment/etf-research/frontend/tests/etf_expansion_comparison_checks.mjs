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

    const commonUrl = new URL('/api/v1/research/etf-expansion/common-windows',base);
    const commonResponse = await page.request.get(commonUrl.href);
    assert.ok(commonResponse.ok(),await commonResponse.text());
    const {cohorts} = await commonResponse.json();
    const drawdownPanel = panel.getByRole('region',{name:'最深回撤回放'});
    for (const [years,code] of [[1,'csi_500'],[2,'hang_seng_tech']]) {
      await choices.selectOption(code);
      await panel.getByRole('button',{name:`持有 ${years} 年`,exact:true}).click();
      const cohort = cohorts[years];
      await drawdownPanel.getByText(`${cohort.comparisonCount} 组共享 ${cohort.windowCount} 个满 ${years} 年窗口。`,{exact:false}).waitFor();
      for (const [side,label] of [['candidate','候选组合'],['reference','原对照组']]) {
        const detailLink = drawdownPanel.getByRole('link',{name:new RegExp(`^Agent ${label}回撤 JSON`)});
        const url = new URL(await detailLink.getAttribute('href'),base);
        assert.equal(url.pathname,'/api/v1/research/etf-expansion/drawdown-window');
        assert.deepEqual(Object.fromEntries(url.searchParams),{case:code,years:String(years),side});
        const response = await page.request.get(url.href);
        assert.ok(response.ok(),await response.text());
        const data = await response.json();
        const deepest = cohort.comparisons[code][side].deepestWindow;
        assert.equal(data.side,side);
        assert.equal(data.commonCount,cohort.windowCount);
        assert.deepEqual([data.start,data.end],[deepest.start,deepest.end]);
        assert.deepEqual(data.lines.candidate.map(row=>row.date),data.lines.reference.map(row=>row.date));
        assert.deepEqual([data.summary[side].peak,data.summary[side].trough],[deepest.peak,deepest.trough]);
        await drawdownPanel.getByRole('button',{name:`查看${label}最深回撤`}).click();
        await panel.getByRole('heading',{name:`${label}最深回撤同窗 · ${deepest.start} 至 ${deepest.end}`}).waitFor();
        await chart.locator('canvas').first().waitFor();
        await panel.getByText('候选组合同窗最大回撤',{exact:false}).waitFor();
        await panel.getByText('原对照组同窗最大回撤',{exact:false}).waitFor();
        for (const [orderSide,orderLabel] of [['candidate','候选组合'],['reference','原对照组']]) {
          const orders = data.orders[orderSide];
          const toggle = panel.getByText(`${orderLabel}模拟订单 · ${orders.length} 条`,{exact:true});
          await toggle.click();
          if (orders.length) {
            const ledger = panel.getByRole('region',{name:`${orderLabel}模拟订单明细`,exact:true});
            await ledger.waitFor();
            assert.equal(await ledger.locator('tbody tr').count(),orders.length);
            await ledger.locator('tbody tr').first().getByRole('cell',{name:orders[0].symbol,exact:true}).waitFor();
          } else {
            await panel.getByText('该组合在本窗口没有模拟订单。',{exact:true}).first().waitFor();
          }
          assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
          await toggle.click();
        }
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      }
    }
    if (screenshots) {
      await page.mouse.move(1,1);
      await panel.screenshot({
        path:join(screenshots,`drawdown-${width}.png`),
        style:'.skip:not(:focus) {visibility:hidden}',
      });
    }

    await choices.selectOption('csi_500');
    await panel.getByRole('button',{name:'持有 2 年',exact:true}).click();
    await table.getByRole('cell',{name:'242',exact:true}).first().waitFor();
    assert.equal(await chart.count(),0);
    await choices.selectOption('short_government');
    await panel.getByText('共同区间中尚无满 2 年的同起点窗口',{exact:false}).waitFor();
    assert.equal(await panel.getByRole('link',{name:/^Agent 同窗 JSON/}).count(),0);
    assert.equal(await drawdownPanel.getByRole('link',{name:/回撤 JSON/}).count(),0);
    await drawdownPanel.getByText('该方案没有进入满 2 年的共同窗口。',{exact:true}).waitFor();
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
    console.log(`${width}px · 最差盈亏与双方最深回撤回放、Agent 和短债两年样本门槛通过`);
    await page.close();
  }
} finally {
  await browser.close();
}
