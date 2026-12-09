import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { join } from 'node:path';

const [base, output] = process.argv.slice(2);
if (!base) throw Error('Usage: node verify.mjs <workbench-base> [output-directory]');
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PACKAGE ?? 'playwright');
const observationEndpoint = '/api/v1/research/observation';
const accountEndpoint = '/api/v1/research/forward-milestones';
const dates = {
  originOn:'2026-11-28', firstHoldoutOn:'2027-02-28',
  midtermOn:'2027-05-28', finalOn:'2027-11-28', accountYear:'2027-11-05',
};
const groups = {policy:'政策',etf:'ETF 份额净值',margin:'两融',combined:'组合'};
const definitions = [
  ['配对日','completedPairs','pairs'],['样本外季度','folds','folds'],['独立政策事件','policyEvents','policyEvents'],
];

function textIncludes(text, value, message) {
  assert.ok(text.includes(value), message + ': ' + JSON.stringify(text));
}

function hasRatio(text, numerator, denominator) {
  if (numerator == null) return text.includes('未知') || text.includes('待核验');
  return new RegExp(`(^|\\D)${numerator}\\s*/\\s*${denominator}(?!\\d)`).test(text);
}

function responseOf(page, endpoint) {
  return page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === endpoint && !url.search && response.ok();
  }).then(response => response.json());
}

async function checkGates(page, milestones, assessment) {
  for (const [group, label] of Object.entries(groups)) {
    const section = milestones.locator('.gate-group').filter({has:page.getByRole('heading',{name:label,exact:true})});
    const values = assessment.comparisons[group];
    for (const [metric, valueKey, thresholdKey] of definitions) {
      const entry = section.locator('.gate-metrics > div').filter({has:page.getByText(metric,{exact:true})});
      const count = values[valueKey];
      if (valueKey==='policyEvents' && !['policy','combined'].includes(group)) {
        assert.equal(count,null);
        assert.equal(await entry.count(),0,`Unexpected event threshold in ${group}`);
      } else {
        const text = await entry.locator('dd').innerText();
        const threshold = assessment.thresholds[thresholdKey];
        if (count == null) assert.equal(text.trim(),`未知 / ${threshold}`);
        else assert.ok(hasRatio(text,count,threshold),`Wrong ${valueKey} in ${group}: ${text}`);
        if (count != null && values.shortfall?.[thresholdKey]) {
          textIncludes(text,`还差 ${values.shortfall[thresholdKey]}`,`Wrong ${valueKey} shortfall in ${group}`);
        }
      }
    }
  }
}

async function checkViewport(browser, width) {
  const page = await browser.newPage({viewport:{width,height:900}});
  page.setDefaultTimeout(100000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    const incoming = Promise.all([responseOf(page, observationEndpoint), responseOf(page, accountEndpoint)]);
    await page.goto(new URL('/workbench/#/',base).href,{waitUntil:'domcontentloaded',timeout:100000});
    const [observation, accounts] = await incoming;
    const milestones = page.getByRole('region',{name:'独立前瞻研究'});
    const timeline = milestones.getByRole('heading',{name:'研究时间表'});
    const gates = milestones.getByRole('heading',{name:'样本外检验门槛'});
    const accountPanel = page.getByRole('region',{name:'18 户前瞻模拟'});
    const agent = milestones.getByRole('link',{name:'Agent 同时点结果 · JSON'});
    await timeline.waitFor();
    await gates.waitFor();

    const archive = observation.firstQualifiedArchive;
    const assessment = observation.evaluation;
    const schedule = assessment.studySchedule;
    assert.equal(archive.date,dates.originOn);
    assert.equal(archive.midtermOn,dates.midtermOn);
    assert.equal(archive.finalOn,dates.finalOn);
    assert.equal(schedule.originOn,dates.originOn);
    assert.equal(schedule.firstHoldoutOn,dates.firstHoldoutOn);
    assert.equal(schedule.finalOn,dates.finalOn);
    assert.deepEqual(assessment.thresholds,{pairs:120,folds:2,policyEvents:20});
    const milestoneText = await milestones.innerText();
    for (const date of [archive.date, schedule.firstHoldoutOn, archive.midtermOn, archive.finalOn]) {
      textIncludes(milestoneText,date,'Missing study milestone date');
    }
    const yearWithoutCalendar = schedule.folds.find(fold=>!fold.calendarComplete)?.missingCalendarYear;
    if (schedule.calendarUpperBound===null && yearWithoutCalendar) {
      assert.match(milestoneText,new RegExp(`${yearWithoutCalendar}.*日历.*待核验`));
      assert.doesNotMatch(milestoneText,/最多容纳\s*0\s*个/);
    }
    if (schedule.phase==='initial_training') assert.match(milestoneText,/积累.*训练|初期训练/);

    const progressChecks = [
      ['采集并核验公开资料',observation.counts.qualified,observation.counts.expected],
      ['保存盘前模型输入',observation.decisionCounts.eligibleInputDays,observation.decisionCounts.expected],
      ['核算持有五日的结果',observation.labelCounts.ready,observation.labelCounts.due],
    ];
    for (const [label, count, total] of progressChecks) {
      const block = milestones.getByRole('listitem').filter({has:page.getByRole('heading',{name:label})});
      const progressText = await block.innerText();
      assert.ok(hasRatio(progressText,count,total),`Wrong denominator for ${label}: ${progressText}`);
    }

    await checkGates(page,milestones,assessment);

    const agentUrl = new URL(await agent.getAttribute('href'),base);
    assert.equal(agentUrl.pathname,observationEndpoint);
    assert.equal(agentUrl.searchParams.get('asOf'),observation.reportedAt);
    const pinned = await page.request.get(agentUrl.href,{timeout:100000});
    assert.equal(pinned.status(),200);
    const pinnedView = await pinned.json();
    assert.equal(pinnedView.reportedAt,observation.reportedAt);
    for (const key of ['firstQualifiedArchive','counts','decisionCounts','labelCounts','evaluation']) {
      assert.deepEqual(pinnedView[key],observation[key],`Pinned Agent data differ for ${key}`);
    }

    await accountPanel.getByText(/账户估值截至/).waitFor();
    const accountText = await accountPanel.innerText();
    textIncludes(accountText,accounts.asOf,'Missing separate account valuation date');
    textIncludes(accountText,dates.accountYear,'Missing original 12-month anniversary');
    assert.equal(accounts.anchorOn,'2026-11-05');
    assert.equal(accounts.milestones.find(item=>item.months===12).anniversary,dates.accountYear);
    assert.ok(!milestoneText.includes(dates.accountYear),'Original anniversary leaked into independent study card');
    assert.ok(!accountText.includes(dates.finalOn),'Independent study anniversary leaked into original account');
    const accountAgent = new URL(await accountPanel.getByRole('link',{name:/Agent.*JSON/}).getAttribute('href'),base);
    assert.equal(accountAgent.pathname,accountEndpoint);

    const bounds = await milestones.boundingBox();
    assert.ok(bounds && bounds.x>=0 && bounds.x+bounds.width<=width+1);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),'Page overflows horizontally');
    assert.deepEqual(errors,[]);
    const screenshot = output ? `research-milestones-${width}.png` : null;
    if (screenshot) await milestones.screenshot({path:join(output,screenshot)});
    return {
      source:'live_api', width, reportedAt:observation.reportedAt, archive, schedule, thresholds:assessment.thresholds,
      comparisons:assessment.comparisons, agentPath:agentUrl.pathname+agentUrl.search,
      collection:observation.counts, decisions:observation.decisionCounts, labels:observation.labelCounts,
      account:{asOf:accounts.asOf,anchorOn:accounts.anchorOn,year:dates.accountYear,valuationSessions:accounts.valuationSessions},
      screenshot, pageOverflow:false, pageErrors:errors,
    };
  } finally {
    await page.close();
  }
}

async function checkSyntheticStates(browser, live) {
  const confirmed = await fetch(new URL(live.agentPath,base));
  assert.equal(confirmed.status,200);
  const original = await confirmed.json();
  const scenarios = [
    {name:'waiting_archive', archiveState:'waiting', status:'awaiting_evaluation',
      label:'等待评估归档', phase:'initial_training', counts:()=>null},
    {name:'counts_reached_before_closeout', archiveState:'verified', status:'observation_in_progress',
      label:'数量达到门槛，继续观察', phase:'out_of_sample', counts:threshold=>threshold},
  ];
  const page = await browser.newPage({viewport:{width:390,height:900}});
  page.setDefaultTimeout(20000);
  let fixture;
  await page.route(url=>url.pathname===observationEndpoint && !url.search,route=>route.fulfill({json:fixture}));
  try {
    for (const scenario of scenarios) {
      fixture = structuredClone(original);
      const assessment = fixture.evaluation;
      assessment.archiveState = scenario.archiveState;
      assessment.status = scenario.status;
      assessment.studySchedule.phase = scenario.phase;
      for (const [group, values] of Object.entries(assessment.comparisons)) {
        for (const [,valueKey,thresholdKey] of definitions) {
          values[valueKey] = valueKey==='policyEvents' && !['policy','combined'].includes(group)
            ? null : scenario.counts(assessment.thresholds[thresholdKey]);
        }
        values.shortfall = null;
      }
      const address = new URL('/workbench/#/',base).href;
      if (page.url()===address) await page.reload({waitUntil:'domcontentloaded'});
      else await page.goto(address,{waitUntil:'domcontentloaded'});
      const milestones = page.getByRole('region',{name:'独立前瞻研究'});
      await milestones.getByText(scenario.label,{exact:true}).waitFor();
      await checkGates(page,milestones,assessment);
      assert.equal(await milestones.getByText('结题评估已核验',{exact:true}).count(),0);
    }
    return {source:'synthetic_fixtures',cases:scenarios.map(({name,label})=>({name,label}))};
  } finally {
    await page.close();
  }
}

if (output) await mkdir(output,{recursive:true});
const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
try {
  const live = await Promise.all([1440,390].map(width=>checkViewport(browser,width)));
  const evidence = {live,synthetic:await checkSyntheticStates(browser,live[0])};
  const json = JSON.stringify(evidence,null,2)+'\n';
  if (output) await writeFile(join(output,'browser.json'),json);
  process.stdout.write(json);
} finally {
  await browser.close();
}
