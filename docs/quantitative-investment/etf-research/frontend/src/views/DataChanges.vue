<script setup lang="ts">
import {ref,computed,nextTick,onBeforeUnmount,watch} from 'vue';
import {getJson,download} from '../state';
import {money,pct,apiUrl,v9Enabled,type Decimal,type Replay,type Point,type Attribution,type Gap} from '../domain';
import Chart from '../components/Chart.vue';import DayDetail from '../components/DayDetail.vue';import AttributionTable from '../components/AttributionTable.vue';
interface Metrics{count:number;profitable:number;reached:number;worstPnl:Decimal;profitRate:Decimal;targetRate:Decimal;worstStart:string;worstEnd:string;worstCase:string}
interface WindowDrawdown{max_drawdown:Decimal;peak:string|null;trough:string|null;recovery:string|null;trough_to_recovery_sessions:number|null;observed_since_trough_sessions:number|null}
interface NewWindow{start:string;end:string;pnl:Decimal;annualized_return:Decimal;case:string;haltEffectPnl:Decimal;blockedOrders:number;withoutHaltAnnualizedReturn?:Decimal;haltTargetDelta?:number;drawdown?:WindowDrawdown|null}
interface Period{before:Metrics;after:Metrics;delta:Metrics;sampleEffect:Metrics;haltEffect:Metrics;addedMaturities:number;oldMaturitiesUnchanged:number;haltChangedWindows:number;newWindows:NewWindow[]}
interface Scenario{id:string;label:string;group:string;start:string;periods:Record<string,Period>;newHaltBlockedOrders:number}
interface Control{case:string;label:string;order:{day:string;signal:string;requested:number;filled:number};closeEffect:Decimal;endingEffect:Decimal}
interface Report{controls?:Control[];haltNotices?:{date:string;url:string}[];oldThrough:string;newThrough:string;newSessions:string[];capital:string;openingHalts:string[];openingHaltBreakdown?:{day:string;symbol:string;blockedOrders:number}[];scenarios:Scenario[];controlCase?:string;notes:string[]}
interface Detail{case:{start:string;end:string;kind:string};scenario:{label:string};actual:Replay;counterfactual:null|{effect:Decimal;curve:Point[];orders:unknown[];contribution:Attribution;dailyGap:Gap;assumption:string}}
const versions = {
  nov12:{path:'/changes',endpoint:'/api/v2/backtest/data-change',oldThrough:'2026-10-30',newThrough:'2026-11-12',sessions:9,link:'查看11月12日版对比'},
  nov20:{path:'/changes/nov20',endpoint:'/api/v3/backtest/data-change',oldThrough:'2026-11-12',newThrough:'2026-11-20',sessions:6,link:'查看11月20日版对比'},
  dec10:{path:'/changes/dec10',endpoint:'/api/v8/backtest/data-change',oldThrough:'2026-12-09',newThrough:'2026-12-10',sessions:1,link:'12月9日 → 12月10日对比'},
  dec11:{path:'/changes/dec11',endpoint:'/api/v9/backtest/data-change',oldThrough:'2026-12-10',newThrough:'2026-12-11',sessions:1,link:'12月10日 → 12月11日对比'},
  'nov20-dec10':{path:'/changes/nov20-dec10',endpoint:'/api/v8/backtest/data-change-from-nov20',
    oldThrough:'2026-11-20',newThrough:'2026-12-10',sessions:14,link:'11月20日 → 12月10日对比'},
} as const;
const props=withDefaults(defineProps<{version?:keyof typeof versions}>(),{version:'nov12'});
const version=computed(()=>versions[props.version]);
const endpoint=computed(()=>version.value.endpoint);
const report=ref<Report>(),group=ref('domestic'),year=ref('1'),selected=ref(''),detail=ref<Detail>(),day=ref(''),detailUrl=ref(''),error=ref(''),busy=ref(false);
const oldThrough=computed(()=>report.value?.oldThrough??version.value.oldThrough);
const newThrough=computed(()=>report.value?.newThrough??version.value.newThrough);
const newSessions=computed(()=>report.value?.newSessions.length??version.value.sessions);
const matureCounts=computed(()=>report.value?.scenarios.reduce((counts,s)=>{
  counts.one+=s.periods['1']?.addedMaturities??0;
  counts.two+=s.periods['2']?.addedMaturities??0;
  counts.blocked+=s.newHaltBlockedOrders;
  return counts;
},{one:0,two:0,blocked:0}));
const thresholdEffects=computed(()=>report.value?.scenarios.flatMap(s=>
  Object.entries(s.periods).map(([years,p])=>({scenario:s,years,delta:p.haltEffect.reached,
    windows:p.newWindows.filter(w=>w.haltTargetDelta)})).filter(effect=>effect.delta!==0||effect.windows.length))??[]);
let controller:AbortController|undefined,generation=0;
const detailHeading=ref<HTMLHeadingElement>();
const rows=computed(()=>report.value?.scenarios.filter(s=>s.group===group.value)||[]);
const scenario=computed(()=>rows.value.find(s=>s.id===selected.value));const period=computed(()=>scenario.value?.periods[year.value]);
const hasWindowDrawdown=computed(()=>period.value?.newWindows.some(window=>window.drawdown!=null)??false);
function clear(){generation++;controller?.abort();detail.value=undefined;detailUrl.value='';busy.value=false;error.value='';}
watch([group,year],()=>{clear();selected.value=rows.value[0]?.id||'';});onBeforeUnmount(clear);
async function load(){clear();const run=generation;controller=new AbortController();busy.value=true;try{const data=await getJson<Report>(endpoint.value,controller.signal);if(run!==generation)return;report.value=data;selected.value=data.scenarios.find(s=>s.group===group.value)!.id;}catch(e){if(run===generation)error.value=(e as Error).message;}finally{if(run===generation)busy.value=false;}}
watch(endpoint,()=>{report.value=undefined;selected.value='';void load();},{immediate:true});
function select(id:string){clear();selected.value=id;}
async function openCase(id:string){
 clear();const run=generation;controller=new AbortController();busy.value=true;
 try{
  const url=apiUrl(endpoint.value+'-detail',{case:id}),data=await getJson<Detail>(url,controller.signal);
  if(run!==generation)return;
  detail.value=data;detailUrl.value=url;
  const haltedFrames=data.actual.frames.filter(f=>f.orders.some(o=>o.reason==='opening_halt'));
  day.value=haltedFrames.find(f=>report.value?.openingHalts.includes(f.date))?.date
    ||haltedFrames[0]?.date||data.actual.frames.at(-1)!.date;
  await nextTick();
  if(run===generation){
   detailHeading.value?.focus({preventScroll:true});
   detailHeading.value?.scrollIntoView({block:'start'});
  }
 }catch(e){if(run===generation)error.value=(e as Error).message;}finally{if(run===generation)busy.value=false;}
}
async function openThresholdWindow(s:Scenario,years:string,id:string){
 group.value=s.group;year.value=years;
 await nextTick();
 select(s.id);
 await openCase(id);
}
const frames=computed(()=>detail.value?.actual.frames||[]);const frame=computed(()=>frames.value.find(f=>f.date===day.value));const previous=computed(()=>frames.value[frames.value.findIndex(f=>f.date===day.value)-1]);
const gapDay=computed(()=>detail.value?.counterfactual?.dailyGap.days.find(r=>r.date===day.value));
const lines=computed(()=>{
 const curves:Array<{label:string;color:string;points:Point[]}>=[{label:'按公告限制执行',color:'#237764',points:frames.value}];
 if(detail.value?.counterfactual)curves.push({label:'假设忽略新增停牌',color:'#b66632',points:detail.value.counterfactual.curve});
 return curves.flatMap(c=>[{label:c.label+' 权益',color:c.color,pane:0,points:c.points.map(p=>({date:p.date,value:+p.equity}))},{label:c.label+' 回撤%',color:c.color,pane:1,points:c.points.map(p=>({date:p.date,value:100*+p.drawdown}))}]);
});
const signed=(x:Decimal)=>Number(x)>0?'+'+money(x):money(x);
const countDelta=(x:number)=>x>0?'+'+x:String(x);
const monthDay=(date:string)=>Number(date.slice(5,7))+'月'+Number(date.slice(8,10))+'日';
const precisePct=(value:Decimal)=>(100*Number(value)).toFixed(6)+'%';
</script>
<template>
 <div class="page-title">
  <div>
   <h1>新增{{newSessions}}{{props.version==='nov12'?'天':'个交易日'}}，结果改变了什么</h1>
   <p>{{monthDay(oldThrough)}}版 → {{monthDay(newThrough)}}版。每个账户从{{money(report?.capital??'100000')}}元开始，使用基准费用。</p>
   <nav class="version-links" aria-label="数据版本对比">
    <template v-for="(item,key) in versions" :key="item.path">
     <RouterLink v-if="item.path!==version.path&&(key!=='dec11'||v9Enabled)" :to="item.path">{{item.link}}</RouterLink>
    </template>
   </nav>
  </div>
  <el-button v-if="report" @click="download('etf-comparison-'+report.oldThrough+'--'+report.newThrough+'.json',report)">导出对比</el-button>
 </div>
 <el-alert v-if="error" :title="error" type="error" :closable="false"/><p v-if="busy" role="status">正在核对账目与交易记录…</p><el-button v-if="!report&&!busy" @click="load">重新加载</el-button>
 <template v-if="report">
 <section v-if="props.version==='nov12'" class="panel"><h2>为什么多因子新增3次达标，一次建仓没有？</h2><p>把9个新增两年窗口逐一配对，核对股票、国债、分红及交易成本。</p><RouterLink to="/changes/attribution">打开9个两年窗口归因 →</RouterLink></section>
 <section class="panel">
  <h2>满期样本与开盘停牌</h2>
  <p v-if="matureCounts">合计新增 {{matureCounts.one}} 个一年窗口、{{matureCounts.two}} 个两年窗口。新增满期窗口共 {{matureCounts.blocked}} 笔订单因新增开盘停牌受阻，逐组差额见下表。</p>
  <p v-if="report.openingHalts.length">标普 ETF 新增开盘停牌 {{report.openingHalts.length}} 日，{{report.openingHalts.join('、')}}。</p>
  <p v-for="day in report.openingHaltBreakdown" :key="day.day+day.symbol">满期拦单 {{day.day}} · ETF {{day.symbol}} · {{day.blockedOrders}} 笔。</p>
  <div v-for="effect in thresholdEffects" :key="effect.scenario.id+'-'+effect.years" class="threshold-effect">
   <p>{{effect.scenario.label}} · {{effect.years}} 年窗口的年化达标次数受停牌规则影响 {{countDelta(effect.delta)}} 次。</p>
   <div v-for="window in effect.windows" :key="window.case" class="actions">
    <button class="text-button" :disabled="busy" @click="openThresholdWindow(effect.scenario,effect.years,window.case)">查看达标变化窗口 {{window.start}} 至 {{window.end}}</button>
    <span v-if="window.withoutHaltAnnualizedReturn!==undefined" class="muted">按公告 {{precisePct(window.annualized_return)}}，假设取消新增停牌 {{precisePct(window.withoutHaltAnnualizedReturn)}}</span>
   </div>
  </div>
  <a :href="endpoint" target="_blank" rel="noopener">Agent：版本对比JSON</a>
 </section>
 <section class="panel"><div class="actions"><label>比较范围<select v-model="group"><option value="domestic">七种境内模型 · 2019-03-20起</option><option value="markets">四组跨市场基准 · 2022-03-30起</option></select></label><label>持有期限<select v-model="year"><option value="1">1年</option><option value="2">2年</option></select></label></div>
 <p class="muted">{{group==='domestic'?'沪深300与国债：一次建仓、分三批建仓后持有；趋势/因子按原规则交易。':'四组均股债50/50，按月再平衡；三市场组将股票仓位等分。为避开标普拆分断点，起点为2022-03-30。'}} 两个范围的起点不同，不直接比较总次数。</p>
 <div class="table-scroll" tabindex="0"><table class="change-table"><thead><tr><th>模型 / 组合</th><th>满期次数<br>旧 → 新（变化）</th><th>赚钱次数<br>旧 → 新（变化）</th><th>年化≥4%次数<br>旧 → 新（变化）</th><th>最差盈亏（元）<br>旧 → 新（变化）</th><th>停牌规则影响<br>赚钱 / 达标 / 最差</th></tr></thead><tbody><tr v-for="s in rows" :key="s.id"><th><button class="text-button" :aria-pressed="selected===s.id" @click="select(s.id)">{{s.label}}</button></th><td>{{s.periods[year]!.before.count}} → {{s.periods[year]!.after.count}}<br>（{{countDelta(s.periods[year]!.delta.count)}}）</td><td>{{s.periods[year]!.before.profitable}} → {{s.periods[year]!.after.profitable}}<br>（{{countDelta(s.periods[year]!.delta.profitable)}}）<br><small>{{pct(s.periods[year]!.before.profitRate)}} → {{pct(s.periods[year]!.after.profitRate)}}</small></td><td>{{s.periods[year]!.before.reached}} → {{s.periods[year]!.after.reached}}<br>（{{countDelta(s.periods[year]!.delta.reached)}}）<br><small>{{pct(s.periods[year]!.before.targetRate)}} → {{pct(s.periods[year]!.after.targetRate)}}</small></td><td>{{money(s.periods[year]!.before.worstPnl)}} → {{money(s.periods[year]!.after.worstPnl)}}<br>（{{signed(s.periods[year]!.delta.worstPnl)}}）<br><small v-if="Number(s.periods[year]!.after.worstPnl)>0">最差一期仍盈利</small></td><td>{{countDelta(s.periods[year]!.haltEffect.profitable)}} / {{countDelta(s.periods[year]!.haltEffect.reached)}} / {{signed(s.periods[year]!.haltEffect.worstPnl)}}元</td></tr></tbody></table></div></section>
 <section v-if="scenario&&period" class="panel"><h2>{{scenario.label}} · 新到期的{{year}}年窗口</h2><p>旧有{{period.oldMaturitiesUnchanged}}期结果不变，新增{{period.addedMaturities}}期。赚钱次数变化={{countDelta(period.sampleEffect.profitable)}}（样本）+{{countDelta(period.haltEffect.profitable)}}（停牌规则）；达标次数同样为{{countDelta(period.sampleEffect.reached)}}+{{countDelta(period.haltEffect.reached)}}。</p>
 <div class="table-scroll" tabindex="0">
  <table class="new-window-table">
   <thead><tr><th scope="col">新到期窗口</th><th scope="col">净盈亏（元）</th><th scope="col">年化收益</th><th scope="col">新增停牌阻断订单</th><th scope="col">停牌条件差额（元）</th>
    <template v-if="hasWindowDrawdown"><th scope="col">最大收盘回撤</th><th scope="col">前高和谷底</th><th scope="col">恢复到前高</th></template>
   </tr></thead>
   <tbody>
    <tr v-for="w in period.newWindows" :key="w.case">
     <th scope="row"><button class="text-button" :disabled="busy" @click="openCase(w.case)">{{w.start}} 至 {{w.end}}</button></th>
     <td>{{money(w.pnl)}}</td><td>{{pct(w.annualized_return)}}</td><td>{{w.blockedOrders}}</td><td>{{signed(w.haltEffectPnl)}}</td>
     <template v-if="hasWindowDrawdown">
      <td>{{w.drawdown && Number(w.drawdown.max_drawdown)===0 ? '无回撤' : pct(w.drawdown?.max_drawdown)}}</td>
      <td v-if="w.drawdown?.peak && w.drawdown?.trough" class="window-dates">
       <span>前高 <time :datetime="w.drawdown.peak">{{w.drawdown.peak}}</time></span>
       <span>谷底 <time :datetime="w.drawdown.trough">{{w.drawdown.trough}}</time></span>
      </td>
      <td v-else>—</td>
      <td class="window-dates">
       <template v-if="w.drawdown && Number(w.drawdown.max_drawdown)<0">
        <template v-if="w.drawdown.recovery">
         <time :datetime="w.drawdown.recovery">{{w.drawdown.recovery}}</time>
         <small v-if="w.drawdown.trough_to_recovery_sessions!==null">谷后 {{w.drawdown.trough_to_recovery_sessions}} 个交易日</small>
        </template>
        <template v-else>
         <span>到期未恢复</span>
         <small v-if="w.drawdown.observed_since_trough_sessions!==null">谷后观察 {{w.drawdown.observed_since_trough_sessions}} 个交易日</small>
        </template>
       </template>
       <span v-else>—</span>
      </td>
     </template>
    </tr>
   </tbody>
  </table>
 </div>
 <div class="actions"><el-button :disabled="busy" @click="openCase(period.before.worstCase)">打开旧最差一期</el-button><el-button :disabled="busy" @click="openCase(period.after.worstCase)">打开新最差一期</el-button></div><p class="muted">旧最差：{{period.before.worstStart}} 至 {{period.before.worstEnd}}；新最差：{{period.after.worstStart}} 至 {{period.after.worstEnd}}。最小值可能对应不同账户，差额不解释为同一账户延长持有期的盈亏。</p></section>
 <section v-if="report.controls?.length" class="panel"><h2>{{props.version==='nov20-dec10'?'未满期的开盘拦单诊断':'标普停牌拦了哪些开盘单'}}</h2><p>以下为在停牌前一交易日新开的独立模拟账户，持有至{{monthDay(newThrough)}}，尚未满一年。</p>
 <p v-if="props.version==='nov20-dec10'">短期账户持有期间可能经过其余停牌日。假设账户只放开这次新增的 {{report.openingHalts.length}} 日开盘停牌，继续按原规则计算剩余交易。</p>
 <div class="table-scroll" tabindex="0"><table><thead><tr><th>开盘日 / 组合</th><th>信号日</th><th>标普买入申请 / 成交（份）</th><th>当日收盘权益差（元）</th><th>{{monthDay(newThrough)}}权益差（元）</th></tr></thead><tbody><tr v-for="c in report.controls" :key="c.case"><th><button class="text-button" :disabled="busy" @click="openCase(c.case)">{{c.order.day}} · {{c.label}}</button></th><td>{{c.order.signal}}</td><td>{{c.order.requested}} / {{c.order.filled}}</td><td>{{signed(c.closeEffect)}}</td><td>{{signed(c.endingEffect)}}</td></tr></tbody></table></div>
 <p>权益差等于按公告拦单的账户权益减去假设按日线开盘价成交的账户权益。日线开盘价可能来自复牌后的首笔成交，假设时点的真实成交价和成交量未知。点击组合可查两条权益曲线、分红和费用。</p>
 <div class="actions"><a v-for="n in report.haltNotices" :key="n.url" :href="n.url" target="_blank" rel="noopener">{{n.date}} 停牌公告 ↗</a></div></section>
 <section v-else-if="report.controlCase" class="panel"><h2>停牌拦单案例</h2><p>打开11月2日开始的一次建仓案例，比较11月3日按公告拒绝买入与假设按日线开盘价成交的账目。</p><el-button :disabled="busy" @click="openCase(report.controlCase!)">查看停牌拦单对照（未满一年）</el-button><p class="muted">该案例单列于一年和两年满期统计之外。日线开盘价可能来自复牌后的首笔成交，假设时点的真实成交价和成交量未知。</p></section>
 <section v-if="detail" class="panel"><div class="section-head"><h2 ref="detailHeading" tabindex="-1">{{detail.scenario.label}} · 区间核对</h2><a :href="detailUrl" target="_blank" rel="noopener">Agent：区间明细JSON</a></div><p>{{detail.case.start}} 至 {{detail.case.end}}，{{detail.actual.parameters.capital}}元。{{detail.case.kind==='diagnostic'?'此账户用于短区间规则诊断。':''}}</p>
 <p v-if="detail.counterfactual">按公告执行 减 假设忽略新增停牌：{{signed(detail.counterfactual.effect)}}元。{{detail.counterfactual.assumption}}</p>
 <Chart :lines="lines" :height="440" label="同区间权益（元）与回撤（%）；假设曲线仅用于规则敏感性诊断" @select="date=>day=date"/>
 <label>核对交易日<select v-model="day"><option v-for="f in frames" :key="f.date">{{f.date}}</option></select></label>
 <DayDetail v-if="frame" :frame="frame" :previous="previous"/>
 <template v-if="detail.counterfactual"><h3>整个区间的条件差额</h3><AttributionTable :data="detail.counterfactual.contribution"/><h3>{{day}} 当日条件差额 {{signed(gapDay?.change||0)}}元</h3><AttributionTable v-if="gapDay" :data="gapDay"/></template>
 </section>
 <section class="panel"><h2>核对口径</h2><ul><li v-for="note in report.notes" :key="note">{{note}}</li></ul></section>
 </template>
</template>

<style scoped>
.version-links { display:flex; flex-wrap:wrap; gap:6px 16px; }
.window-dates span,.window-dates small { display:block; }
</style>
