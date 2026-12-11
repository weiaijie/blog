import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';

const [base,mode,fixturePath]=process.argv.slice(2);
if (!base || (mode && mode!=='--fixture')) {
  throw Error('Usage: node frontend/tests/etf_expansion_pilot_execution_checks.mjs <workbench-base> [--fixture [Agent response]]');
}
const fixture=mode==='--fixture';
if (fixture && !['127.0.0.1','localhost','[::1]'].includes(new URL(base).hostname)) {
  throw Error('Pilot execution fixtures require an isolated workbench.');
}
const root='/api/v1/research/etf-expansion';
const endpoint=root+'/pilot-execution';
const readArchive=path=>readFile(new URL('../../reports/'+path,import.meta.url),'utf8').then(JSON.parse);
const official=await readArchive('2026-12-12-expansion-pilot-execution-controls/evidence.json');
const comparisons=await readArchive('2026-12-11-expansion-next-pairs/comparisons.json');
const funds={
  '510500':{name:'中证500',pairId:'csi_500'},'512100':{name:'中证1000',pairId:'csi_1000'},
  '510880':{name:'上证红利',pairId:'sse_dividend'},'511160':{name:'短期国债',pairId:'short_government'},
};
const sampleFor=code=>official.funds[code].l1Sample;
const sampleSource=official.snapshot.source.url;
const evidencePath='reports/2026-12-12-expansion-pilot-execution-controls/evidence.json';
const observedAt=official.checkedAt;
const reportDate='2026-12-10';
const stamp=/^([\d-]+T[\d:]+)(?:\.(\d{1,6}))?(Z|[+-]\d\d:\d\d)$/;
function micros(value) {
  const parts=stamp.exec(value);
  assert.ok(parts,'Expected an actual time with an offset.');
  return BigInt(Date.parse(parts[1]+parts[3]))*1000n+BigInt((parts[2]??'').padEnd(6,'0'));
}
function before(value) {
  const ts=micros(value)-1n;
  return new Date(Number(ts/1000n)).toISOString().slice(0,23)+String(ts%1000n).padStart(3,'0')+'Z';
}

const projection={status:'verified',observedAt,evidenceReadyAt:observedAt,researchThrough:reportDate,
  pilotSize:4,strictFullVerified:0,reportPath:evidencePath,candidates:Object.entries(funds).map(([code,info])=>{
    const source=official.funds[code];
    const {sourceFile,...maker}=source.historicalMakerNotice;
    const cohort=comparisons.comparisons.find(row=>row.name===info.pairId).periods.candidate;
    return {code,...info,historicalStatus:'admitted',windowCounts:{'1':cohort[1].count,'2':cohort[2].count},
      from:source.from,through:source.through,dailyVerified:source.dailyVerified,officialRegisterRows:source.officialRegisterRows,
      dailyTrackingVerified:true,independentIntradayVerified:false,actualExecutionVerified:false,
      barriers:['独立盘中停复牌证据缺失','指定模拟订单可成交份额缺证'],
      marketMaker:{...maker,url:official.marketMaking.sseMarketMakerNoticesAndCurrentRule[sourceFile].url},
      quoteSample:source.l1Sample?{...source.l1Sample,outsideResearchPeriod:true,sourceUrl:sampleSource}:null};
  })};
const positive=fixturePath?JSON.parse(await readFile(fixturePath,'utf8')):projection;
const number=new Intl.NumberFormat('zh-CN');
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_PACKAGE??'playwright');
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});

try {
  for (const width of [1440,390,320]) {
    const page=await browser.newPage({viewport:{width,height:900},hasTouch:width<600,isMobile:width<600});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    try {
      if (fixture) {
        await page.route(url=>url.pathname===root+'/comparisons',request=>request.fulfill({json:comparisons}));
        await page.route(url=>url.pathname===endpoint,request=>{
          const time=new URL(request.request().url()).searchParams.get('observedAt');
          const {evidenceReadyAt,researchThrough,pilotSize}=positive;
          return request.fulfill({json:time && micros(time)<micros(evidenceReadyAt)
            ? {status:'not_yet_available',observedAt:time,evidenceReadyAt,researchThrough,pilotSize,candidates:[],strictFullVerified:null} : positive});
        });
      }
      const request=page.waitForResponse(res=>new URL(res.url()).pathname===endpoint);
      await page.goto(new URL('/workbench/#/etf-expansion',base).href);
      const data=await (await request).json();
      assert.equal(data.status,'verified');
      assert.equal(data.researchThrough,reportDate);
      assert.equal(data.evidenceReadyAt,official.checkedAt);
      assert.deepEqual(data.candidates.map(row=>row.code).sort(),Object.keys(funds).sort());
      assert.equal(data.strictFullVerified,0);
      const panel=page.getByRole('region',{name:'首批候选的盘口与执行证据',exact:true});
      await panel.getByText('0/4 只',{exact:true}).waitFor();
      const agent=panel.getByRole('link',{name:'Agent 首批执行证据 JSON ↗',exact:true});
      const href=new URL(await agent.getAttribute('href'),base);
      assert.equal(href.pathname,endpoint);
      assert.equal(micros(href.searchParams.get('observedAt')),micros(data.observedAt));
      const pinned=await page.evaluate(async url=>(await fetch(url)).json(),href.pathname+href.search);
      assert.deepEqual(pinned.candidates,data.candidates);
      assert.equal(data.reportPath,evidencePath);
      assert.ok((await panel.getByRole('link',{name:'封存证据 JSON ↗',exact:true}).getAttribute('href')).endsWith(data.reportPath));

      let quotes=0;
      for (const row of data.candidates) {
        const card=panel.locator('details').filter({has:page.locator('summary').filter({hasText:row.code})});
        await card.locator('summary').click();
        const sample=sampleFor(row.code);
        const range=official.funds[row.code];
        const cohort=comparisons.comparisons.find(item=>item.name===funds[row.code].pairId).periods.candidate;
        assert.deepEqual(row.windowCounts,{'1':cohort[1].count,'2':cohort[2].count});
        const twoYears=row.windowCounts[2] ? '两年 '+row.windowCounts[2]+' 期' : '两年尚未到期';
        await card.getByText('一年 '+row.windowCounts[1]+' 期 · '+twoYears,{exact:true}).waitFor();
        await card.getByText('历史对照已准入',{exact:true}).waitFor();
        assert.equal(row.dailyVerified,range.dailyVerified);
        assert.deepEqual([row.from,row.through],[range.from,range.through]);
        await card.getByText(row.dailyVerified+' 个交易日 · '+row.from+' 至 '+row.through,{exact:true}).waitFor();
        assert.equal(row.officialRegisterRows,0);
        assert.equal(row.independentIntradayVerified,false);
        assert.equal(row.actualExecutionVerified,false);
        assert.equal(await card.getByText('未知',{exact:true}).count(),2);
        assert.deepEqual(await card.locator('.pilot-barriers li').allTextContents(),row.barriers);
        await card.getByText(new RegExp(row.marketMaker.maker+'.*'+row.marketMaker.effectiveDate)).waitFor();
        assert.equal(await card.getByRole('link',{name:'公告原文 ↗',exact:true}).getAttribute('href'),row.marketMaker.url);
        if (sample) {
          quotes++;
          assert.equal(row.quoteSample.exchangeStamp,sample.exchangeStamp);
          await card.getByText('该样本早于研究区间。',{exact:true}).waitFor();
          const table=card.getByRole('region',{name:row.code+' 历史盘口快照',exact:true});
          for (const [index,side] of ['Bid','Ask'].entries()) {
            assert.deepEqual(await table.locator('tbody tr').nth(index).locator('td').allTextContents(),[
              sample['best'+side].price,number.format(sample['best'+side].shares),
              number.format(sample['fiveLevel'+side+'Shares']),
            ]);
          }
        } else {
          assert.equal(row.quoteSample,null);
          await card.getByText('已核对的历史盘口样本中无该代码。',{exact:true}).waitFor();
        }
        if (row.code==='511160') {
          await card.getByRole('button',{name:'查看同起点对照',exact:true}).click();
          const target=page.getByRole('region',{name:'候选回测对照',exact:true});
          const selected=target.locator('select').first();
          await selected.waitFor();
          assert.equal(await selected.inputValue(),row.pairId);
        }
      }
      assert.equal(quotes,3);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));

      const earlyAt=before(data.evidenceReadyAt);
      const early=await page.evaluate(async url=>(await fetch(url)).json(),endpoint+'?'+new URLSearchParams({observedAt:earlyAt}));
      assert.equal(early.status,'not_yet_available');
      assert.equal(micros(early.observedAt),micros(earlyAt));
      assert.equal(early.researchThrough,reportDate);
      assert.equal(early.pilotSize,4);
      assert.equal(Object.hasOwn(early,'reportPath'),false);
      assert.deepEqual(early.candidates,[]);
      assert.equal(early.strictFullVerified,null);
      // Render the Agent's preceding-microsecond response without changing the session clock.
      await page.route(url=>url.pathname===endpoint,request=>request.fulfill({json:early}));
      await page.reload();
      await panel.getByRole('status').filter({hasText:'该时点的执行证据尚未就绪。'}).waitFor();
      assert.equal(await panel.locator('details').count(),0);
      assert.equal(await panel.getByRole('link',{name:'封存证据 JSON ↗',exact:true}).count(),0);
      assert.deepEqual(errors,[]);
      console.log(JSON.stringify({width,fixture,candidates:4,quotes,strictFullVerified:0,comparisonEntry:true,
        agentMatches:true,precedingMicrosecondHidden:true,noOverflow:true}));
    } finally {await page.close();}
  }
} finally {await browser.close();}
