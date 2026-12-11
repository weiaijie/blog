import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {join} from 'node:path';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [base,screenshots] = process.argv.slice(2);
if (!base) throw Error('Usage: node tests/etf_expansion_lookthrough_checks.mjs <workbench-base> [screenshots]');
if (screenshots) await mkdir(screenshots,{recursive:true});
const endpoint = '/api/v1/research/etf-expansion/lookthrough';
const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
const number = new Intl.NumberFormat('zh-CN',{style:'percent',minimumFractionDigits:2,maximumFractionDigits:2});
const percent = value=>number.format(Number(value));
const decode = text=>Object.fromEntries(text.split(',').map(pair=>pair.split(':')));

async function ok(response) {
  assert.equal(response.status(),200,await response.text());
  return response.json();
}

async function checkMarket(panel, portfolio, code, name, expected) {
  const table = panel.getByRole('region',{name:'直接股票上市市场'});
  const row = table.getByRole('rowheader',{name,exact:true}).locator('..');
  await row.waitFor();
  const proof = portfolio.stockMarkets[code];
  const values = [proof.directFraction,proof.namedFraction,proof.unnamedFraction].map(percent);
  if (expected) assert.deepEqual(values,expected);
  assert.deepEqual((await row.getByRole('cell').allTextContents()).slice(0,3),values);
}

async function checkAgent(page, panel, name, snapshot) {
  const link = panel.getByRole('link',{name:/^Agent 当前覆盖 JSON/});
  const url = new URL(await link.getAttribute('href'),base);
  assert.equal(url.pathname,endpoint);
  assert.equal(url.searchParams.get('asOf'),snapshot.asOf);
  assert.equal(url.searchParams.get('observedAt'),snapshot.observedAt);
  const result = await ok(await page.request.get(url.href));
  assert.deepEqual(result.portfolios.requested,snapshot.portfolios[name]);
}

try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:900}});
    const errors = [];
    page.on('pageerror',error=>errors.push(error.message));
    page.setDefaultTimeout(25000);
    const initial = page.waitForResponse(response=>new URL(response.url()).pathname===endpoint);
    await page.goto(new URL('/workbench/#/etf-expansion',base).href);
    const archived = await ok(await initial);
    assert.equal(archived.status,'verified');
    assert.equal(archived.periodEnd,'2026-09-30');
    const us = archived.portfolios.us_equity;
    const hk = archived.portfolios.hk_equity;
    await page.getByRole('button',{name:'组合穿透',exact:true}).click();
    const panel = page.getByRole('region',{name:'组合穿透'});
    await panel.getByText('市场与行业敞口',{exact:true}).click();
    await checkMarket(panel,us,'US','美国',['46.62%','21.01%','25.61%']);
    await checkAgent(page,panel,'us_equity',archived);
    const sectors = panel.getByRole('region',{name:'组合行业的逐基金贡献'});
    const it = sectors.getByRole('rowheader',{name:'按披露行业名称对齐 · 信息技术',exact:true}).locator('..');
    await it.waitFor();
    assert.deepEqual((await it.getByRole('cell').allTextContents()).slice(0,2),['23.13%','49.62%']);
    assert.deepEqual(us.industries['按披露行业名称对齐:信息技术'].fundClassifications,
      {'513500':'彭博提供的国际通用行业分类标准','513100':'GICS'});
    await panel.getByText(/513500.*彭博提供的国际通用行业分类标准/).waitFor();
    await panel.getByText(/513100.*GICS/).waitFor();
    await panel.getByText(/已确认重复 9 家公司/).waitFor();
    await panel.getByText(/全量重复敞口 未知/).waitFor();
    await panel.getByRole('button',{name:/Alphabet/}).click();
    const entity = us.repeatedEntities.items.find(row=>row.id==='US:Alphabet');
    assert.ok(entity);
    await panel.getByText('参与基金中较小贡献 '+percent(entity.matchedLowerFraction),{exact:true}).waitFor();
    assert.equal(await panel.getByText('证券代码 GOOGL、GOOG',{exact:true}).count(),2);

    const sample = panel.getByRole('combobox',{name:'选择组合'});
    await sample.selectOption('hk_equity');
    await checkMarket(panel,hk,'HK','中国香港',['47.19%','29.08%','18.11%']);
    await checkAgent(page,panel,'hk_equity',archived);
    await panel.getByText(/已确认重复 3 家公司/).waitFor();
    await panel.getByText('组合净值覆盖明细',{exact:true}).click();
    const assets = panel.getByRole('region',{name:'组合净值的资产与负债'});
    for (const [name,key] of [['基金转投','fundInvestment'],['银行存款与结算备付金','bankAndSettlement'],
      ['负债扣减','lessLiabilities'],['主要资产中未逐只列出的证券','otherSecuritiesInMainSleeve']]) {
      const row = assets.getByRole('rowheader',{name,exact:true}).locator('..');
      const value = hk.assetCoverage[key].portfolioFraction;
      assert.equal(await row.getByRole('cell').first().innerText(),percent(value));
    }
    assert.ok(Number(hk.assetCoverage.fundInvestment.portfolioFraction)>0);
    assert.ok(Number(hk.assetCoverage.lessLiabilities.portfolioFraction)<0);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    if (screenshots) {
      await page.mouse.move(1,1);
      await panel.screenshot({path:join(screenshots,`lookthrough-${width}.png`),style:'.skip:not(:focus) {visibility:hidden}'});
    }

    const editor = page.getByRole('region',{name:'自定义配比'});
    for (const [n,code,value] of [[1,'510500','25'],[2,'513100','25'],[3,'511010','50']]) {
      const group = editor.getByRole('group',{name:'基金 '+n,exact:true});
      await group.getByRole('combobox').selectOption(code);
      await group.getByRole('textbox',{name:'权重（%）'}).fill(value);
    }
    const custom = page.waitForResponse(response=>{
      const url = new URL(response.url());
      return url.pathname===endpoint && url.searchParams.has('weights');
    });
    await editor.getByRole('button',{name:'计算组合敞口'}).click();
    const response = await custom;
    assert.deepEqual(decode(new URL(response.url()).searchParams.get('weights')),
      {'510500':'0.25','513100':'0.25','511010':'0.5'});
    const calculated = await ok(response);
    await checkAgent(page,panel,'requested',calculated);
    assert.deepEqual(Object.keys(calculated.portfolios.requested.stockMarkets).sort(),['CN','US']);
    await checkMarket(panel,calculated.portfolios.requested,'CN','境内');
    await checkMarket(panel,calculated.portfolios.requested,'US','美国');
    assert.deepEqual(new Set(Object.values(calculated.portfolios.requested.industries).map(row=>row.classification)),
      new Set(['GICS','证监会行业']));
    await panel.getByRole('link',{name:/^Agent 当前组合 JSON/}).waitFor();

    await page.getByLabel('历史查询日').fill('2026-12-10');
    await page.getByRole('button',{name:'查询当天可见证据'}).click();
    await page.getByText(/查询日 2026-12-10。本期基金持仓从/).waitFor();
    await panel.getByText('市场与行业敞口',{exact:true}).click();
    await panel.getByText('截至查询日，尚无已核验的组合净值覆盖。',{exact:true}).waitFor();
    assert.equal(await panel.getByRole('link',{name:/^Agent 当前覆盖 JSON/}).count(),0);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.deepEqual(errors,[]);
    console.log(`${width}px · 美股港股市场、行业与匿名证券、基金转投和负债、重复公司、自定义及 Agent 时点与历史门槛通过`);
    await page.close();
  }
} finally {
  await browser.close();
}
