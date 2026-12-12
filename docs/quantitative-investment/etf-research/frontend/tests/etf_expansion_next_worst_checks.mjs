import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {join} from 'node:path';

const [base,mode,output]=process.argv.slice(2);
if (!base || !['--ubuntu-preview','--live'].includes(mode)) {
  throw Error('Usage: node etf_expansion_next_worst_checks.mjs <base> --ubuntu-preview|--live [existing screenshot directory]');
}
const origin=new URL(base);
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_PACKAGE??'playwright');
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
const api='/api/v1/research/etf-expansion/';
const summary=api+'next-pairs', worst=api+'next-worst', detail=api+'next-worst-window';
const route=new URL('/workbench/#/etf-expansion',origin).href;
const names={hang_seng_tech:'恒生科技',long_government:'30 年国债',gold:'黄金',nasdaq_100:'纳斯达克100'};
const index=JSON.parse(await readFile(new URL('../../reports/2026-12-12-next-cohort-worst/index.json',import.meta.url)));
const cash=new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const percent=new Intl.NumberFormat('zh-CN',{style:'percent',maximumFractionDigits:2,minimumFractionDigits:2});
const panelName='次批候选 · 12 月 11 日续接';

function previousMicrosecond(timestamp) {
  const [,second,fraction='',zone]=timestamp.match(/^(.*T\d\d:\d\d:\d\d)(?:\.(\d{1,6}))?(Z|[+-]\d\d:\d\d)$/);
  const micros=BigInt(Date.parse(second+zone))*1000n+BigInt(fraction.padEnd(6,'0'))-1n;
  return new Date(Number(micros/1000n)).toISOString().slice(0,23)+String(micros%1000n).padStart(3,'0')+'Z';
}

const query=(path,params)=>new URL(path+'?'+new URLSearchParams(params),origin).href;

async function get(page,path,params) {
  const res=await page.request.get(query(path,params));
  assert.equal(res.status(),200);
  return res.json();
}

async function testHistoricalGate(publishedAt) {
  const page=await browser.newPage();
  try {
    const observedAt=previousMicrosecond(publishedAt);
    const asOf=publishedAt.slice(0,10);
    for (const path of [worst,detail]) {
      const early=await get(page,path,{asOf,observedAt,...(path===detail?{case:'gold',years:1}:{})});
      assert.equal(early.status,'not_yet_available');
      assert.ok(!('windows' in early) && !('lines' in early));
    }
    // Replay the historical clock through the real API while rendering today's client.
    await page.route(url=>url.pathname===summary,async request=>{
      const response=await request.fetch({url:query(summary,{asOf,observedAt})});
      assert.equal((await response.json()).status,'verified');
      await request.fulfill({response});
    });
    await page.goto(route);
    const panel=page.getByRole('region',{name:panelName,exact:true});
    await panel.getByText('该时点的次批最差窗口尚未发布。',{exact:true}).waitFor();
    const card=panel.locator('.pilot-case').first();
    await card.locator(':scope > summary').click();
    await card.getByRole('button',{name:'查看本次新增窗口',exact:true}).first().waitFor();
    assert.equal(await card.getByRole('button',{name:'查看候选最差窗口',exact:true}).count(),0);
  } finally { await page.close(); }
}

try {
  let publishedAt;
  for (const width of [1440,390,320]) {
    const page=await browser.newPage({viewport:{width,height:950},hasTouch:width<600,isMobile:width<600});
    page.setDefaultTimeout(20000);
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    try {
      const loaded=page.waitForResponse(res=>new URL(res.url()).pathname===summary);
      const gated=page.waitForResponse(res=>new URL(res.url()).pathname===worst);
      await page.goto(route);
      const pairReport=await (await loaded).json(), worstReport=await (await gated).json();
      assert.equal(worstReport.status,'verified');
      assert.equal(worstReport.through,pairReport.through);
      assert.equal(worstReport.asOf,pairReport.asOf);
      assert.equal(worstReport.observedAt,pairReport.observedAt);
      assert.equal(worstReport.windowEndpoint,detail);
      assert.deepEqual(worstReport.windows,index.windows);
      publishedAt=worstReport.publishedAt;
      const clock={asOf:worstReport.asOf,observedAt:worstReport.observedAt};
      await page.getByRole('button',{name:'看次批候选续接',exact:true}).click();
      const panel=page.getByRole('region',{name:panelName,exact:true});
      const indexLink=panel.getByRole('link',{name:'Agent 最差窗口索引 ↗',exact:true});
      assert.equal(new URL(await indexLink.getAttribute('href'),origin).href,query(worst,clock));
      const replays=[];
      for (const pair of pairReport.pairs) {
        const name=names[pair.name];
        const card=panel.locator('.pilot-case').filter({has:page.locator('summary').filter({hasText:new RegExp('^'+name)})});
        await card.locator(':scope > summary').click();
        for (const years of [1,2]) {
          const period=card.getByRole('region',{name:name+'持有 '+years+' 年',exact:true});
          const item=index.windows[pair.name][years];
          if (item===null) {
            await period.getByText('共同区间尚无满 '+years+' 年的窗口。',{exact:true}).waitFor();
            assert.equal(await period.getByRole('button').count(),0);
            continue;
          }
          const {path,sha256,start,end}=item.worst;
          const bytes=await readFile(new URL('../../'+path,import.meta.url));
          assert.equal(createHash('sha256').update(bytes).digest('hex'),sha256);
          const archive=JSON.parse(bytes);
          const selected=page.waitForResponse(res=>new URL(res.url()).pathname===detail);
          const button=period.getByRole('button',{name:'查看候选最差窗口',exact:true});
          await button.click();
          const res=await selected, body=await res.json();
          assert.equal(res.status(),200);
          assert.equal(body.status,'verified');
          assert.equal(body.kind,'worst');
          assert.deepEqual([body.start,body.end],[start,end]);
          assert.equal(body.comparison,pair.name);
          assert.equal(Number(body.duration),years);
          const selection=pair.sides.candidate[years].after;
          assert.deepEqual([start,end],[selection.worstStart,selection.worstEnd]);
          assert.equal(Number(body.summary.candidate.pnl),Number(selection.worstPnl));
          assert.deepEqual(body.lines,archive.lines);
          assert.deepEqual(body.orders,archive.orders);
          const replay=period.getByRole('region',{name:'候选最差窗口 · '+start+' 至 '+end,exact:true});
          await replay.getByRole('img',{name:name+'与基准同窗净值和回撤',exact:true}).locator('canvas').first().waitFor();
          assert.equal(await button.getAttribute('aria-pressed'),'true');
          const link=replay.getByRole('link',{name:'Agent 本窗 JSON ↗',exact:true});
          assert.equal(new URL(await link.getAttribute('href'),origin).href,query(detail,{...clock,case:pair.name,years}));
          assert.deepEqual((await get(page,detail,{...clock,case:pair.name,years})),body);
          if (output && pair.name==='hang_seng_tech' && years===2 && width!==320) {
            await replay.evaluate(el=>el.scrollIntoView({block:'start',behavior:'instant'}));
            await page.screenshot({path:join(output,'browser-'+width+'.jpg'),type:'jpeg',quality:80});
          }
          for (const [i,side] of ['candidate','reference'].entries()) {
            for (const [key,value] of Object.entries(archive.summary[side])) assert.deepEqual(body.summary[side][key],value);
            const closing=Number(body.lines[side].at(-1).equity);
            await replay.getByText('期末权益 '+cash.format(closing)+' 元 · 最大回撤 '+percent.format(Number(body.summary[side].max_drawdown))+'。',{exact:true}).waitFor();
            const orders=replay.locator('.pilot-orders').nth(i);
            await orders.locator(':scope > summary').click();
            const display=await orders.locator('tbody tr').allTextContents();
            assert.equal(display.length,body.orders[side].length);
            for (const [j,order] of body.orders[side].entries()) {
              assert.ok(display[j].includes(order.day) && display[j].includes(order.symbol) && display[j].includes(order.requested+' / '+order.filled));
            }
          }
          replays.push({case:pair.name,years,start,end,closingObservations:2*body.lines.candidate.length,
            endingEquityCny: ['candidate','reference'].map(side=>body.lines[side].at(-1).equity),
            orders: ['candidate','reference'].map(side=>body.orders[side].length)});
        }
        await card.locator(':scope > summary').click();
      }
      assert.equal(replays.length,7);
      const nasdaq=await get(page,detail,{...clock,case:'nasdaq_100',years:2});
      assert.ok(nasdaq.status==='insufficient_mature_windows' && !('lines' in nasdaq));
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      assert.deepEqual(errors,[]);
      console.log(JSON.stringify({mode:mode.slice(2),checkedAt:new Date().toISOString(),width,browser:browser.version(),publishedAt,
        replays,nasdaqTwoYears:'insufficient_mature_windows',viewportOverflow:false}));
    } finally { await page.close(); }
  }
  await testHistoricalGate(publishedAt);
  console.log(JSON.stringify({mode:mode.slice(2),checkedAt:new Date().toISOString(),historicalGate:'latest_visible_worst_hidden_one_microsecond_before'}));
} finally { await browser.close(); }
