import assert from 'node:assert/strict';
import {createRequire} from 'node:module';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [mode,base] = process.argv.slice(2);
if (!['fixture','live'].includes(mode) || !base) {
  throw Error('Usage: node tests/etf_expansion_cross_border_timing_checks.mjs <fixture|live> <workbench-base>');
}
if (mode === 'fixture' && !['127.0.0.1','localhost','[::1]'].includes(new URL(base).hostname)) {
  throw Error('Cross-border fixtures require an isolated local workbench.');
}

const endpoint = new URL('/api/v1/research/etf-expansion/cross-border-timing',base).href;
const github = 'https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/';
const newer = '2026-12-11';
const older = '2026-12-10';
const sourcePath = 'reports/example/README.md';
const fund = (tradingDay,code,name,closeCny,metrics = {}) => ({
  code, name, tradingDay, localCloseAt:tradingDay + 'T15:00:00+08:00', closeCny, sourcePath,
  sameValuationNav:null, navKnownAtClose:null, closingNavPremiumPct:null,
  creationBasket:null, dayIopv:null, minuteIopv:null, ...metrics,
});
const fx = (day,currency,cnyPerUnit,time,kind) => ({
  day, currency, cnyPerUnit, kind,
  referenceAt:day + 'T' + time + ':00+08:00', observedAt:'2026-12-11T20:00:00+08:00',
});
const fixture = {
  asOf:'2026-12-11T21:00:00+08:00',
  rows:[
    fund(newer,'159920','恒生指数 ETF','1.305',{
      sameValuationNav:{valueCny:'1.3127',observedAt:'2026-12-11T20:00:00+08:00',gapPct:'-0.586577',
        independentMatch:true,sourcePath,previousEmptyAt:'2026-12-11T19:00:00+08:00'},
      dayIopv:{valueCny:'1.3063',gapPct:'-0.099518',disseminatedAt:null},
      minuteIopv:{valueCny:'1.306',gapPct:'-0.076570',minuteLabel:'15:00',disseminatedAt:null},
    }),
    fund(newer,'513180','恒生科技 ETF','0.443',{
      sameValuationNav:{valueCny:'0.4454',observedAt:'2026-12-11T20:10:00+08:00',gapPct:'-0.538842',independentMatch:false},
    }),
    fund(newer,'513100','纳斯达克100 ETF','1.740'),
    fund(newer,'513500','标普500 ETF','2.250'),
    fund(older,'159920','恒生指数 ETF','1.320'),
    fund(older,'513180','恒生科技 ETF','0.445'),
    fund(older,'513100','纳斯达克100 ETF','1.740'),
    fund(older,'513500','标普500 ETF','2.250',{
      sameValuationNav:{valueCny:'2.2338',observedAt:'2026-12-11T17:00:00+08:00',gapPct:'0.725222'},
      creationBasket:{navCny:'2.2175',valuationDay:'2026-12-09',gapPct:'1.465614',
        lastModifiedAt:'2026-12-10T08:00:00+08:00'},
    }),
  ],
  fxRows:[
    fx(newer,'USD','6.7088','09:15','central_parity'),
    fx(newer,'HKD','0.85652','15:00','domestic_reference'),
    fx(older,'USD','6.6708','15:00','domestic_reference'),
  ],
  sources:[
    {label:'跨境核验回执',path:sourcePath},
    {label:'无效来源',path:'reports/../private'},
  ],
};

const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:900}});
    if (mode === 'fixture') await page.route(endpoint,route => route.fulfill({json:fixture}));
    const responseTask = page.waitForResponse(endpoint);
    await page.goto(new URL('#/etf-expansion',base).href);
    const response = await responseTask;
    assert.ok(response.ok());
    const payload = await response.json();
    const find = (day,code) => payload.rows.find(row => row.tradingDay === day && row.code === code);
    assert.equal(payload.rows.filter(row => [older,newer].includes(row.tradingDay)).length,8);
    assert.equal(find(newer,'159920').minuteIopv.valueCny,'1.306');
    assert.equal(find(newer,'159920').minuteIopv.disseminatedAt,null);
    assert.equal(find(newer,'513180').minuteIopv,null);
    assert.equal(find(newer,'513100').sameValuationNav,null);
    assert.equal(find(older,'513500').sameValuationNav.valueCny,'2.2338');

    const panel = page.getByRole('region',{name:'跨境净值与折溢价',exact:true});
    const selectedDay = panel.getByRole('combobox',{name:'境内交易日'});
    await selectedDay.waitFor();
    await selectedDay.selectOption(newer);
    assert.equal(await panel.locator('summary').count(),4);
    const link = panel.getByRole('link',{name:/Agent 跨境时点 JSON/});
    assert.equal(new URL(await link.getAttribute('href'),base).href,endpoint);

    const card = code => panel.locator('details').filter({has:page.locator('summary').getByText(code,{exact:true})});
    const metric = (fundCard,label) => fundCard.locator('dl > div')
      .filter({has:page.getByText(label,{exact:true})});
    const hangSeng = card('159920');
    await hangSeng.locator('summary').press('Enter');
    await hangSeng.locator('summary').getByText('15:00 已公开正式净值未知',{exact:true}).waitFor();
    await metric(hangSeng,'15:00 已公开正式净值').getByText('未知',{exact:true}).waitFor();
    await metric(hangSeng,'同估值日正式净值').getByText('1.3127 元',{exact:true}).waitFor();
    await metric(hangSeng,'日线 IOPV').getByText('1.3063 元',{exact:true}).waitFor();
    const minute = metric(hangSeng,'分钟 IOPV');
    await minute.getByText('1.306 元',{exact:true}).waitFor();
    await minute.getByText('价差 -0.076570%',{exact:true}).waitFor();
    await minute.getByText('播发秒数未知',{exact:true}).waitFor();
    const fundReport = hangSeng.getByRole('link',{name:/查看基金核验报告/});
    assert.equal(await fundReport.getAttribute('href'),github + find(newer,'159920').sourcePath);
    const tech = card('513180');
    await tech.locator('summary').click();
    await metric(tech,'分钟 IOPV').getByText('未知',{exact:true}).waitFor();
    await panel.getByText(/北京时间次日 05:00/).waitFor();
    const fxForDay = day => payload.fxRows.filter(row => row.day === day).length;
    assert.equal(await panel.locator('.timing-fx li').count(),fxForDay(newer));
    await panel.getByText(/参考时点/).first().waitFor();
    if (mode === 'fixture') {
      await hangSeng.getByText('独立来源一致',{exact:true}).waitFor();
      await tech.getByText('官方单源',{exact:true}).waitFor();
      await hangSeng.getByText(/上次查询暂无此净值/).waitFor();
      assert.equal(await hangSeng.getByRole('link',{name:/净值核验来源/}).getAttribute('href'),github+sourcePath);
      assert.equal(await panel.getByRole('link',{name:/无效来源/}).count(),0);
    }

    await selectedDay.selectOption(older);
    assert.equal(await panel.locator('summary').count(),4);
    assert.equal(await panel.locator('details[open]').count(),0);
    const sp500 = card('513500');
    await sp500.locator('summary').click();
    await metric(sp500,'同估值日正式净值').getByText('2.2338 元',{exact:true}).waitFor();
    assert.equal(await panel.locator('.timing-fx li').count(),fxForDay(older));
    assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1),'panel overflow');
    const documentWidth = await page.evaluate(() => document.documentElement.scrollWidth);
    assert.ok(documentWidth <= width + 1,'document overflow');
    if (width === 390 && process.env.ETF_TIMING_SCREENSHOT) {
      await panel.screenshot({path:process.env.ETF_TIMING_SCREENSHOT});
    }
    await page.close();
    console.log(JSON.stringify({mode,width,days:[older,newer],fundsPerDay:4,unknownsPreserved:true,
      minuteIopv:'1.306',minuteGapPct:'-0.076570',fxRows:[fxForDay(older),fxForDay(newer)],
      documentWidth,sourceLink:true,agentLink:true}));
  }
  if (mode === 'fixture') {
    const page = await browser.newPage();
    await page.route(endpoint,route => route.fulfill({json:{...fixture,rows:[]}}));
    await page.goto(new URL('#/etf-expansion',base).href);
    const panel = page.getByRole('region',{name:'跨境净值与折溢价',exact:true});
    await panel.getByText('此交易日的基金收盘证据尚未就绪。',{exact:true}).waitFor();
    await panel.getByText('1 USD = 6.7088 元',{exact:true}).waitFor();
    assert.equal(await panel.locator('summary').count(),0);
    await page.close();
    console.log(JSON.stringify({mode,fxBeforeQuotes:true}));
  }
} finally {
  await browser.close();
}
