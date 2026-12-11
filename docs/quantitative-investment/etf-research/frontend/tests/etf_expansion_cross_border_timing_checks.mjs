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
const change = (code,name,marketPriceChangeCny,marketReturnPct,marketFxCurrency,values={}) => ({
  code,name,firstTradingDay:older,lastTradingDay:newer,status:'missing_same_day_nav',
  marketPriceChangeCny,marketReturnPct,marketFxCurrency,marketFx1500ReturnPct:'0.094441',
  firstNavCny:null,lastNavCny:null,navDrivenChangeCny:null,premiumDrivenChangeCny:null,premiumChangePp:null,
  missingNavDates:[newer],firstNavObservedAt:null,lastNavObservedAt:null,reconciliationErrorCny:null,...values,
});
const completeChange = (firstNavCny,lastNavCny,navDrivenChangeCny,premiumDrivenChangeCny,premiumChangePp) => ({
  status:'available',firstNavCny,lastNavCny,navDrivenChangeCny,premiumDrivenChangeCny,premiumChangePp,
  missingNavDates:[],firstNavObservedAt:'2026-12-11T19:00:00+08:00',
  lastNavObservedAt:'2026-12-11T20:00:00+08:00',reconciliationErrorCny:'0.000000',
});
const fixture = {
  asOf:'2026-12-11T21:45:00+08:00',
  rows:[
    fund(newer,'159920','恒生指数 ETF','1.305',{
      sameValuationNav:{valueCny:'1.3127',observedAt:'2026-12-11T20:00:00+08:00',gapPct:'-0.586577',
        independentMatch:true,sourcePath,previousEmptyAt:'2026-12-11T19:00:00+08:00'},
      dayIopv:{valueCny:'1.3063',gapPct:'-0.099518',disseminatedAt:null},
      minuteIopv:{valueCny:'1.306',gapPct:'-0.076570',minuteLabel:'15:00',disseminatedAt:null},
    }),
    fund(newer,'513180','恒生科技 ETF','0.442',{
      sameValuationNav:{valueCny:'0.4454',observedAt:'2026-12-11T20:10:00+08:00',gapPct:'-0.763359',independentMatch:false},
    }),
    fund(newer,'513100','纳斯达克100 ETF','2.055'),
    fund(newer,'513500','标普500 ETF','2.528'),
    fund(older,'159920','恒生指数 ETF','1.320',{
      sameValuationNav:{valueCny:'1.3243',observedAt:'2026-12-11T17:00:00+08:00',gapPct:'-0.324700'},
    }),
    fund(older,'513180','恒生科技 ETF','0.444',{
      sameValuationNav:{valueCny:'0.4439',observedAt:'2026-12-11T17:00:00+08:00',gapPct:'0.022528'},
    }),
    fund(older,'513100','纳斯达克100 ETF','2.107',{
      sameValuationNav:{valueCny:'1.7352',observedAt:'2026-12-11T20:20:00+08:00',gapPct:'21.426925'},
    }),
    fund(older,'513500','标普500 ETF','2.546',{
      sameValuationNav:{valueCny:'2.2338',observedAt:'2026-12-11T17:00:00+08:00',gapPct:'13.976183',
        regulatoryCrossCheck:{valueCny:'2.2338',observedAt:'2026-12-11T21:35:00+08:00',sourcePath}},
      creationBasket:{navCny:'2.2175',valuationDay:'2026-12-09',gapPct:'1.465614',
        lastModifiedAt:'2026-12-10T08:00:00+08:00'},
    }),
  ],
  fxRows:[
    fx(newer,'USD','6.7088','09:15','central_parity'),
    fx(newer,'HKD','0.85652','15:00','domestic_reference'),
    fx(older,'USD','6.6708','15:00','domestic_reference'),
  ],
  changes:[
    change('159920','恒生指数 ETF','-0.015000','-1.136364','HKD',
      completeChange('1.3243','1.3127','-0.011547','-0.003453','-0.261877')),
    change('513100','纳斯达克100 ETF','-0.052000','-2.467964','USD',{firstNavCny:'1.7352'}),
    change('513180','恒生科技 ETF','-0.002000','-0.450450','HKD',
      completeChange('0.4439','0.4454','0.001494','-0.003494','-0.785887')),
    change('513500','标普500 ETF','-0.018000','-0.706991','USD',{firstNavCny:'2.2338'}),
  ],
  sources:[
    {label:'跨境核验回执',path:sourcePath},
    {label:'无效来源',path:'reports/../private'},
  ],
};
const signed=value=>(Number(value)>0?'+':'')+value;
const micro=value=>Math.round(Number(value)*1000000);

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
    const bridge = panel.getByRole('region',{name:'相邻两日收盘变化拆分',exact:true});
    await bridge.getByText(/2026-12-10 至 2026-12-11/).waitFor();
    await bridge.getByText(/基金实际估值汇率及取价时点仍未知/).waitFor();
    assert.equal(payload.changes.length,4);
    assert.equal(await bridge.locator('tbody tr').count(),4);
    const expected=[
      ['159920','-0.015000','-0.011547','-0.003453'],
      ['513180','-0.002000','0.001494','-0.003494'],
      ['513100','-0.052000',null,null],
      ['513500','-0.018000',null,null],
    ];
    for(const [code,price,nav,premium] of expected){
      const row=bridge.locator('tbody tr').filter({has:page.getByText(code,{exact:true})});
      const cells=row.getByRole('cell');
      const item=payload.changes.find(change=>change.code===code);
      assert.deepEqual([item.marketPriceChangeCny,item.navDrivenChangeCny,item.premiumDrivenChangeCny],[price,nav,premium]);
      await cells.nth(0).getByText(price,{exact:true}).waitFor();
      await cells.nth(0).getByText(signed(item.marketReturnPct)+'%',{exact:true}).waitFor();
      if(nav!==null){
        assert.equal(item.status,'available');
        assert.equal(micro(price)-micro(nav)-micro(premium),micro(item.reconciliationErrorCny));
        await cells.nth(1).getByText(signed(nav),{exact:true}).waitFor();
        await cells.nth(2).getByText(signed(premium),{exact:true}).waitFor();
        await cells.nth(2).getByText(signed(item.premiumChangePp)+' 个百分点',{exact:true}).waitFor();
        await cells.nth(2).getByText('加总差 0.000000',{exact:true}).waitFor();
      }else{
        assert.equal(item.status,'missing_same_day_nav');
        assert.deepEqual(item.missingNavDates,[newer]);
        await row.getByText('缺 12月11日净值',{exact:true}).waitFor();
        await cells.nth(1).getByText('未知',{exact:true}).waitFor();
        await cells.nth(2).getByText('未知',{exact:true}).waitFor();
      }
      await cells.nth(3).getByText(item.marketFxCurrency,{exact:true}).waitFor();
      if(item.marketFx1500ReturnPct!==null){
        await cells.nth(3).getByText(signed(item.marketFx1500ReturnPct)+'%',{exact:true}).waitFor();
      }
    }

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
    const sp500Nav = metric(sp500,'同估值日正式净值');
    await sp500Nav.getByText('2.2338 元',{exact:true}).waitFor();
    const regulatory = find(older,'513500').sameValuationNav.regulatoryCrossCheck;
    assert.equal(regulatory.valueCny,'2.2338');
    await sp500Nav.getByText(/证监会同估值日核对 2\.2338 元。.*项目实收/).waitFor();
    assert.equal(await sp500Nav.getByRole('link',{name:/查看监管来源/}).getAttribute('href'),github+regulatory.sourcePath);
    assert.equal(await bridge.locator('tbody tr').count(),4);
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
      documentWidth,sourceLink:true,agentLink:true,changes:4,navComponentsVerified:2,regulatoryNav:true}));
  }
  if (mode === 'fixture') {
    const page = await browser.newPage();
    await page.route(endpoint,route => route.fulfill({json:{...fixture,rows:[],changes:[]}}));
    await page.goto(new URL('#/etf-expansion',base).href);
    const panel = page.getByRole('region',{name:'跨境净值与折溢价',exact:true});
    await panel.getByText('此交易日的基金收盘证据尚未就绪。',{exact:true}).waitFor();
    await panel.getByText('1 USD = 6.7088 元',{exact:true}).waitFor();
    assert.equal(await panel.locator('summary').count(),0);
    assert.equal(await panel.getByRole('region',{name:'相邻两日收盘变化拆分',exact:true}).count(),0);
    await page.close();
    console.log(JSON.stringify({mode,fxBeforeQuotes:true}));
  }
} finally {
  await browser.close();
}
