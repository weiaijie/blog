// Run from the ETF project root with Playwright and Chromium available.
// Pass --base, --day, --as-of and --register-due (both times require an offset),
// --current-api v8|v9, and --current-profile verified-YYYY-MM-DD.
// After collection pass --pair <prepared directory>/preparation.json.
// Once the v9 runtime responds, before its readback is registered, pass --runtime-only
// and --forward-baseline <JSON output captured before activating the v9 runtime>.
// After publication also pass --release <independent readback>/receipt.json.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile, realpath} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {dirname, relative, resolve, sep} from 'node:path';
import {parseArgs} from 'node:util';

const {values:opts}=parseArgs({options:{
  base:{type:'string'}, day:{type:'string'}, 'as-of':{type:'string'}, 'register-due':{type:'string'},
  'current-api':{type:'string'}, 'current-profile':{type:'string'}, pair:{type:'string'}, release:{type:'string'},
  'runtime-only':{type:'boolean'}, 'forward-baseline':{type:'string'},
}});
const {base,day,pair:pairFile,release:releaseFile}=opts;
const cutoff=opts['as-of'], due=opts['register-due'], version=opts['current-api'], profile=opts['current-profile'];
const runtimeOnly=opts['runtime-only']??false;
const funds=['159920','510300','511010','513500'];
const root='/api/v1/research/etf-expansion/';
const route='/workbench/#/etf-expansion';
const legacyReceipt='reports/2026-12-11-expansion-admission-ledger/live-v8.json';
const legacySha='3d04ee70d714d29394b8be46ac233e24409fd466d29b4b85fe6073f451d11091';
const hash=body=>createHash('sha256').update(body).digest('hex');
const timestamp=/^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,6}))?(Z|[+-]\d\d:\d\d)$/;
const isoDay=/^\d{4}-\d\d-\d\d$/;
function micros(value){
  const m=timestamp.exec(value);
  assert.ok(m,'Expected a timestamp with explicit offset: '+value);
  return BigInt(Date.parse(m[1]+m[3]))*1000n+BigInt((m[2]??'').padEnd(6,'0'));
}
function previous(value){
  const micro=micros(value)-1n;
  const ms=micro/1000n;
  return new Date(Number(ms)).toISOString().slice(0,23)+String(micro%1000n).padStart(3,'0')+'Z';
}
assert.ok(base && isoDay.test(day) && version && /^v[89]$/.test(version) &&
          profile?.startsWith('verified-') && isoDay.test(profile.slice(-10)),'Pass base, day, --as-of, --register-due, current-api and current-profile');
// The Agent validates whether its observation cutoff has arrived on the server clock.
micros(cutoff);
assert.ok(micros(due)>micros(day+'T17:30:00+08:00'));
assert.ok(!releaseFile || pairFile,'A published release requires the actual sealed pair.');
assert.ok(!runtimeOnly || (pairFile && version==='v9' && profile==='verified-'+day && !releaseFile
          && opts['forward-baseline']),
          'Runtime-only validation needs the actual sealed pair, v9, the prior forward baseline and no public release.');
const browserHostStartedAt=new Date().toISOString();

async function http(path,expected=200){
  const response=await fetch(new URL(path,base),{redirect:'error', cache:'no-store',signal:AbortSignal.timeout(20000)});
  assert.equal(response.status,expected,path);
  return Buffer.from(await response.arrayBuffer());
}
const options=code=>'/api/'+code+'/backtest/options';
const point=(name,asOf,selected)=>root+name+'?'+new URLSearchParams(selected?{day:selected,asOf}:{asOf});
const fetchPoint=async (name,asOf,selected)=>JSON.parse(await http(point(name,asOf,selected)));
function sameInstant(a,b){assert.equal(micros(a),micros(b));}
const zero=new Set(['upcoming','awaiting_receipt','failed','unsealed','not_captured']);
function withoutRegister(snapshot){
  assert.ok(zero.has(snapshot.phases.register.state));
  assert.equal(snapshot.phases.register.receipt,null);
  assert.equal(snapshot.phases.register.readyAt,null);
  assert.equal(snapshot.registerChecks,null);
  assert.ok(snapshot.attempts.every(item=>item.phase!=='register'||!item.scheduled||
    !(item.manifestSha256 && item.state==='evidence_collected')));
}
function admitted(snapshot){
  return Object.keys(snapshot.evidence.funds).filter(code=>snapshot.evidence.funds[code].admission==='admitted').sort();
}
function unchangedForwardPortfolio(market){
  return Object.fromEntries(['asOf','start','sessions','initial','curve'].map(key=>[key,market[key]]));
}
async function checkForward(){
  const baseline=opts['forward-baseline']
    ? JSON.parse(await readFile(opts['forward-baseline'])).forwardIsolation : null;
  if(opts['forward-baseline']) assert.ok(baseline,'The prior JSON does not include the forward-isolation controls.');
  const asOf=baseline?.asOf??cutoff;
  assert.ok(micros(asOf)<=micros(cutoff),'The forward baseline is after the requested cutoff.');
  const query='?'+new URLSearchParams({asOf});
  const [forwardBytes,observationBytes,marketBytes]=await Promise.all([
    http('/api/v1/research/forward-milestones'+query),
    http('/api/v1/research/observation'+query),
    http('/market-data.json'),
  ]);
  const forward=JSON.parse(forwardBytes), observation=JSON.parse(observationBytes), market=JSON.parse(marketBytes);
  const accounts=Object.keys(forward.progress).length;
  assert.equal(forward.realMoney,false);
  assert.equal(accounts,18);
  assert.equal(forward.githubReadback.status,'verified');
  assert.ok(forward.valuationSessions>0 && /^[a-f0-9]{64}$/.test(forward.checkpointSha256));
  assert.ok(observation.publicEvidence?.batchCount>0);
  assert.equal(market.sessions,market.curve.length);
  assert.equal(market.asOf,market.curve.at(-1)[0]);
  const account={through:forward.asOf,accounts,valuationSessions:forward.valuationSessions,
                 checkpointSha256:forward.checkpointSha256,sha256:hash(forwardBytes)};
  const independent={batches:observation.publicEvidence.batchCount,
                     publicEvidenceSha256:hash(JSON.stringify(observation.publicEvidence))};
  const liveMarket={through:market.asOf,valuationSessions:market.sessions,sha256:hash(marketBytes),
                    forwardPortfolioSha256:hash(JSON.stringify(unchangedForwardPortfolio(market)))};
  if(baseline){
    assert.deepEqual(account,baseline.account,'Original 18-account snapshot changed at its fixed cutoff.');
    assert.deepEqual(independent,baseline.independent,'Independent public observation changed at its fixed cutoff.');
    if(liveMarket.through===baseline.liveMarket.through)
      assert.deepEqual(liveMarket,baseline.liveMarket,'Live forward market or account changed without adding a session.');
  }
  return {proof:{asOf,account,independent,liveMarket,priorBytesMatched:Boolean(baseline),
                 sameLiveMarketCutoff:baseline?liveMarket.through===baseline.liveMarket.through:null},market};
}
async function readPair(path){
  const body=await readFile(path);
  const prepared=JSON.parse(body);
  assert.equal(prepared.status,'prepared');
  assert.equal(prepared.day,day);
  assert.equal(prepared.completeScheduledPair,true);
  assert.equal(prepared.researchAdmission,false);
  assert.ok(micros(prepared.asOf)<=micros(cutoff),'The evidence preparation is after the requested cutoff.');
  const staged=await realpath(resolve(dirname(path),'project'));
  for(const [name,expected] of Object.entries(prepared.fileSha256)){
    const target=await realpath(resolve(staged,name));
    assert.ok(target.startsWith(staged+sep),'Prepared file is outside staging project: '+relative(staged,target));
    assert.equal(hash(await readFile(target)),expected,name);
  }
  for(const phase of ['close','register']){
    const chosen=prepared.phases[phase], proof=prepared.comparisons[phase];
    assert.equal(chosen.state,'captured');
    assert.equal(proof.day,day);
    assert.equal(proof.scheduled,true);
    assert.equal(proof.readyAt,chosen.readyAt);
    assert.equal(prepared.fileSha256['data/snapshots/'+chosen.receipt+'/manifest.json'],proof.receiptManifestSha256);
  }
  assert.ok(micros(prepared.phases.register.readyAt)>=micros(due));
  sameInstant(prepared.phases.register.dueAt,due);
  return {prepared,sha256:hash(body)};
}
const pair=pairFile ? await readPair(pairFile) : null;
const close=pair?.prepared.phases.close;
const registration=pair?.prepared.phases.register;
const ready=registration?.readyAt;
const [dayState,statusState,legacyBytes]=await Promise.all([
  fetchPoint('day',cutoff,day),fetchPoint('status',cutoff),readFile(legacyReceipt),
]);
assert.equal(dayState.day,day);
assert.equal(dayState.phases.close.state,'captured');
sameInstant(dayState.phases.register.dueAt,due);
assert.equal(hash(legacyBytes),legacySha);
const legacy=JSON.parse(legacyBytes);
const v8=await http(options('v8'));
assert.equal(hash(v8),legacy.bodySha256);
const control=await fetchPoint('day',cutoff,legacy.through);
assert.equal(control.evidence.benchmarkAdmission,'admitted');
assert.deepEqual(admitted(control),funds);
assert.ok(control.attempts.some(item=>item.phase==='register') && control.attempts.every(item=>!item.scheduled));
const latest=await http(options(version));
assert.equal(JSON.parse(latest).dataVersion,profile);
assert.equal(JSON.parse(latest).last,profile.slice(-10));
const {proof:forwardIsolation,market:originalMarket}=await checkForward();

const snapshots=new Map([[cutoff,{status:statusState,day:dayState}]]);
async function remember(asOf, label){
  if(!snapshots.has(asOf)) snapshots.set(asOf,{status:await fetchPoint('status',asOf),day:await fetchPoint('day',asOf,day),label});
  return snapshots.get(asOf);
}
const pendingAt=micros(cutoff)<micros(due)?cutoff:previous(due);
const pendingSnapshot=await remember(pendingAt,'beforeScheduled');
const pending=pendingSnapshot.day;
assert.equal(pendingSnapshot.status.scheduledPairs,0);
assert.equal(pendingSnapshot.status.tradingDaysInWindow,0);
assert.equal(pending.phases.register.state,'upcoming');
withoutRegister(pending);
assert.deepEqual(admitted(pending),[]);
let release=null, runtime=null;
if(pair){
  const before=(await remember(previous(ready),'beforeReceipt')).day;
  withoutRegister(before);
  assert.deepEqual(admitted(before),[]);
  const at=(await remember(ready,'atReceipt')).day;
  for(const [phase,expected] of [['close',close],['register',registration]]){
    assert.deepEqual(at.phases[phase],expected,phase+' differs from sealed timed receipt');
    const matching=at.attempts.find(item=>item.id===expected.receipt);
    assert.equal(matching?.scheduled,true);
    assert.equal(matching?.manifestSha256,pair.prepared.comparisons[phase].receiptManifestSha256);
  }
  assert.deepEqual(at.registerChecks,pair.prepared.comparisons.register.registrationChecks);
  assert.equal(at.evidence.scheduledPrices,pair.prepared.comparisons.close.priceAgreement);
  assert.equal(at.evidence.fundCount,pair.prepared.comparisons.close.funds);
  assert.equal(at.registerChecks.szseRegisterState,'unknown');
  assert.equal(at.registerChecks.absenceProvesNoSuspensions,false);
  assert.equal(at.evidence.funds['159920'].registration,'unknown');
  assert.deepEqual(admitted(at),[]);
  assert.equal(statusState.firstScheduledDay,day);
  assert.ok(statusState.scheduledPairs>=1);
  assert.deepEqual(dayState.phases.register,registration);
}
if(releaseFile){
  const bytes=await readFile(releaseFile);
  release=JSON.parse(bytes);
  assert.ok(micros(ready)<micros(release.observedAt) && micros(release.observedAt)<=micros(cutoff));
  assert.equal(release.httpStatus,200);
  assert.equal(release.source,options(version));
  assert.equal(version,'v9');
  assert.equal(release.profile,profile);
  assert.equal(release.through,day);
  assert.deepEqual(release.addedSessions,[day]);
  assert.deepEqual(release.fundCodes,funds);
  const originalResponse=await readFile(resolve(dirname(releaseFile),'response.body'));
  assert.equal(hash(originalResponse),release.bodySha256);
  assert.deepEqual(latest,originalResponse);
  assert.deepEqual(admitted((await remember(previous(release.observedAt),'beforeV9Readback')).day),[]);
  const at=(await remember(release.observedAt,'atV9Readback')).day;
  assert.equal(at.evidence.benchmarkAdmission,'admitted');
  assert.deepEqual(admitted(at),funds);
  for(const code of funds) assert.equal(at.evidence.funds[code].admissionVersion,profile);
  assert.equal(at.evidence.funds['159920'].registration,'unknown');
} else if(runtimeOnly){
  const liveDay=JSON.parse(await http(root+'day?'+new URLSearchParams({day})));
  assert.deepEqual(liveDay.phases.register,registration);
  for(const snapshot of [dayState,liveDay]){
    assert.equal(snapshot.evidence.benchmarkAdmission,'unreviewed');
    assert.equal(snapshot.evidence.publishedAdmission,null);
    assert.deepEqual(admitted(snapshot),[]);
    for(const code of funds) assert.ok(!Object.hasOwn(snapshot.evidence.funds[code],'admissionVersion'));
  }
  const running=JSON.parse(latest);
  assert.deepEqual([...running.symbols].sort(),funds);
  assert.equal(running.evidence.through,day);
  const [oldMarket,newMarket]=await Promise.all(['v8','v9'].map(
    async code=>JSON.parse(await http('/api/'+code+'/market-data'))));
  assert.equal(oldMarket.researchDataVersion,legacy.profile);
  assert.equal(newMarket.researchDataVersion,profile);
  for(const code of funds){
    assert.equal(oldMarket.coverage[code].quoteThrough,legacy.through);
    assert.equal(newMarket.coverage[code].quoteThrough,day);
    assert.equal(newMarket.candles[code].at(-1)[0],day);
  }
  for(const market of [oldMarket,newMarket])
    assert.deepEqual(unchangedForwardPortfolio(market),unchangedForwardPortfolio(originalMarket),
                     'Research version changed the original forward portfolio.');
  const api='/api/v9/backtest/';
  const defaults=[['method-windows',running.methodWindowsDefaults],['technical-factors',running.technicalFactorsDefaults]];
  const defaultReports=await Promise.all(defaults.map(async ([operation,parameters])=>{
    assert.equal(parameters.end,day);
    const bytes=await http(api+operation+'?'+new URLSearchParams(parameters));
    const report=JSON.parse(bytes);
    assert.deepEqual(report.parameters,parameters);
    assert.equal(report.dataVersion,profile);
    assert.equal(report.admittedThrough,day);
    return {operation,sha256:hash(bytes)};
  }));
  const comparisonBytes=await http(api+'data-change');
  const comparison=JSON.parse(comparisonBytes);
  assert.equal(comparison.oldThrough,legacy.through);
  assert.deepEqual(comparison.newSessions,[day]);
  assert.equal(comparison.scenarios.length,11);
  const matured=comparison.scenarios.flatMap(row=>Object.values(row.periods)).reduce((sum,row)=>sum+row.addedMaturities,0);
  assert.equal(matured,22);
  const halt=comparison.controls.find(row=>row.scenario==='market-sp500');
  assert.ok(halt,'The runtime comparison lacks the documented opening-halt control.');
  const detail=JSON.parse(await http(api+'data-change-detail?'+new URLSearchParams({case:halt.case})));
  const blocked=detail.actual.frames.at(-1).orders.find(order=>order.symbol==='513500' && order.reason==='opening_halt');
  assert.equal(blocked.requested,halt.order.requested);
  assert.equal(blocked.filled,0);
  assert.equal(detail.counterfactual.effect,halt.endingEffect);
  runtime={profile,through:day,optionsSha256:hash(latest),funds,publishedAdmission:null,forwardPortfolioMatched:true,
           defaultReports,comparisonSha256:hash(comparisonBytes),matured,openingHaltDetailMatched:true};
} else {
  assert.equal(version,'v8');
  await http(options('v9'),404);
  assert.deepEqual(admitted(dayState),[]);
}

const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_PACKAGE??'playwright');
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_BROWSER_EXECUTABLE});
const chromiumVersion=browser.version();
const layouts=[];
const browserProfile=runtimeOnly?legacy.profile:profile;
const expectedLabel={captured:'已收证据',upcoming:'未到时点',awaiting_receipt:'待回执',
  failed:'失败',unsealed:'待封存',not_captured:'缺采集回执'};
const show=(area,value)=>area.getByText(value,{exact:true}).waitFor({state:'visible'});
try {
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900},isMobile:width<600,hasTouch:width<600});
    const checked=[];
    try{
      const liveResponse=page.waitForResponse(response=>new URL(response.url()).pathname===root+'status');
      await page.goto(new URL(route,base).href,{waitUntil:'domcontentloaded'});
      const latestStatus=await (await liveResponse).json();
      const statusPanel=page.getByRole('region',{name:'交易日运行验收'});
      await show(statusPanel,latestStatus.tradingDaysInWindow+' / '+latestStatus.targetTradingDays);
      const latestLink=await statusPanel.getByRole('link',{name:'Agent 运行回执 JSON'}).getAttribute('href');
      assert.equal(hash(JSON.stringify(await fetch(new URL(latestLink,base)).then(r=>r.json()))),
                   hash(JSON.stringify(latestStatus)), 'Live status Agent link did not match');
      for(const [asOf,evidence] of snapshots){
        const s=evidence.status, d=evidence.day;
        const active=s.latestScheduledSession;
        assert.equal(active?.day,day,'The requested session is not the latest at this cutoff');
        for(const key of ['phases','evidence','closeChecks','registerChecks']) assert.deepEqual(active[key],d[key],key);
        // Pin the existing live UI to a real publicly returned historical Agent response.
        const matches=url=>url.pathname===root+'status';
        await page.route(matches,r=>r.fulfill({json:s}));
        try{
          await page.reload({waitUntil:'domcontentloaded'});
          const panel=page.getByRole('region',{name:'交易日运行验收'});
          const section=panel.getByRole('region',{name:day+' 定时取证',exact:true});
          const count=panel.getByText(s.tradingDaysInWindow+' / '+s.targetTradingDays,{exact:true});
          await count.waitFor({state:'visible'});
          const register=d.phases.register;
          const clock=section.locator('.phase-clock').nth(1);
          assert.equal(await clock.locator('time').first().getAttribute('datetime'),register.dueAt);
          if(register.readyAt){
            await show(clock,register.receipt);
            assert.equal(await clock.locator('time').nth(1).getAttribute('datetime'),register.readyAt);
            await section.getByText('跨日停复牌登记明细',{exact:true}).click();
            await show(section,'深市基金逐日登记覆盖仍未知。');
          }else{
            assert.equal(await clock.locator('time').count(),1);
            assert.equal(await section.getByText('跨日停复牌登记明细',{exact:true}).count(),0);
          }
          const label=expectedLabel[register.state]+(register.coverage==='partial'?' · 部分来源':'');
          await section.getByText('跨日登记 '+label+'。',{exact:false}).waitFor({state:'visible'});
          await section.getByText(day+' 逐基金覆盖与准入',{exact:true}).click();
          const rows=section.getByRole('region',{name:day+' 逐基金证据与准入'});
          const shenzhen=rows.getByRole('row').filter({hasText:'159920'});
          if(register.readyAt) await show(shenzhen,'覆盖未知');
          if(register.state==='upcoming') await show(shenzhen,'待登记回执');
          assert.equal(await rows.locator('tbody tr').count(),d.evidence.fundCount);
          assert.equal(await rows.getByText('已准入',{exact:true}).count(),admitted(d).length);
          const link=await section.getByRole('link',{name:'Agent 当日证据 JSON'}).getAttribute('href');
          const same=await fetch(new URL(link,base)).then(r=>r.json());
          assert.equal(hash(JSON.stringify(same)),hash(JSON.stringify(d)),'Pinned day Agent link did not match');
          const overflow=await page.evaluate(()=>[innerWidth,document.documentElement.scrollWidth,document.body.scrollWidth]);
          assert.deepEqual(overflow,[width,width,width]);
          checked.push({asOf,state:register.state,scheduledPairs:s.scheduledPairs,benchmark:d.evidence.benchmarkAdmission,
                        observedRegister:register.readyAt,linkedAgentMatched:true});
        }finally{
          await page.unroute(matches);
        }
      }
      await page.goto(new URL('/workbench/#/research',base).href,{waitUntil:'domcontentloaded'});
      const chooser=page.locator('select[name="replay-dataset"]');
      await chooser.waitFor({state:'visible'});
      assert.equal(await chooser.inputValue(),browserProfile);
      assert.equal(await page.locator('input[name="replay-end"]').getAttribute('max'),browserProfile.slice(-10));
      assert.equal(await chooser.locator('option[value="verified-'+day+'"]').count(),release?1:0);
      await chooser.selectOption(legacy.profile);
      assert.equal(await page.locator('input[name="replay-end"]').getAttribute('max'),legacy.through);
      layouts.push({width,checked,liveStatusClock:latestStatus.observedAt,liveStatusAgentMatched:true,
                    modelProfile:browserProfile,oldV8Selectable:true});
    }finally{
      await page.close();
    }
  }
}finally{
  await browser.close();
}
console.log(JSON.stringify({
  status:release?'publishedVerified':runtime?'runtimeVerified':'waiting',
  waitingFor:release?null:pair?'recordedV9Publication':'sealedScheduledRegistration',
  day,cutoff,registerDue:due,browserHostStartedAt,browserHostFinishedAt:new Date().toISOString(),chromium:chromiumVersion,
  pairSha256:pair?.sha256??null,registerState:dayState.phases.register.state,registerReceipt:dayState.phases.register.receipt,
  releaseReadback:release?.observedAt??null,profile,runtime,forwardIsolation,byWidth:layouts,
  v8Control:{day:legacy.through,sha256:hash(v8),manualAttempts:control.attempts.length,scheduledPair:false},
},null,2));
