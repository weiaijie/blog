import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {join} from 'node:path';

const [base,mode,fixtureDir]=process.argv.slice(2);
if (!base || !['--live','--fixture'].includes(mode) || (mode==='--fixture' && !fixtureDir)) {
  throw Error('Usage: node frontend/tests/etf_expansion_pilot_pairs_checks.mjs <base> --live | --fixture <Agent capture directory>');
}
const origin=new URL(base);
const fixture=mode==='--fixture';
if (fixture && !['127.0.0.1','localhost','[::1]'].includes(origin.hostname)) throw Error('Fixture mode requires localhost.');
const scope='/api/v1/research/etf-expansion';
const endpoint=scope+'/pilot-pairs';
const windowEndpoint=scope+'/pilot-pair-window';
const names={csi_500:'中证500',csi_1000:'中证1000',sse_dividend:'上证红利',short_government:'1–3 年国债'};
const archive=JSON.parse(await readFile(new URL('../../reports/2026-12-12-pilot-dec11-pairs/results.json',import.meta.url),'utf8'));
const fixtureReport=fixture?JSON.parse(await readFile(join(fixtureDir,'report.json'),'utf8')):null;
const nf=new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2,signDisplay:'exceptZero'});
const money=new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const percent=new Intl.NumberFormat('zh-CN',{style:'percent',minimumFractionDigits:2,maximumFractionDigits:2});
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_PACKAGE??'playwright');
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
const clock=/^([\d-]+T[\d:]+)(?:\.(\d{1,6}))?(Z|[+-]\d\d:\d\d)$/;

function micros(value) {
  const parts=clock.exec(value);
  assert.ok(parts,'Expected a timestamp with an offset.');
  return BigInt(Date.parse(parts[1]+parts[3]))*1000n+BigInt((parts[2]??'').padEnd(6,'0'));
}
function previousTick(value) {
  const tick=micros(value)-1n;
  return new Date(Number(tick/1000n)).toISOString().slice(0,23)+String(tick%1000n).padStart(3,'0')+'Z';
}
function path(url) {
  return new URL(url,origin);
}
function metric(before,after) {
  return before+' → '+after+'（'+(after>before?'+':'')+String(after-before)+'）';
}
function recoveryText(summary) {
  return summary.recovery
    ? summary.recovery+(summary.trough_to_recovery_sessions===null?'':'（谷底后 '+summary.trough_to_recovery_sessions+' 日）')
    : '期末未恢复'+(summary.observed_since_trough_sessions===null?'':'（谷底后已观察 '+summary.observed_since_trough_sessions+' 日）');
}
async function get(page,url) {
  const result=await page.evaluate(async current=>{
    const response=await fetch(current);
    return {http:response.status,body:await response.json()};
  },url);
  assert.equal(result.http,200);
  return result.body;
}

try {
  for (const width of [1440,390,320]) {
    const page=await browser.newPage({viewport:{width,height:900},hasTouch:width<600,isMobile:width<600});
    page.setDefaultTimeout(12000);
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    if (fixture) {
      let unready=false;
      await page.route(url=>[endpoint,windowEndpoint].includes(url.pathname),async route=>{
        const url=new URL(route.request().url());
        const observedAt=url.searchParams.get('observedAt')??fixtureReport.observedAt;
        const asOf=url.searchParams.get('asOf')??fixtureReport.asOf;
        const {publishedAt,through}=fixtureReport;
        if (unready || micros(observedAt)<micros(publishedAt) || asOf<through) {
          return route.fulfill({json:{status:'not_yet_available',observedAt,asOf,through,publishedAt}});
        }
        if (url.pathname===endpoint) return route.fulfill({json:{...fixtureReport,observedAt,asOf}});
        const [name,years,kind]=['case','years','kind'].map(key=>url.searchParams.get(key));
        if (name==='short_government' && years==='2') {
          return route.fulfill({json:{status:'insufficient_mature_windows',observedAt,asOf,through,publishedAt}});
        }
        const stored=JSON.parse(await readFile(join(fixtureDir,[name,years,kind].join('-')+'.json'),'utf8'));
        await route.fulfill({json:{...stored,observedAt,asOf}});
      });
      page.forceEarly=()=>{unready=true;};
    }
    try {
      const received=page.waitForResponse(response=>new URL(response.url()).pathname===endpoint);
      await page.goto(path('/workbench/#/etf-expansion').href);
      const response=await received;
      assert.equal(response.status(),200);
      const data=await response.json();
      assert.equal(data.status,'verified');
      assert.equal(data.oldThrough,'2026-12-10');
      assert.equal(data.through,'2026-12-11');
      assert.deepEqual(data.pairs,archive.pairs);
      assert.deepEqual(data.scheduledPair,archive.scheduledPair);
      assert.ok(micros(data.noticeReviewedAt)<=micros(data.publishedAt));
      assert.ok(micros(data.publishedAt)<=micros(data.observedAt));
      assert.deepEqual([Number(data.settings.capitalCny),data.settings.feeScenario,data.settings.rebalance,Number(data.settings.annualTarget)],
        [100000,'base','monthly',.04]);
      const title='首批四只候选 · 12 月 11 日续接';
      const panel=page.getByRole('region',{name:title,exact:true});
      await page.getByRole('button',{name:'看首批候选续接',exact:true}).click();
      assert.ok(await panel.getByRole('heading',{name:title,exact:true}).evaluate(el=>el===document.activeElement));
      await panel.getByText(/新增\s+7\s+个到期配对/).waitFor();
      await panel.getByText(/100,000.00 元.*基准费用.*月度再平衡/).waitFor();
      await panel.getByText('核对原件与证据时点（北京时间）',{exact:true}).click();
      const dates=await panel.locator('.pilot-evidence time').evaluateAll(elements=>elements.map(el=>el.getAttribute('datetime')));
      assert.deepEqual(dates,[data.scheduledPair.close,data.scheduledPair.register,data.inputsAsOf,data.noticeReviewedAt,data.publishedAt]);
      for (const [label,key] of [['续接报告原件','reportPath'],['公告证据','noticeEvidencePath'],['复算验证','verificationPath']]) {
        const href=await panel.getByRole('link',{name:label+' ↗',exact:true}).getAttribute('href');
        assert.ok(href.endsWith(data[key]));
      }
      const agent=path(await panel.getByRole('link',{name:'Agent 首批候选续接 JSON ↗',exact:true}).getAttribute('href'));
      assert.equal(agent.pathname,endpoint);
      assert.equal(agent.searchParams.get('asOf'),data.asOf);
      assert.equal(micros(agent.searchParams.get('observedAt')),micros(data.observedAt));
      const pinned=await get(page,agent.pathname+agent.search);
      assert.deepEqual(pinned.pairs,data.pairs);
      let mature=0;
      for (const pair of data.pairs) {
        const name=names[pair.name];
        const card=panel.locator('.pilot-case').filter({has:page.locator('summary').filter({hasText:new RegExp('^'+name)})});
        await card.locator(':scope > summary').click();
        for (const years of [1,2]) {
          const period=card.getByRole('region',{name:name+'持有 '+years+' 年',exact:true});
          if (!pair.sides.candidate[years].after.count) {
            assert.deepEqual([pair.name,years],['short_government',2]);
            await period.getByRole('status').filter({hasText:'共同区间尚无满 2 年的窗口。'}).waitFor();
            assert.equal(await period.getByRole('button').count(),0);
            continue;
          }
          mature++;
          const table=period.getByRole('region',{name:name+' '+years+' 年续接前后统计',exact:true});
          for (const [rank,side] of ['candidate','reference'].entries()) {
            const {before,after}=pair.sides[side][years];
            assert.deepEqual(await table.locator('tbody tr').nth(rank).locator('td').allTextContents(),[
              ...['count','profitable','reached'].map(key=>metric(before[key],after[key])),
              money.format(after.worstPnl)+'（持平）',
            ]);
          }
        }
        await card.locator(':scope > summary').click();
      }
      assert.equal(mature,7);
      const tested=[];
      for (const [name,years,kind] of [['csi_500',2,'latest'],['csi_500',2,'worst'],['sse_dividend',1,'latest']]) {
        const caseText=names[name];
        const card=panel.locator('.pilot-case').filter({has:page.locator('summary').filter({hasText:new RegExp('^'+caseText)})});
        if (!await card.evaluate(el=>el.open)) await card.locator(':scope > summary').click();
        const period=card.getByRole('region',{name:caseText+'持有 '+years+' 年',exact:true});
        const kindText=kind==='latest'?'本次新增窗口':'候选最差窗口';
        const request=page.waitForResponse(response=>new URL(response.url()).pathname===windowEndpoint);
        await period.getByRole('button',{name:'查看'+kindText,exact:true}).click();
        const reply=await request;
        const body=await reply.json();
        assert.equal(reply.status(),200);
        assert.equal(body.status,'verified');
        assert.equal(body.kind,kind);
        const snapshot=data.pairs.find(pair=>pair.name===name).sides.candidate[years];
        const expected=kind==='latest'?snapshot.newWindows[0].outcome:snapshot.after.worstWindow;
        assert.deepEqual([body.start,body.end],[expected.start,expected.end]);
        const replay=period.getByRole('region',{name:kindText+' · '+body.start+' 至 '+body.end,exact:true});
        await replay.getByRole('img',{name:caseText+'与基准同窗净值和回撤',exact:true}).locator('canvas').first().waitFor();
        for (const side of ['candidate','reference']) {
          const label=side==='candidate'?'候选组合':'沪深300＋五年国债';
          const summary=body.summary[side];
          await replay.getByText(label+' · 盈亏 '+nf.format(Number(summary.pnl))+' 元 · 净年化 '+percent.format(Number(summary.annualized_return)),{exact:true}).waitFor();
          const finalEquity=Number(body.lines[side].at(-1).equity);
          await replay.getByText('期末权益 '+money.format(finalEquity)+' 元 · 最大回撤 '+percent.format(Number(summary.max_drawdown))+'。',{exact:true}).waitFor();
          await replay.getByText('前高 '+summary.peak+' · 谷底 '+summary.trough+' · '+recoveryText(summary)+'。',{exact:true}).waitFor();
          assert.equal(Math.round((finalEquity-Number(data.settings.capitalCny))*100),Math.round(Number(summary.pnl)*100));
          await replay.getByText(label+'模拟订单（'+body.orders[side].length+'）',{exact:true}).click();
          const orders=replay.getByRole('region',{name:label+'模拟订单',exact:true});
          assert.equal(await orders.locator('tbody tr').count(),body.orders[side].length);
        }
        const detail=path(await replay.getByRole('link',{name:'Agent 本窗 JSON ↗',exact:true}).getAttribute('href'));
        assert.deepEqual([detail.pathname,detail.searchParams.get('case'),detail.searchParams.get('years'),detail.searchParams.get('kind')],
          [windowEndpoint,name,String(years),kind]);
        assert.equal(micros(detail.searchParams.get('observedAt')),micros(agent.searchParams.get('observedAt')));
        assert.deepEqual((await get(page,detail.pathname+detail.search)).summary,body.summary);
        tested.push({name,years,kind,start:body.start,end:body.end,days:body.lines.candidate.length,
          orders:[body.orders.candidate.length,body.orders.reference.length]});
      }
      const earlyAt=previousTick(data.publishedAt);
      const earlyQuery='?'+new URLSearchParams({asOf:data.asOf,observedAt:earlyAt});
      const early=await get(page,endpoint+earlyQuery);
      assert.equal(early.status,'not_yet_available');
      assert.equal(Object.hasOwn(early,'pairs'),false);
      const earlyWindow=await get(page,windowEndpoint+earlyQuery+'&case=csi_500&years=2&kind=latest');
      assert.equal(earlyWindow.status,'not_yet_available');
      assert.equal(Object.hasOwn(earlyWindow,'lines'),false);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      if (!fixture) {
        const baseline=await get(page,scope+'/comparisons');
        assert.ok(baseline.comparisons.length>=7);
        const legacy=await get(page,scope+'/worst-window?case=csi_500&years=2&version=initial');
        const old=archive.pairs.find(pair=>pair.name==='csi_500').sides.candidate[2].before;
        assert.deepEqual([legacy.start,legacy.end],[old.worstStart,old.worstEnd]);
      } else if (width===320) {
        page.forceEarly();
        await page.reload();
        await panel.getByRole('status').getByText('该时点的续接结果尚未发布。',{exact:true}).waitFor();
        assert.equal(await panel.locator('.pilot-case').count(),0);
      }
      assert.deepEqual(errors,[]);
      console.log(JSON.stringify({checkedAt:new Date().toISOString(),mode:fixture?'isolated-archive':'production',
        browser:browser.version(),width,mature,earlyNoData:true,horizontalOverflow:false,tested}));
    } finally {
      await page.close();
    }
  }
} finally {
  await browser.close();
}
