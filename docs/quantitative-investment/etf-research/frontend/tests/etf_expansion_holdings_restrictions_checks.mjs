import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';

const [base] = process.argv.slice(2);
if (!base || process.argv.length !== 3) {
  throw Error('Usage: node frontend/tests/etf_expansion_holdings_restrictions_checks.mjs <workbench-base>');
}

const reportPath = 'reports/2026-12-12-expansion-pilot-underlying-liquidity/evidence.json';
const archive = JSON.parse(await readFile(new URL('../../' + reportPath, import.meta.url),'utf8'));
const endpoint = '/api/v1/research/etf-expansion/holdings-restrictions';
const cny = new Intl.NumberFormat('zh-CN', {minimumFractionDigits:2, maximumFractionDigits:2});
const nav = new Intl.NumberFormat('zh-CN', {style:'percent',minimumFractionDigits:4,maximumFractionDigits:6});
const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});

function precedingMicrosecond(value) {
  const parts = /^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,6}))?(Z|[+-]\d\d:\d\d)$/.exec(value);
  assert.ok(parts, 'Expected the evidence time with an explicit offset.');
  const micros = BigInt(Date.parse(parts[1] + parts[3])) * 1000n + BigInt((parts[2] ?? '').padEnd(6,'0')) - 1n;
  return new Date(Number(micros/1000n)).toISOString().slice(0,23) + String(micros%1000n).padStart(3,'0') + 'Z';
}

try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:900},hasTouch:width<600,isMobile:width<600});
    try {
      const errors = [];
      let studyRequests = 0;
      page.on('pageerror', error => errors.push(error.message));
      page.on('request', request => {
        if (new URL(request.url()).pathname === endpoint) studyRequests++;
      });
      await page.goto(new URL('/workbench/#/etf-expansion', base).href);
      const picker = page.getByRole('combobox',{name:'选择 ETF',exact:true});
      const panel = page.getByRole('region',{name:'底层股票流通限制',exact:true});
      await picker.waitFor();
      assert.equal(await picker.inputValue(),'510300');
      assert.equal(await panel.count(),0);
      assert.equal(studyRequests,0);
      const result = page.waitForResponse(response => new URL(response.url()).pathname === endpoint);
      await picker.selectOption('510500');
      const data = await (await result).json();
      assert.equal(data.status,'verified');
      assert.equal(data.readyAt,archive.checkedAt);
      assert.equal(data.periodEnd,archive.periodEnd);
      assert.equal(data.reportPath,reportPath);
      assert.deepEqual(Object.keys(data.funds).sort(),Object.keys(archive.funds).sort());
      assert.match(await panel.getByRole('link',{name:'封存证据 ↗',exact:true}).getAttribute('href'),/evidence\.json$/);

      let positions = 0;
      for (const [code, expected] of Object.entries(archive.funds)) {
        if (code !== '510500') await picker.selectOption(code);
        const fund = data.funds[code];
        assert.equal(fund.netAssetsCny,expected.netAssetsCny);
        assert.equal(fund.source.sha256,expected.source.sha256);
        const filing = panel.getByRole('link',{name:'官方季报第 ' + expected.source.page + ' 页 ↗',exact:true});
        const filingUrl = new URL(await filing.getAttribute('href'));
        assert.equal(filingUrl.hash,'#page=' + expected.source.page);
        filingUrl.hash = '';
        assert.equal(filingUrl.href,expected.source.url);
        if (expected.kind !== 'equity') {
          assert.equal(fund.equityApplicable,false);
          assert.equal(fund.indexTopTenRestrictedCount,null);
          assert.deepEqual(fund.restrictedActivePositions,[]);
          await panel.getByText('本期季报无股票持仓，股票流通限制不适用。',{exact:true}).waitFor();
          assert.equal(await panel.getByRole('table').count(),0);
        } else {
          assert.equal(fund.equityApplicable,true);
          assert.equal(fund.indexTopTenRestrictedCount,0);
          assert.equal(fund.activeRestrictedFairValueCny,expected.activeRestrictedPositions.knownFairValueCny);
          assert.equal(fund.activeRestrictedNavFraction,expected.activeRestrictedPositions.knownNavFraction);
          await panel.getByText('季报列示无流通受限股票',{exact:true}).waitFor();
          await panel.getByText('5 条披露',{exact:true}).waitFor();
          await panel.getByText(cny.format(Number(fund.activeRestrictedFairValueCny)) + ' 元',{exact:true}).waitFor();
          await panel.getByText(nav.format(Number(fund.activeRestrictedNavFraction)),{exact:true}).waitFor();
          const table = panel.getByRole('table');
          assert.ok(await table.evaluate(element => element.scrollWidth <= element.parentElement.clientWidth + 1));
          const rows = expected.activeRestrictedPositions.rows;
          assert.equal(await table.locator('tbody tr').count(),rows.length);
          positions += rows.length;
          for (const [index, row] of rows.entries()) {
            const actual = fund.restrictedActivePositions[index];
            assert.deepEqual([actual.code,actual.name,actual.reason,actual.restrictedQuantityShares],
              [row.code,row.name,row.restrictionAsReported,null]);
            const shown = table.locator('tbody tr').nth(index);
            assert.equal(await shown.getByText(row.code,{exact:true}).count(),1);
            assert.deepEqual(await shown.getByRole('cell').allTextContents(),
              [row.restrictionAsReported,cny.format(Number(row.restrictedFairValueCny)),nav.format(Number(row.restrictedNavFraction))]);
          }
        }
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
      }
      assert.equal(positions,15);
      assert.equal(studyRequests,1,'One snapshot should cover all four funds.');
      await panel.getByText('ETF 自身在二级市场的停复牌、盘口和订单成交需查对应的执行证据。',{exact:true}).waitFor();
      const pinned = new URL(await panel.getByRole('link',{name:'Agent 流通限制 JSON ↗',exact:true}).getAttribute('href'),base);
      assert.equal(pinned.pathname,endpoint);
      assert.equal(pinned.searchParams.get('asOf'),data.asOf);
      assert.equal(pinned.searchParams.get('observedAt'),data.observedAt);
      const accepted = await page.request.get(pinned.href);
      assert.ok(accepted.ok());
      assert.deepEqual(await accepted.json(),data);

      for (const query of [
        {asOf:'2026-12-12',observedAt:precedingMicrosecond(archive.checkedAt)},
        {asOf:'2026-09-29',observedAt:archive.checkedAt},
      ]) {
        const early = await page.request.get(new URL(endpoint + '?' + new URLSearchParams(query),base).href);
        assert.ok(early.ok());
        const waiting = await early.json();
        assert.equal(waiting.status,'not_yet_available');
        assert.deepEqual(waiting.funds,{});
        assert.equal(Object.hasOwn(waiting,'reportPath'),false);
      }
      await picker.selectOption('510300');
      assert.equal(await panel.count(),0);
      await picker.selectOption('510880');
      await page.getByLabel('历史查询日').fill('2026-12-11');
      await page.getByRole('button',{name:'查询当天可见证据'}).click();
      await panel.getByRole('status').filter({hasText:'尚未就绪'}).waitFor();
      assert.equal(await panel.getByRole('table').count(),0);
      assert.equal(await panel.getByRole('link',{name:'封存证据 ↗',exact:true}).count(),0);
      assert.deepEqual(errors,[]);
      console.log(JSON.stringify({width,fixture:false,equityFunds:3,restrictedPositions:positions,
        bondNotApplicable:true,otherFundsUnaffected:true,agentMatches:true,precedingMicrosecondHidden:true,
        preQuarterQueryHidden:true,historicalViewHidden:true,allTableColumnsFit:true,noPageOverflow:true}));
    } finally { await page.close(); }
  }
} finally { await browser.close(); }
