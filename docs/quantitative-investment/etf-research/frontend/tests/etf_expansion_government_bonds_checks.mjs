import assert from 'node:assert/strict';
import {createRequire} from 'node:module';

const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_PACKAGE??'playwright');
const [mode,base]=process.argv.slice(2);
if (!['fixture','live'].includes(mode)||!base) {
  throw Error('Usage: node tests/etf_expansion_government_bonds_checks.mjs <fixture|live> <workbench-base>');
}
if (mode==='fixture'&&!['127.0.0.1','localhost','[::1]'].includes(new URL(base).hostname)) {
  throw Error('Fixtures require an isolated workbench.');
}

const endpoint='/api/v1/research/etf-expansion/government-bonds';
const github='https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/';
const firstDay='2026-12-11';
const maturity=new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const percent=new Intl.NumberFormat('zh-CN',{style:'percent',minimumFractionDigits:2,maximumFractionDigits:2});
const weights=text=>Object.fromEntries(text.split(',').map(part=>part.split(':')));
const source={label:'具名国债及期限原件',path:'reports/2026-12-11-etf-holdings-pilot/README.md'};
const issue={
  id:'issue-260008',name:'2026年记账式附息（八期）国债',maturity:'2031-04-15',residualDays:1658,
  isin:'CND1000TEST8', exchangeCode:'019834',interbankCode:'260008',portfolioFraction:'0.0958',
  byFund:{'511010':{portfolioFraction:'0.0958',positions:[
    {code:'019834',portfolioFraction:'0.0668'},{code:'260008',portfolioFraction:'0.0290'},
  ]}},
  interbankValuation:{yieldPct:'1.6500',modifiedDurationYears:'4.26'},
};
const medium={governmentFundNavFraction:'0.98141117',namedFundNavFraction:'0.87129395',
  namedGovernmentCoverage:'0.88779709',weightedRemainingYears:'4.63404994',
  durationCoveredFundNavFraction:'0.87129395',coveredModifiedDurationYears:'4.38'};
const short={governmentFundNavFraction:'0.95891454',namedFundNavFraction:'0.59034053',
  namedGovernmentCoverage:'0.61563416',weightedRemainingYears:'2.12233487'};
function sample(weights, overrides={}) {
  return {weights,governmentPortfolioFraction:'0.49070558',namedPortfolioFraction:'0.43564697',
    unknownGovernmentPortfolioFraction:'0.05505861',namedGovernmentCoverage:medium.namedGovernmentCoverage,
    weightedRemainingYears:medium.weightedRemainingYears,actualDurationYears:null,issues:[issue],
    funds:{'511010':medium},sources:[source],...overrides};
}
function fixture(url) {
  const asOf=url.searchParams.get('asOf')??firstDay;
  const envelope={asOf,periodEnd:'2026-09-30',observedAt:'2026-12-11T21:00:00+08:00',readyAt:'2026-12-11T20:30:00+08:00'};
  if(asOf<firstDay) return {...envelope,status:'not_yet_available',portfolios:{}};
  const portfolios={
    us_equity:sample({'513500':'0.25','513100':'0.25','511010':'0.50'}),
    hk_equity:sample({'159920':'0.25','513180':'0.25','511010':'0.50'}),
    government_duration:sample({'510300':'0.50','511010':'0.25','511160':'0.125','511130':'0.125'},{
      governmentPortfolioFraction:'0.489151',namedPortfolioFraction:'0.410353',unknownGovernmentPortfolioFraction:'0.078798',
      namedGovernmentCoverage:'0.8389',weightedRemainingYears:'11.2560',
      durationCoveredPortfolioFraction:'0.410353',coveredModifiedDurationYears:'8.83',parallel1bpLossCnyPer100k:'36.23',
    }),
  };
  if(url.searchParams.has('weights')){
    const allocation=weights(url.searchParams.get('weights'));
    portfolios.requested=allocation['511160']
      ? sample(allocation,{governmentPortfolioFraction:short.governmentFundNavFraction,
        namedPortfolioFraction:short.namedFundNavFraction,namedGovernmentCoverage:short.namedGovernmentCoverage,
        unknownGovernmentPortfolioFraction:'0.36857401',weightedRemainingYears:short.weightedRemainingYears,
        issues:[],funds:{'511160':short}})
      : sample(allocation,{governmentPortfolioFraction:'0',namedPortfolioFraction:'0',unknownGovernmentPortfolioFraction:'0',
        weightedRemainingYears:null,namedGovernmentCoverage:null,issues:[],funds:{}});
  }
  return {...envelope,status:'verified',portfolios};
}

const path=url=>new URL(url).pathname===endpoint;
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
try {
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:960}});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    if(mode==='fixture') await page.route('**'+endpoint+'?*',route=>route.fulfill({json:fixture(new URL(route.request().url()))}));
    await page.goto(new URL('#/etf-expansion',base).href);
    const ready=page.waitForResponse(response=>path(response.url()));
    await page.getByRole('button',{name:'组合穿透',exact:true}).click();
    const response=await ready;
    assert.ok(response.ok());
    const payload=await response.json();
    assert.equal(payload.status,'verified');
    const panel=page.getByRole('region',{name:'国债期限与披露覆盖',exact:true});
    const picker=page.getByRole('combobox',{name:'选择组合',exact:true});
    await picker.selectOption('government_duration');
    const data=payload.portfolios.government_duration;
    const indicator=name=>panel.getByText(name,{exact:true}).locator('..').locator('dd');
    await indicator('具名国债加权剩余期限').waitFor();
    assert.equal(await indicator('具名国债加权剩余期限').innerText(),'11.26 年');
    assert.equal(await indicator('实际久期').innerText(),'未知');
    for(const [name,path] of [
      ['国债占组合净值','governmentPortfolioFraction'],
      ['具名国债占组合净值','namedPortfolioFraction'],
      ['未逐只披露国债占组合净值','unknownGovernmentPortfolioFraction'],
      ['具名持仓占国债市值','namedGovernmentCoverage'],
      ['估值覆盖占组合净值','durationCoveredPortfolioFraction'],
    ]) assert.equal(await indicator(name).innerText(),percent.format(Number(data[path])));
    assert.equal(await indicator('已核部分加权修正久期').innerText(),
      maturity.format(Number(data.coveredModifiedDurationYears))+' 年');
    await panel.getByText('按基金查看国债期限',{exact:true}).click();
    await panel.getByText(/5 年国债.*具名 4.63 年/).waitFor();
    await panel.getByText(/同一期国债明细/).click();
    const paired=data.issues.find(row=>row.exchangeCode==='019834');
    const selected=panel.locator('.bond-issues details').filter({hasText:paired.name});
    await selected.locator('summary').click();
    await selected.getByText(/代码 019834 · 占组合/).waitFor();
    await selected.getByText(/代码 260008 · 占组合/).waitFor();
    await selected.getByText(paired.isin??'未知',{exact:true}).waitFor();
    if(!paired.interbankValuation){
      await selected.getByText('同日银行间估值未知。',{exact:true}).waitFor();
      const priced=data.issues.find(row=>row.interbankValuation);
      assert.ok(priced);
      await panel.locator('.bond-issues details').filter({hasText:priced.name}).locator('summary').click();
    }
    await panel.getByText(/银行间估值收益率/).first().waitFor();
    const link=panel.getByRole('link',{name:/Agent 国债期限 JSON/});
    const agent=new URL(await link.getAttribute('href'),base);
    assert.equal(agent.pathname,endpoint);
    assert.equal(agent.searchParams.get('asOf'),payload.asOf);
    assert.equal(agent.searchParams.get('observedAt'),payload.observedAt);
    assert.deepEqual(Object.fromEntries(Object.entries(weights(agent.searchParams.get('weights'))).map(([key,value])=>[key,Number(value)])),
      Object.fromEntries(Object.entries(data.weights).map(([key,value])=>[key,Number(value)])));
    if(mode==='live'){
      const lookup=await page.request.get(agent.href);
      assert.ok(lookup.ok());
      assert.deepEqual((await lookup.json()).portfolios.requested,data);
    }
    const proof=data.sources[0];
    assert.equal(await panel.getByRole('link',{name:proof.label+' ↗',exact:true}).getAttribute('href'),github+proof.path);
    if(width===390&&process.env.ETF_GOVERNMENT_BONDS_SCREENSHOT){
      await panel.screenshot({path:process.env.ETF_GOVERNMENT_BONDS_SCREENSHOT});
    }

    const editor=page.getByRole('region',{name:'自定义配比',exact:true});
    await editor.getByRole('button',{name:'移除基金 3',exact:true}).click();
    await editor.getByRole('button',{name:'移除基金 2',exact:true}).click();
    const allocation=editor.getByRole('group',{name:'基金 1',exact:true});
    for(const [code,text] of [['511160','2.12 年'],['510300','当前组合未配置三只国债 ETF。']]){
      await allocation.getByRole('combobox').selectOption(code);
      await allocation.getByRole('textbox',{name:'权重（%）'}).fill('100');
      const pending=page.waitForResponse(response=>{
        const url=new URL(response.url());
        return path(url.href)&&url.searchParams.get('weights')===code+':1';
      });
      await editor.getByRole('button',{name:'计算组合敞口',exact:true}).click();
      assert.ok((await pending).ok());
      await panel.getByText(text,{exact:true}).waitFor();
    }
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({mode,width,period:payload.periodEnd,namedYears:'11.26',
      durationCoverage:true,aliases:true,emptyCustom:true,agentAt:payload.observedAt,sourceLink:true,noOverflow:true}));
    await page.close();
  }
}finally{
  await browser.close();
}
