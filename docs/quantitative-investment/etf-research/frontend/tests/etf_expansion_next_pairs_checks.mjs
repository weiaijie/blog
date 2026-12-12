import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {join} from 'node:path';

const [base,mode,fixtureDir]=process.argv.slice(2);
if (!base || !['--live','--fixture'].includes(mode) || (mode==='--fixture' && !fixtureDir)) {
  throw Error('Usage: node frontend/tests/etf_expansion_next_pairs_checks.mjs <base> --live | --fixture <Agent capture directory>');
}
const origin=new URL(base);
const fixture=mode==='--fixture';
if (fixture && !['127.0.0.1','localhost','[::1]'].includes(origin.hostname)) throw Error('Fixture mode requires localhost.');
const route='/workbench/#/etf-expansion';
const api='/api/v1/research/etf-expansion/';
const endpoint=api+'next-pairs';
const windowEndpoint=api+'next-pair-window';
const names={hang_seng_tech:'恒生科技',long_government:'30 年国债',gold:'黄金',nasdaq_100:'纳斯达克100'};
const benchmarks={domestic_stock:'沪深300＋五年国债',hong_kong_stock:'恒生指数＋五年国债',us_stock:'标普500＋五年国债'};
const title='次批候选 · 12 月 11 日续接';
const archive=JSON.parse(await readFile(new URL('../../reports/2026-12-12-next-cohort-dec11/results.json',import.meta.url),'utf8'));
const fixtureReport=fixture?JSON.parse(await readFile(join(fixtureDir,'report.json'),'utf8')):null;
const money=new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const count=new Intl.NumberFormat('zh-CN');
const pnl=new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2,signDisplay:'exceptZero'});
const percentage=new Intl.NumberFormat('zh-CN',{style:'percent',minimumFractionDigits:2,maximumFractionDigits:2});
const openingStudy=JSON.parse(await readFile(new URL('../../reports/2026-12-12-next-cohort-open-halts/results.json',import.meta.url),'utf8'));
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_PACKAGE??'playwright');
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
const stamp=/^([\d-]+T[\d:]+)(?:\.(\d{1,6}))?(Z|[+-]\d\d:\d\d)$/;

function micros(value) {
  const fields=stamp.exec(value);
  assert.ok(fields);
  return BigInt(Date.parse(fields[1]+fields[3]))*1000n+BigInt((fields[2]??'').padEnd(6,'0'));
}
function before(value) {
  const tick=micros(value)-1n;
  return new Date(Number(tick/1000n)).toISOString().slice(0,23)+String(tick%1000n).padStart(3,'0')+'Z';
}
function url(path) {
  return new URL(path,origin);
}
function metric(before,after) {
  return before+' → '+after+'（'+(after>before?'+':'')+String(after-before)+'）';
}
async function get(page,url) {
  const result=await page.evaluate(async endpoint=>{
    const response=await fetch(endpoint);
    return {status:response.status,body:await response.json()};
  },url);
  assert.equal(result.status,200);
  return result.body;
}

try {
  for (const width of [1440,390,320]) {
    const page=await browser.newPage({viewport:{width,height:950},hasTouch:width<600,isMobile:width<600});
    page.setDefaultTimeout(15000);
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    if (fixture) {
      await page.route(request=>[endpoint,windowEndpoint].includes(request.pathname),async route=>{
        const query=new URL(route.request().url()).searchParams;
        const {publishedAt,through}=fixtureReport;
        const observedAt=query.get('observedAt')??fixtureReport.observedAt;
        const asOf=query.get('asOf')??fixtureReport.asOf;
        if (asOf<'2026-12-12' || micros(observedAt)<micros(publishedAt)) {
          return route.fulfill({json:{status:'not_yet_available',asOf,observedAt,through,publishedAt:null}});
        }
        if (new URL(route.request().url()).pathname===endpoint) return route.fulfill({json:{...fixtureReport,asOf,observedAt}});
        const name=query.get('case');
        const years=query.get('years');
        if (name==='nasdaq_100' && years==='2') {
          return route.fulfill({json:{status:'insufficient_mature_windows',observedAt,asOf,through,publishedAt}});
        }
        const file=JSON.parse(await readFile(join(fixtureDir,name+'-'+years+'.json'),'utf8'));
        await route.fulfill({json:{...file,asOf,observedAt}});
      });
    }
    try {
      const summaryRequest=page.waitForResponse(response=>new URL(response.url()).pathname===endpoint);
      await page.goto(url(route).href);
      const res=await summaryRequest;
      assert.equal(res.status(),200);
      const data=await res.json();
      assert.equal(data.status,'verified');
      assert.deepEqual([data.priorThrough,data.through],['2026-12-10','2026-12-11']);
      assert.equal(data.nasdaq.fullHistory,'blocked');
      assert.equal(data.nasdaq.gapDate,'2025-04-07');
      assert.equal(data.nasdaq.preGapChanged,false);
      assert.deepEqual(data.scheduledPair,archive.scheduledPair);
      const archivedPairs=Object.fromEntries(archive.pairs.map(row=>[row.name,row]));
      const pairs=new Map(data.pairs.map(row=>[row.name,row]));
      if (data.nasdaq.postGapPair) pairs.set(data.nasdaq.postGapPair.name,data.nasdaq.postGapPair);
      assert.deepEqual(Object.fromEntries(pairs),archivedPairs);
      assert.ok(micros(data.noticeReviewedAt)<=micros(data.verificationFinishedAt));
      assert.ok(micros(data.verificationFinishedAt)<=micros(data.publishedAt));
      assert.deepEqual([Number(data.settings.capitalCny),data.settings.feeScenario,data.settings.rebalance,
        Number(data.settings.annualTarget)],[100000,'base','monthly',.04]);
      const panel=page.getByRole('region',{name:title,exact:true});
      await page.getByRole('button',{name:'看次批候选续接',exact:true}).click();
      assert.ok(await panel.getByRole('heading',{name:title,exact:true}).evaluate(el=>el===document.activeElement));
      await panel.getByText(/100,000.00 元.*基准费用.*月度再平衡/).waitFor();
      await panel.getByText('核对原件与证据时点（北京时间）',{exact:true}).click();
      const dates=await panel.locator('.pilot-evidence time').evaluateAll(elements=>elements.map(el=>el.getAttribute('datetime')));
      assert.deepEqual(dates,[data.scheduledPair.close,data.scheduledPair.register,data.inputsAsOf,
        data.noticeReviewedAt,data.verificationFinishedAt,data.publishedAt]);
      const gap=panel.getByRole('region',{name:'纳指100分段研究',exact:true});
      await gap.getByText('2025-04-07 的全日精确成交额待证，连续区间仍受阻。',{exact:true}).waitFor();
      if (data.nasdaq.preGap) await gap.getByText(/缺口前 2023-01-03 至 2025-04-03/).waitFor();
      const halt=panel.getByRole('region',{name:'纳指与标普的开盘临停对照',exact:true});
      assert.deepEqual(data.openingHaltStudy,openingStudy);
      await halt.getByText('10:30 实际可成交份额未知。',{exact:true}).waitFor();
      await halt.getByText('此处起点的一年、两年均尚未到期。',{exact:true}).waitFor();
      await halt.getByText('查看两种情景的权益差额和费用明细',{exact:true}).click();
      const haltTable=halt.getByRole('region',{name:'开盘临停逐项对账',exact:true});
      const haltOrders=[];
      for (const [index,side] of ['candidate','reference'].entries()) {
        const [row]=openingStudy.affected[side];
        const label=side==='candidate'?'纳指候选':'标普基准';
        const parts=row.componentsConditionalMinusActual;
        const summary=halt.getByText(row.start+' 起点 · '+label+'（'+row.symbol+'）开盘拦下 '+count.format(row.blockedRequested)+' 份。'+
          ' 现行规则的 '+openingStudy.through+' 收盘权益 '+money.format(Number(row.actualClose.equity))+' 元。'+
          ' 仅取消当日临停限制时，收盘权益变动 '+pnl.format(Number(row.conditionalMinusActualCny))+' 元。',{exact:true});
        await summary.waitFor();
        assert.deepEqual(await haltTable.locator('tbody tr').nth(index).locator('td').allTextContents(),[
          money.format(Number(row.actualClose.equity)),money.format(Number(row.conditionalClose.equity)),
          pnl.format(Number(parts.priceMoveCny)),money.format(Number(parts.slippageCostCny)),money.format(Number(parts.commissionCny)),
          pnl.format(Number(row.conditionalMinusActualCny)),
        ]);
        haltOrders.push({symbol:row.symbol,start:row.start,blocked:row.blockedRequested,deltaCny:row.conditionalMinusActualCny});
      }
      assert.ok((await halt.getByRole('link',{name:'开盘临停研究 ↗',exact:true}).getAttribute('href')).endsWith(data.openingHaltReportPath));

      const agent=url(await panel.getByRole('link',{name:'Agent 次批候选续接 JSON ↗',exact:true}).getAttribute('href'));
      assert.equal(agent.pathname,endpoint);
      assert.equal(agent.searchParams.get('asOf'),data.asOf);
      assert.equal(micros(agent.searchParams.get('observedAt')),micros(data.observedAt));
      assert.deepEqual((await get(page,agent.pathname+agent.search)).pairs,data.pairs);
      assert.equal(await halt.getByRole('link',{name:'Agent 开盘临停 JSON ↗',exact:true}).getAttribute('href'),agent.pathname+agent.search);

      const replayed=[];
      let maturities=0;
      for (const pair of pairs.values()) {
        const name=names[pair.name];
        const benchmark=benchmarks[pair.benchmark];
        assert.ok(name && benchmark);
        const card=panel.locator('.pilot-case').filter({has:page.locator('summary').filter({hasText:new RegExp('^'+name)})});
        await card.locator(':scope > summary').click();
        for (const years of [1,2]) {
          const period=card.getByRole('region',{name:name+'持有 '+years+' 年',exact:true});
          const summary=pair.sides.candidate[years];
          if (!summary.after.count) {
            await period.getByRole('status').filter({hasText:'共同区间尚无满 '+years+' 年的窗口。'}).waitFor();
            assert.equal(await period.getByRole('button').count(),0);
            continue;
          }
          const table=period.getByRole('region',{name:name+' '+years+' 年续接前后统计',exact:true});
          for (const [index,id] of ['candidate','reference'].entries()) {
            const {before,after}=pair.sides[id][years];
            const worst=before.worstPnl===after.worstPnl ? money.format(after.worstPnl)+'（持平）'
              : money.format(before.worstPnl)+' → '+money.format(after.worstPnl);
            assert.deepEqual(await table.locator('tbody tr').nth(index).locator('td').allTextContents(),[
              ...['count','profitable','reached'].map(key=>metric(before[key],after[key])),worst,
            ]);
          }
          const button=period.getByRole('button',{name:'查看本次新增窗口',exact:true});
          if (!summary.newWindows.length) {
            assert.equal(await button.count(),0);
            continue;
          }
          maturities+=summary.newWindows.length;
          const request=page.waitForResponse(response=>new URL(response.url()).pathname===windowEndpoint);
          await button.click();
          const window=await request;
          assert.equal(window.status(),200);
          const body=await window.json();
          assert.equal(body.status,'verified');
          const archiveFile=new URL('../../reports/2026-12-12-next-cohort-dec11/replays/'+pair.name+'-'+years+'.json',import.meta.url);
          const original=JSON.parse(await readFile(archiveFile,'utf8'));
          for (const key of ['comparison','duration','start','end','lines','orders','summary']) {
            assert.deepEqual(body[key],original[key],pair.name+' '+years+' '+key);
          }
          const {start,end}=summary.newWindows[0].outcome;
          assert.deepEqual([body.start,body.end],[start,end]);
          const replay=period.getByRole('region',{name:'本次新增窗口 · '+start+' 至 '+end,exact:true});
          await replay.getByRole('img',{name:name+'与基准同窗净值和回撤',exact:true}).locator('canvas').first().waitFor();
          for (const [id,label] of [['candidate','候选组合'],['reference',benchmark]]) {
            const stats=body.summary[id];
            assert.equal(body.lines[id].at(-1).equity,stats.ending_equity);
            await replay.getByText(label+' · 盈亏 '+pnl.format(Number(stats.pnl))+' 元 · 净年化 '+percentage.format(Number(stats.annualized_return)),{exact:true}).waitFor();
            await replay.getByText(new RegExp('最大回撤 '+percentage.format(Number(stats.max_drawdown)).replace('.','\\.'))).waitFor();
            await replay.getByText(label+'模拟订单（'+body.orders[id].length+'）',{exact:true}).click();
            assert.equal(await replay.getByRole('region',{name:label+'模拟订单',exact:true}).locator('tbody tr').count(),body.orders[id].length);
          }
          const detail=url(await replay.getByRole('link',{name:'Agent 本窗 JSON ↗',exact:true}).getAttribute('href'));
          assert.equal(detail.pathname,windowEndpoint);
          assert.equal(detail.searchParams.get('case'),pair.name);
          assert.equal(detail.searchParams.get('years'),String(years));
          assert.equal(detail.searchParams.get('kind'),null);
          assert.equal(micros(detail.searchParams.get('observedAt')),micros(data.observedAt));
          replayed.push({case:pair.name,years,start,end,days:body.lines.candidate.length,
            endingEquityCny:[body.summary.candidate.ending_equity,body.summary.reference.ending_equity],
            orders:[body.orders.candidate.length,body.orders.reference.length]});
        }
        await card.locator(':scope > summary').click();
      }
      assert.equal(maturities,7);
      assert.equal(replayed.length,maturities);
      for (const [asOf,observedAt] of [['2026-12-11',data.publishedAt],[data.asOf,before(data.publishedAt)]]) {
        const query={asOf,observedAt};
        const early=await get(page,endpoint+'?'+new URLSearchParams(query));
        const window=await get(page,windowEndpoint+'?'+new URLSearchParams({...query,case:'gold',years:'1'}));
        assert.equal(early.status,'not_yet_available');
        assert.equal(window.status,'not_yet_available');
        assert.equal(Object.hasOwn(early,'pairs'),false);
        assert.equal(Object.hasOwn(window,'lines'),false);
      }
      const nasdaqTwo=await get(page,windowEndpoint+'?'+new URLSearchParams({case:'nasdaq_100',years:'2'}));
      assert.equal(nasdaqTwo.status,'insufficient_mature_windows');
      assert.equal(Object.hasOwn(nasdaqTwo,'lines'),false);
      assert.deepEqual(errors,[]);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      console.log(JSON.stringify({checkedAt:new Date().toISOString(),mode:fixture?'isolated-archive':'production',
        browser:browser.version(),width,maturities,replayed,haltOrders,earlierGatesClosed:true,nasdaqTwoMature:false,viewportOverflow:false}));
    } finally {
      await page.close();
    }
  }
} finally {
  await browser.close();
}

