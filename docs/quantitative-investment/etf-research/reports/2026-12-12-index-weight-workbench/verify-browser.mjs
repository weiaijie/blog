import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {join} from 'node:path';

const [base, output] = process.argv.slice(2);
if (!base || !output) throw Error('Usage: node verify-browser.mjs <isolated-base-url> <existing-output-directory>');
const origin = new URL(base);
const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
const read = async (path) => JSON.parse(await readFile(new URL(path, import.meta.url),'utf8'));
const receipt = await read('./public-readback.json');
const path = '/api/v1/research/etf-expansion/index-weight-evidence';
const digest = (data) => createHash('sha256').update(data).digest('hex');
const report = {schemaVersion:1, scope:'isolated_ubuntu_handler_browser_and_http',
  route:'/workbench/#/etf-expansion', sourceCommit:receipt.commit,
  publicationTime:receipt.verifiedAt, browserVersion:browser.version(), apiChecks:[], viewports:[]};
const sources = {};
for (const [name, expected] of Object.entries(receipt.files)) {
  const bytes = await readFile(new URL('../../'+name, import.meta.url));
  assert.equal(digest(bytes), expected);
  sources[name] = JSON.parse(bytes);
}
const days = ['2026-12-04','2026-12-07','2026-12-11'];
const reports = {'2026-12-04':'30.1750', '2026-12-07':'29.1100', '2026-12-11':'29.1450'};

async function get(query, expectedStatus=200) {
  const response = await fetch(new URL(path+'?'+new URLSearchParams(query),origin));
  assert.equal(response.status, expectedStatus);
  const bytes = Buffer.from(await response.arrayBuffer());
  const body = JSON.parse(bytes);
  report.apiChecks.push({query, httpStatus:response.status, bodySha256:digest(bytes), status:body.status,
    studies:Object.keys(body.studies ?? {})});
  return body;
}

async function hidden(query) {
  const value = await get(query);
  assert.equal(value.status,'not_yet_available');
  assert.deepEqual(value.studies,{});
}

async function httpChecks() {
  const observedAt = receipt.verifiedAt;
  const us = /^(.*\.)(\d{6})(\+00:00)$/.exec(observedAt);
  assert.ok(us && Number(us[2]) > 0);
  const justBefore = us[1]+String(Number(us[2])-1).padStart(6,'0')+us[3];
  await hidden({asOf:'2026-12-11', observedAt:justBefore});
  await hidden({asOf:'2026-09-29', observedAt});
  for (const asOf of ['2026-09-30', ...days]) await hidden({asOf});
  const quarter = await get({asOf:'2026-09-30', observedAt});
  assert.deepEqual(Object.keys(quarter.studies).sort(),['quarterFunds','spxAmd']);
  assert.equal(quarter.studies.quarterFunds.report.funds['513100'].total.normalizedStockWeightPct,'46.86827594');
  const amd = quarter.studies.spxAmd.report.conclusions;
  assert.equal(amd.amdReportedBenchmarkPercent, '1.51');
  assert.equal(amd.amdSeptemberCloseIssuerRank, null);
  assert.equal(amd.full513500SeptemberHoldingWeightOfAmd, null);
  assert.equal('octoberFirstDayChartPercent' in amd, false);
  for (const asOf of days) {
    const result = await get({asOf,observedAt});
    const hk = result.studies.hkDaily.report;
    const expected = days.filter(day => day <= asOf);
    assert.deepEqual(Object.keys(hk.portfolioOverlap.dates), expected);
    for (const field of ['hsi','hstech']) assert.deepEqual(Object.keys(hk.indexes[field].dates),expected);
    assert.equal(hk.portfolioOverlap.dates[asOf].combinedContributionPct, reports[asOf]);
    if (asOf === days.at(-1)) for (const study of Object.values(result.studies)) {
      assert.equal(study.sourceCommit,receipt.commit);
      assert.deepEqual(study.report, sources[study.sourcePath]);
    }
  }
  for (const bad of [{asOf:'2026-12-13',observedAt}, {observedAt:'2099-01-01T00:00:00Z'},
                     {asOf:'2026-12-12',unknown:'value'}]) await get(bad,400);
}

async function visibleText(section, text) { await section.getByText(text).first().waitFor(); }

async function viewport(width) {
  const page = await browser.newPage({viewport:{width,height:900},hasTouch:width<600,locale:'zh-CN'});
  const errors=[];
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(30000);
  try {
    await page.goto(new URL(report.route,origin).href);
    const section=page.getByRole('region',{name:'指数权重与重复持仓',exact:true});
    await section.waitFor();
    await page.getByRole('button',{name:'查指数权重与重叠'}).click();
    await visibleText(section, '29.145%');
    const dates=section.getByLabel('指数收盘日');
    for (const day of days) {
      await dates.selectOption(day);
      await visibleText(section, Number(reports[day])+'%');
    }
    const box=await section.boundingBox();
    assert.ok(box.x>=0 && box.x+box.width<=width+1, 'Section exceeds viewport '+width);
    const screen = width===320 ? undefined : 'browser-'+width+'.jpg';
    let screenshotSha256;
    if (screen) {
      await section.scrollIntoViewIfNeeded();
      const bytes = await section.screenshot({type:'jpeg', quality:84, animations:'disabled'});
      await writeFile(join(output,screen),bytes,{flag:'wx'});
      screenshotSha256=digest(bytes);
    }
    const cutoff=page.getByLabel('历史查询日');
    async function dateScope(day) {
      await cutoff.fill(day);
      await page.getByRole('button',{name:'查询当天可见证据'}).click();
      await visibleText(section,/尚未发布/);
      assert.equal(await section.getByRole('button',{name:'港股指数重叠'}).count(),0);
      await section.getByRole('radio',{name:'按现在已核资料回看'}).check();
    }
    await dateScope('2026-09-30');
    await section.getByRole('button',{name:'ETF 与指数权重'}).click();
    assert.equal(await section.getByRole('button',{name:'港股指数重叠'}).count(), 0);
    const fund=section.getByLabel('对照基金');
    await fund.selectOption('513100');
    await visibleText(section,'42.31452547%');
    await visibleText(section,'46.86827594%');
    await fund.selectOption('513500');
    await visibleText(section, '39.06%');
    assert.ok((await section.getByRole('link',{name:/基金季报原件/}).getAttribute('href')).startsWith('https://'));
    await fund.selectOption('510300');
    await section.locator('summary').click();
    const stock = section.getByRole('row').filter({hasText:'600900'});
    assert.match(await stock.innerText(),/长江电力/);
    assert.match(await stock.innerText(),/1\.37042433%/);
    assert.equal(await section.locator('tbody tr').count(),10);
    await section.getByRole('button',{name:'AMD 指数权重'}).click();
    await visibleText(section,/发行人排名为未知/);
    const row=section.getByRole('row',{name:/Natixis/});
    assert.match(await row.innerText(),/1\.78%[\s\S]+1\.51%/);
    const agent=section.getByRole('link',{name:/Agent 同期证据/});
    const link=new URL(await agent.getAttribute('href'),origin);
    assert.equal(link.searchParams.get('asOf'),'2026-09-30');
    assert.ok(link.searchParams.get('observedAt'));
    const response=await page.request.get(link.href);
    assert.equal(response.status(),200);
    assert.equal((await response.json()).studies.spxAmd.report.conclusions.amdReportedBenchmarkPercent,'1.51');
    const source=await section.getByRole('link',{name:/本项研究报告/}).getAttribute('href');
    assert.ok(source.includes('/blob/'+receipt.commit+'/'));
    await dateScope('2026-12-07');
    await section.getByRole('button',{name:'港股指数重叠'}).click();
    assert.deepEqual(await dates.locator('option').evaluateAll(opts=>opts.map(o=>o.value)),days.slice(0,2));
    await visibleText(section, '29.11%');
    await section.getByRole('radio',{name:'仅看当时已知'}).check();
    await visibleText(section,/尚未发布/);
    assert.deepEqual(errors,[]);
    return {width,height:900,touch:width<600,checkedIndexDates:days,checkedFunds:['513100','513500','510300'],chineseFundRows:10,
      historicalCutoffs:['2026-09-30','2026-12-07'], knowledgeModes:2, confirmedHtmlAgentAgreement:true,
      sectionInsideViewport:true, pageErrors:errors, ...(screen?{screenshot:screen,screenshotSha256}:{})};
  } finally {await page.close();}
}

try {
  await httpChecks();
  for (const width of [1440,390,320]) report.viewports.push(await viewport(width));
  const manifest=await fetch(new URL('/workbench/.vite/manifest.json',origin));
  assert.equal(manifest.status,404);
  report.privateViteManifestHttpStatus=manifest.status;
  report.completedAt=new Date().toISOString();
  await writeFile(join(output,'isolated-browser-receipt.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
} finally {await browser.close();}
