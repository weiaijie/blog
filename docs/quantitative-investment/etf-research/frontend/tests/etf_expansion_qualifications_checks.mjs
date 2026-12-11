import assert from 'node:assert/strict';
import {createRequire} from 'node:module';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [mode,base] = process.argv.slice(2);
if (!['fixture','live'].includes(mode) || !base) {
  throw Error('Usage: node tests/etf_expansion_qualifications_checks.mjs <fixture|live> <workbench-base>');
}
if (mode==='fixture' && !['127.0.0.1','localhost','[::1]'].includes(new URL(base).hostname)) {
  throw Error('Qualification fixtures require an isolated local workbench.');
}

const endpoint = new URL('/api/v1/research/etf-expansion/qualifications',base).href;
const root = 'https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/';
const counts = {baseline:4,admitted:7,blocked:1,unreviewed:0};
const trackingRelease = 'reports/2026-12-11-etf-tracking-daily/results.json';
const supplement = 'reports/2026-12-11-etf-tracking-supplement/';
const expectedTracking = {
  '510500':{benchmarkCode:'000905',annualizedError:'0.504578',display:'0.5046%'},
  '512100':{benchmarkCode:'000852',annualizedError:'0.480118',display:'0.4801%'},
  '510880':{benchmarkCode:'000015',annualizedError:'0.859177',display:'0.8592%'},
  '511160':{benchmarkCode:'931552',annualizedError:'0.088358',display:'0.0884%',source:supplement+'bonds/results.json'},
  '518880':{benchmarkCode:'Au99.99',annualizedError:'0.075919',display:'0.0759%',source:supplement+'gold/result.json'},
  '513100':{benchmarkCode:'XNDX',annualizedError:'0.150834',display:'0.1508%',source:supplement+'qdii/results.json'},
  '513180':{benchmarkCode:'HSTECH',annualizedError:'0.827491',display:'0.8275%',source:supplement+'hstech/results.json'},
};
const fixture = {
  scope:'historical_comparison', asOf:'2026-12-11', counts,
  rows:[
    ...[
      ['510300','沪深300'],['511010','5 年国债'],['513500','标普500'],['159920','恒生指数'],
    ].map(([code,name])=>({code,name,status:'baseline',gates:[],sources:[]})),
    ...[
      ['510500','中证500','csi_500'],['512100','中证1000','csi_1000'],['510880','上证红利','sse_dividend'],
      ['513180','恒生科技','hang_seng_tech'],['511160','短国债','short_government'],
      ['511130','30 年国债','long_government'],['518880','黄金','gold'],
    ].map(([code,name,pairId])=>({code,name,status:'admitted',pairId,from:'2024-03-28',
      through:'2026-12-10',gates:[{label:'行情',status:'verified'}],sources:[]})),
    {code:'513100',name:'纳斯达克100',status:'blocked',pairId:'nasdaq_100',
      note:'2025-04-07，交易所成交额相差 0.40 元。',
      gates:[{label:'量价一致',status:'blocked'},{label:'开盘停复牌',status:'unknown'}],
      sources:[{label:'历史核验报告',path:'reports/example/README.md'},
        {label:'无效路径',path:'reports/../README.md'}]},
  ],
};

const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:1000}});
    if (mode==='fixture') await page.route(endpoint,route=>route.fulfill({json:fixture}));
    const responsePromise = page.waitForResponse(endpoint);
    await page.goto(new URL('#/etf-expansion',base).href);
    const response = await responsePromise;
    assert.ok(response.ok());
    const payload = await response.json();
    assert.equal(payload.scope,'historical_comparison');
    assert.deepEqual(payload.counts,counts);
    assert.equal(payload.rows.length,12);
    const verifiedTracking = [];
    const unknownTracking = [];
    if (mode==='live') {
      const tracked = payload.rows.filter(row=>row.status!=='baseline');
      assert.equal(tracked.length,8);
      for (const row of tracked) {
        const gate = row.gates.find(item=>item.label==='跟踪表现');
        const expected = expectedTracking[row.code];
        assert.equal(gate.status,expected?'verified':'unknown');
        const audit = gate.evidence;
        assert.equal(audit.reportPeriodEnd,'2026-09-30');
        assert.equal(audit.measuredAnnualizedErrorPct,null);
        assert.equal(
          Math.round(Number(audit.fundReturnPct)*100)-Math.round(Number(audit.benchmarkReturnPct)*100),
          Math.round(Number(audit.gapPp)*100),
        );
        assert.match(audit.source,/^https:\/\/www\.sse\.com\.cn\//);
        assert.match(audit.sourceSha256,/^[a-f0-9]{64}$/);
        assert.ok(audit.page>0);
        const sample = audit.independentDailySample;
        if (expected) {
          assert.deepEqual([sample.anchor,sample.begin,sample.through],
            ['2025-12-31','2026-01-05','2026-06-30']);
          assert.deepEqual([sample.marks,sample.returns],[117,116]);
          assert.equal(sample.benchmarkCode,expected.benchmarkCode);
          assert.equal(sample.annualizedTrackingErrorPct,expected.annualizedError);
          assert.equal(sample.matchedInterimDisclosure,true);
          assert.equal(sample.dividends.length,expected.source?0:1);
          assert.match(sample.returnsSource.officialIndexSha256,/^[a-f0-9]{64}$/);
          assert.match(sample.returnsSource.officialNavSha256,/^[a-f0-9]{64}$/);
          assert.ok(row.sources.some(source=>source.path===(expected.source??trackingRelease)));
          verifiedTracking.push({code:row.code,annualizedTrackingErrorPct:sample.annualizedTrackingErrorPct,
            marks:sample.marks,returns:sample.returns});
        } else {
          assert.equal(sample,null);
          assert.equal(audit.independentDailyBlocker.annualizedTrackingErrorPct,null);
          unknownTracking.push(row.code);
        }
      }
      assert.equal(verifiedTracking.length,7);
      assert.deepEqual(unknownTracking,['511130']);
    }
    const panel = page.getByRole('region',{name:'候选回测准入',exact:true});
    await panel.getByText('7 只',{exact:true}).waitFor();
    assert.equal(await panel.locator('summary').count(),12);
    const link = panel.getByRole('link',{name:/Agent 准入 JSON/});
    assert.equal(new URL(await link.getAttribute('href'),base).href,endpoint);
    if (mode==='live') {
      for (const [code,expected] of Object.entries(expectedTracking)) {
        const trackingRow = panel.locator('li').filter({hasText:code});
        await trackingRow.locator('summary').click();
        const detail = trackingRow.locator('.qualification-gates > div').filter({hasText:'跟踪表现'});
        await detail.getByText(/2026 上半年按 116 个日收益复算/).waitFor();
        assert.ok((await detail.innerText()).includes('年化跟踪误差 '+expected.display));
        if (code==='510880') await detail.getByText(/2025 年报披露日跟踪误差 0\.059%/).waitFor();
        const evidence = trackingRow.getByRole('link',{name:/官方净值和基准的日频跟踪复算/});
        assert.equal(await evidence.getAttribute('href'),root+(expected.source??trackingRelease));
        await trackingRow.locator('summary').click();
      }
    }

    const blocked = payload.rows.find(row=>row.code==='513100');
    assert.equal(blocked.status,'blocked');
    const blockedRow = panel.locator('li').filter({hasText:'513100'});
    await blockedRow.locator('summary').press('Enter');
    await blockedRow.locator('[open]').waitFor();
    await blockedRow.getByText('候选受阻',{exact:true}).waitFor();
    assert.equal(await blockedRow.getByRole('button',{name:'查看同起点对照'}).count(),0);
    if (blocked.note) await blockedRow.getByText(blocked.note,{exact:true}).waitFor();
    if (mode==='fixture') {
      assert.equal(await blockedRow.getByRole('link',{name:/历史核验报告/}).getAttribute('href'),
        root+'reports/example/README.md');
      assert.equal(await blockedRow.getByRole('link',{name:/无效路径/}).count(),0);
      await blockedRow.getByText('未知',{exact:true}).waitFor();
    } else {
      const turnover = blocked.gates.find(gate=>gate.label==='日线与量额');
      const amounts = turnover.evidence.amountDiscrepancy;
      assert.equal(turnover.status,'blocked');
      assert.equal(amounts.day,'2025-04-07');
      assert.equal(amounts.code,'513100');
      assert.equal(Number(amounts.ssePublicAmountCny),474276266);
      assert.equal(Number(amounts.impliedAmountCny),474276266.4);
      assert.equal(Number(amounts.sseMinusImpliedCny),-0.4);
      assert.equal(amounts.authoritativeFinePrecisionAmountCny,null);
      await blockedRow.getByText(/2025-04-07.*0\.40 元/).first().waitFor();
      const reference = blocked.sources.find(source=>source.path.includes('513100-official-turnover-proof'));
      assert.equal(await blockedRow.getByRole('link',{name:reference.label+' ↗'}).getAttribute('href'),
        root+reference.path);
    }

    const eligible = payload.rows.find(row=>row.code==='511130');
    assert.equal(eligible.status,'admitted');
    const eligibleRow = panel.locator('li').filter({hasText:eligible.code});
    await eligibleRow.locator('summary').click();
    await eligibleRow.getByRole('button',{name:'查看同起点对照'}).click();
    const comparison = page.getByRole('region',{name:'候选回测对照',exact:true});
    const select = comparison.getByRole('combobox',{name:'候选方案'});
    await select.waitFor();
    assert.equal(await select.inputValue(),eligible.pairId);
    assert.ok(await comparison.getByRole('heading').first().evaluate(element=>document.activeElement===element));
    await comparison.getByRole('region',{name:'持有期同起点回测指标'}).waitFor();
    await select.selectOption('csi_500');
    await eligibleRow.getByRole('button',{name:'查看同起点对照'}).click();
    assert.equal(await select.inputValue(),eligible.pairId);
    if (mode==='live') {
      const short = payload.rows.find(row=>row.code==='511160');
      assert.equal(short.status,'admitted');
      assert.ok(short.windowCounts['1']>0);
      assert.equal(short.windowCounts['2'],0);
      const shortRow = panel.locator('li').filter({hasText:short.code});
      await shortRow.locator('summary').click();
      await shortRow.getByText(/两年窗口尚未到期/).waitFor();
      await shortRow.getByRole('button',{name:'查看同起点对照'}).click();
      assert.equal(await select.inputValue(),short.pairId);
      await comparison.getByRole('button',{name:'持有 2 年',exact:true}).click();
      await comparison.getByText(/尚无满 2 年的同起点窗口/).waitFor();
      assert.equal(await comparison.getByRole('link',{name:/^Agent 同窗 JSON/}).count(),0);
    }
    const pageOverflow = await page.evaluate(()=>document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(pageOverflow<=1, 'Document must not scroll horizontally at '+width+'px');
    console.log(JSON.stringify({mode,width,rows:payload.rows.length,counts,blocked:blocked.code,
      agent:true,comparison:eligible.pairId,keyboard:true,pageOverflow,verifiedTracking,unknownTracking}));
    await page.close();
  }

  if (mode==='fixture') {
    const page = await browser.newPage();
    let requests = 0;
    await page.route(endpoint,route=>{
      requests+=1;
      if (requests===1) return route.fulfill({status:503,json:{error:'候选准入核验暂不可用。'}});
      return route.fulfill({json:{scope:fixture.scope,asOf:fixture.asOf,rows:[],counts:{...counts,baseline:0,admitted:0,blocked:0}}});
    });
    await page.goto(new URL('#/etf-expansion',base).href);
    const panel = page.getByRole('region',{name:'候选回测准入',exact:true});
    await panel.getByRole('alert').getByText('候选准入核验暂不可用。').waitFor();
    await panel.getByRole('button',{name:'重试准入查询'}).click();
    await panel.getByText('暂无可展示的历史准入记录。',{exact:true}).waitFor();
    assert.equal(requests,2);
    await page.close();
  }
} finally {
  await browser.close();
}
