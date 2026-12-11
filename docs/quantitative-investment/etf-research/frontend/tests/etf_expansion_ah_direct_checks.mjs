import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';

const [base,mode,fixturePath]=process.argv.slice(2);
if (!base || (mode && (mode!=='--fixture'||!fixturePath))) {
  throw Error('Usage: node frontend/tests/etf_expansion_ah_direct_checks.mjs <workbench-base> [--fixture <verified Agent response>]');
}
if (mode && !['127.0.0.1','localhost','[::1]'].includes(new URL(base).hostname)) {
  throw Error('The Agent response fixture requires an isolated workbench.');
}
const archived=JSON.parse(await readFile(new URL('../../reports/2026-12-12-ah-interim-full-holdings/results.json',import.meta.url),'utf8'));
const evidence=JSON.parse(await readFile(new URL('../../reports/2026-12-12-ah-interim-full-holdings/identities.json',import.meta.url),'utf8'));
const fixture=mode ? JSON.parse(await readFile(fixturePath,'utf8')) : null;
const root='/api/v1/research/etf-expansion';
const endpoint=root+'/holdings-direct-ah';
const previousDay='2026-12-11';
const cases=[
  {id:'mainland_300_hang_seng',label:'沪深300 ＋ 恒生指数',codes:['510300','159920'], issuer:'中国石油'},
  {id:'mainland_300_hang_seng_tech',label:'沪深300 ＋ 恒生科技',codes:['510300','513180'], issuer:'中芯国际'},
  {id:'mainland_500_hang_seng',label:'中证500 ＋ 恒生指数',codes:['510500','159920'], issuer:'百济神州'},
  {id:'mainland_hong_kong',label:'中证500 ＋ 恒生科技',codes:['510500','513180'], issuer:'华虹宏力'},
];
const pct=new Intl.NumberFormat('zh-CN',{style:'percent',minimumFractionDigits:5,maximumFractionDigits:5});
const percent=value=>pct.format(Number(value));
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
        const holdings=JSON.parse(await readFile(new URL('../../reports/2026-12-11-etf-holdings-pilot/holdings.json',import.meta.url),'utf8'));
        await page.route(url=>url.pathname===root+'/holdings', async request=>{
          const asOf=new URL(request.request().url()).searchParams.get('asOf')??fixture.asOf;
          await request.fulfill({json:{...holdings,as_of:asOf,observedAt:fixture.observedAt}});
        });
        await page.route(url=>url.pathname===endpoint, async request=>{
          const params=new URL(request.request().url()).searchParams;
          const asOf=params.get('asOf')??fixture.asOf;
          const observedAt=params.get('observedAt')??fixture.observedAt;
          if (asOf<=previousDay) {
            const {periodEnd,checkedAt,scope}=fixture;
            await request.fulfill({json:{asOf,observedAt,periodEnd,checkedAt,scope,status:'not_yet_available'}});
          } else await request.fulfill({json:fixture});
        });
      }
      await page.goto(new URL('/workbench/#/etf-expansion',base).href);
      const panel=page.getByRole('region',{name:'A/H 市场同发行人敞口',exact:true});
      assert.equal(await panel.count(),0);
      await page.getByRole('button',{name:'组合穿透',exact:true}).click();
      const summary=panel.locator('.ah-summary');
      await summary.waitFor();
      await panel.getByText('报告期末 2026-06-30',{exact:true}).waitFor();
      await panel.getByText(/发行人覆盖和间接持仓敞口仍未知/).waitFor();
      await panel.getByText(/600050 与 00762 保留为不同发行人/).waitFor();
      const agent=panel.getByRole('link',{name:'Agent 同发行人 JSON ↗',exact:true});
      const link=new URL(await agent.getAttribute('href'),base);
      assert.equal(link.pathname,endpoint);
      assert.ok(link.searchParams.get('observedAt'));
      const shown=await page.evaluate(async url => (await fetch(url)).json(),link.pathname+link.search);
      assert.equal(shown.status,'verified');
      assert.equal(shown.asOf,link.searchParams.get('asOf'));
      assert.equal(shown.observedAt,link.searchParams.get('observedAt'));
      assert.deepEqual(shown.comparisons,archived.comparisons);
      assert.equal(shown.issuerUniverseCoverage,null);
      assert.equal(shown.indirectExposure,null);
      assert.equal(Object.keys(shown.issuerIdentities).length,23);
      assert.equal(await panel.getByRole('link',{name:'发行人身份清单 ↗',exact:true}).count(),1);
      assert.equal(await summary.locator('tbody tr').count(),4);

      const issuers=panel.locator('.ah-issuers');
      await issuers.locator('summary').click();
      const details=issuers.locator('.ah-holdings');
      for (const item of cases) {
        const button=summary.getByRole('button',{name:item.label,exact:true});
        const group=shown.comparisons[item.id];
        const groupCells=button.locator('xpath=ancestor::tr').locator('td');
        assert.deepEqual(await groupCells.allTextContents(),[group.priorBothLeading.issuerCount+' 家',
          group.verifiedDirect.issuerCount+' 家',percent(group.verifiedDirect.contribution),
          percent(group.verifiedDirect.matchedLowerContribution)]);
        await button.click();
        assert.equal(await button.getAttribute('aria-pressed'),'true');
        assert.equal(await details.locator('tbody tr').count(),group.verifiedDirect.issuerCount);
        const record=group.issuers.find(row=>row.company===item.issuer);
        const row=details.locator('tbody tr').filter({hasText:item.issuer});
        const identity=shown.issuerIdentities[record.issuerId];
        const [domestic,hongKong]=item.codes.map(code=>record.byFund[code]);
        assert.deepEqual([identity.aCode,identity.hkCode],[domestic.security,hongKong.security]);
        const source=evidence.verified.find(item=>item.aCode===identity.aCode&&item.hkCode===identity.hkCode);
        assert.deepEqual([identity.domesticClass,identity.hongKongClass],[source.domesticClass,source.hongKongClass]);
        await row.getByText(domestic.security+' · '+identity.domesticClass,{exact:true}).waitFor();
        await row.getByText(hongKong.security+' · '+identity.hongKongClass,{exact:true}).waitFor();
        assert.ok((await row.locator('td').nth(0).innerText()).includes(percent(domestic.portfolioFraction)));
        assert.ok((await row.locator('td').nth(1).innerText()).includes(percent(hongKong.portfolioFraction)));
        assert.ok((await row.locator('td').nth(2).innerText()).includes(percent(record.portfolioFraction)));
        assert.equal(await row.getByRole('link',{name:/身份原件/}).getAttribute('href'),
          identity.sourceUrl.split('#')[0]+'#page='+identity.page);
      }
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      if (width<600) assert.ok(await details.locator('..').evaluate(element=>element.scrollWidth>element.clientWidth));

      await page.getByLabel('历史查询日').fill(previousDay);
      await page.getByRole('button',{name:'查询当天可见证据'}).click();
      await panel.getByRole('status').filter({hasText:'尚未就绪'}).waitFor();
      assert.equal(await summary.count(),0);
      const earlyLink=new URL(await panel.getByRole('link',{name:'Agent 同发行人 JSON ↗',exact:true}).getAttribute('href'),base);
      const early=await page.evaluate(async url=>(await fetch(url)).json(),earlyLink.pathname+earlyLink.search);
      assert.equal(early.status,'not_yet_available');
      assert.equal(Object.hasOwn(early,'comparisons'),false);
      assert.equal(Object.hasOwn(early,'issuerIdentities'),false);
      assert.deepEqual(errors,[]);
      console.log(JSON.stringify({width,fixture:Boolean(fixture),comparisons:cases.length,verifiedIdentityCount:23,
        matchedShareClasses:true,agentMatches:true,earlyHidden:true,noOverflow:true}));
    } finally {await page.close();}
  }
} finally {await browser.close();}
