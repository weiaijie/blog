// Run against an isolated workbench with an installed Playwright and Chromium.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const base = process.argv[2];
if (!base) throw Error('Usage: node tests/sample_ledger_anchor_checks.mjs <workbench-base>');

const coverage = '/api/v1/research/observation';
const ledger = coverage + '/sample-ledger';
const earliest = { archivedAt:'2026-12-08T23:58:00+00:00', archiveSha256:'a'.repeat(64) };
const used = { archivedAt:'2026-12-09T00:04:00+00:00', archiveSha256:'b'.repeat(64) };
const retry = { archivedAt:'2026-12-09T00:14:00+00:00', archiveSha256:'c'.repeat(64) };
const receivedAt = '2026-12-09T00:02:00+00:00';
const parsed = url => new URL(url, base);
const browser = await chromium.launch({ executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE });
try {
  for (const width of [1440,390]) {
    const page = await browser.newPage({ viewport:{ width, height:900 } });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const overview = await page.request.get(new URL(coverage, base).href);
    assert.equal(overview.status(), 200);
    const { day } = (await overview.json()).sessions[0];
    let ledgerUrl;

    await page.route(url => url.pathname === ledger, route => {
      ledgerUrl = parsed(route.request().url());
      return route.fulfill({ json:{
        schemaVersion:1, status:'verified', asOf:ledgerUrl.searchParams.get('asOf'),
        rows:[{
          day, phase:'initial_training', collection:{status:'partial', firstQualified:null},
          anchorDay:'2026-12-08', anchorQualification:{qualifiedByReferenceTime:true, firstQualified:earliest},
          anchorInputSources:{
            stockShareFlow:{status:'verified', usedArchive:used, receivedAt, retryArchive:retry},
            bondShareFlow:{status:'missing_at_decision', usedArchive:null, receivedAt:null, retryArchive:null},
            stockFinancingBuyShare:{status:'unverified', usedArchive:null, receivedAt:null, retryArchive:null},
          },
        }],
      }});
    });

    await page.goto(new URL('/workbench/#/policy', base).href);
    const dayResponse = page.waitForResponse(response => {
      const url = parsed(response.url());
      return url.pathname === coverage && url.searchParams.get('day') === day;
    });
    await page.locator('.coverage-table').getByRole('button',{name:day, exact:true}).click();
    const { reportedAt } = await (await dayResponse).json();
    const summary = page.getByText('样本资格与前瞻证据',{exact:true});
    await summary.waitFor();
    assert.equal(ledgerUrl, undefined);
    await summary.click();

    const actual = page.getByRole('region',{name:'盘前决策实际引用', exact:true});
    await actual.waitFor();
    assert.equal(ledgerUrl.searchParams.get('day'), day);
    assert.equal(ledgerUrl.searchParams.get('asOf'), reportedAt);
    const detailLink = page.getByRole('link',{name:'Agent 同时点样本台账 JSON', exact:false});
    assert.equal(parsed(await detailLink.getAttribute('href')).href, ledgerUrl.href);

    const parentArchive = page.locator('.coverage-detail small').filter({hasText:'来源日最早合格归档'});
    assert.equal(await parentArchive.locator(`code[title="${earliest.archiveSha256}"]`).innerText(), 'aaaaaaaaaaaa…');
    assert.equal(await parentArchive.locator('time').getAttribute('datetime'), earliest.archivedAt);
    assert.ok((await parentArchive.innerText()).includes('2026/12/9 07:58:00'));
    assert.equal(await actual.locator(`code[title="${earliest.archiveSha256}"]`).count(), 0);

    const stock = actual.locator('dl > div').filter({has:page.getByText('510300 份额净值',{exact:true})});
    assert.equal(await stock.locator(`code[title="${used.archiveSha256}"]`).innerText(), 'bbbbbbbbbbbb…');
    assert.equal(await stock.locator(`code[title="${retry.archiveSha256}"]`).innerText(), 'cccccccccccc…');
    for (const timestamp of [used.archivedAt, receivedAt, retry.archivedAt]) {
      assert.equal(await stock.locator(`time[datetime="${timestamp}"]`).count(), 1);
    }
    assert.ok((await stock.innerText()).includes('2026/12/9 08:04:00'));
    assert.ok((await stock.innerText()).includes('补采归档'));
    assert.equal(await actual.locator('dl > div').filter({has:page.getByText('511010 份额净值',{exact:true})})
      .locator('dd').innerText(), '盘前决策时缺证');
    assert.equal(await actual.locator('dl > div').filter({has:page.getByText('沪市融资买入占比',{exact:true})})
      .locator('dd').innerText(), '引用证据待核验');
    const bounds = await actual.boundingBox();
    assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width + 1);
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({width, firstQualifiedDistinct:true, actualSourceTimes:true, missing:true, unverified:true}));
    await page.close();
  }
} finally {
  await browser.close();
}
