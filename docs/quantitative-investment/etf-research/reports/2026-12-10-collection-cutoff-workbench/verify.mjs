import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { join } from 'node:path';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const [base, output] = process.argv.slice(2);
if (!base || !output) throw new Error('Pass the workbench URL and screenshot output folder');
await mkdir(output, { recursive:true });

const endpoint = '/api/v1/research/observation/continuity';
const cutoff = '2026-12-09T22:20:00.661836+08:00';
const url = new URL(endpoint,base);
url.searchParams.set('decisionTiming','1');
url.searchParams.set('asOf',cutoff);
const response = await fetch(url);
assert.equal(response.status,200);
const expected = await response.json();
assert.deepEqual(expected.qualifiedAtActualDecision,{available_at_decision:8,decision_unverified:1});

const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
const checks = [];
try {
  for (const width of [1440,390]) {
    const page = await browser.newPage({viewport:{width,height:950},reducedMotion:'reduce'});
    const errors = [];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route(request=>request.pathname===endpoint, route=>route.continue({url:url.href}));
    await page.goto(new URL('/workbench/#/policy',base).href);
    const panel = page.getByRole('region',{name:'首 20 个应采交易日'});
    const totals = panel.getByRole('list',{name:'实际决定时的完整归档'});
    await totals.getByText('实际决定时已齐', {exact:false}).waitFor();
    assert.match(await totals.innerText(),/实际决定时已齐\s*8 日/);
    assert.match(await totals.innerText(),/决定后到齐，赶上 08:55\s*0 日/);
    assert.match(await totals.innerText(),/实际决定待核验\s*1 日/);
    const link = new URL(await panel.getByRole('link',{name:'Agent 同时点结果 ↗'}).getAttribute('href'),base);
    assert.equal(link.searchParams.get('asOf'),expected.asOf);
    assert.deepEqual((await (await page.request.get(link.href)).json()).qualifiedAtActualDecision,expected.qualifiedAtActualDecision);
    const firstRow = panel.locator('details').filter({has:page.locator('summary').filter({hasText:/^2026-11-27/})});
    await firstRow.locator('summary').click();
    await firstRow.getByText('完整归档 · 实际决定时已齐',{exact:false}).waitFor();
    await panel.locator('h3').evaluate(element=>element.scrollIntoView({block:'start'}));
    await page.screenshot({path:join(output,`collection-cutoff-${width}.png`)});
    assert.deepEqual(errors,[]);
    checks.push({width,asOf:expected.asOf,summary:expected.qualifiedAtActualDecision,agentTimeMatches:true});
    await page.close();
  }
  const sample = structuredClone(expected);
  sample.qualifiedAtActualDecision = {available_at_decision:7,after_decision_by_deadline:1,decision_unverified:1};
  sample.days[0].decisionTiming.qualifiedArchiveAtDecision.status = 'after_decision_by_deadline';
  sample.days[0].decisionTiming.qualifiedArchiveAtDecision.earliestArchive.archivedAt = '2026-11-30T08:54:00+08:00';
  const page = await browser.newPage({viewport:{width:390,height:950}});
  await page.route(request=>request.pathname===endpoint,route=>route.fulfill({json:sample}));
  await page.goto(new URL('/workbench/#/policy',base).href);
  const panel=page.getByRole('region',{name:'首 20 个应采交易日'});
  const totals = panel.getByRole('list',{name:'实际决定时的完整归档'});
  await totals.getByText('决定后到齐，赶上 08:55',{exact:false}).waitFor();
  assert.match(await totals.innerText(),/决定后到齐，赶上 08:55\s*1 日/);
  await panel.locator('summary').filter({hasText:/^2026-11-27/}).click();
  await panel.getByText('完整归档 · 决定后到齐，赶上 08:55',{exact:false}).waitFor();
  await page.close();
  console.log(JSON.stringify({status:'verified',checks,syntheticLateArchive:'visible separately'},null,2));
} finally {
  await browser.close();
}
