<script setup lang="ts">
import {computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, shallowRef} from 'vue';
import {expansionAPI, fraction, shanghaiClock} from '../etfExpansion';
import {
  comparisonName, describeAllocation, matchesReplayWindow, recoveryLabel,
  type CommonDrawdown, type ComparisonSide, type Horizon, type Period, type WorstWindow,
} from '../expansionComparison';
import {getJson} from '../state';
import type {Line} from './Chart.vue';

type Numeric = string|number;
type Outcome = CommonDrawdown & {pnl:Numeric; annualized_return:Numeric};
type Maturity = {outcome:Outcome};
type Maturities = {before:Period; after:Period; newWindows:Maturity[]};
type Pair = {
  name:string; benchmark?:string; firstSession:string; through:string; sessionCount:number;
  weights:Record<ComparisonSide,Record<string,string>>;
  sides:Record<ComparisonSide,Record<Horizon,Maturities>>;
};
type Clocks = {asOf:string; observedAt:string; through:string};
type NasdaqRange = {firstSession:string; lastSession:string; sessionCount:number; sourcePath?:string};
type Nasdaq = {fullHistory:'blocked'; gapDate:string; preGap?:NasdaqRange};
type HaltComparison = {
  start:string; symbol:string; blockedRequested:number;
  actualClose:{equity:Numeric}; conditionalClose:{equity:Numeric}; conditionalMinusActualCny:Numeric;
  componentsConditionalMinusActual:{priceMoveCny:Numeric; slippageCostCny:Numeric; commissionCny:Numeric};
  horizonStatus:Record<Horizon,string>;
};
type Report = Clocks & {
  status:'verified'; publishedAt:string; inputsAsOf:string; noticeReviewedAt:string;
  oldThrough?:string; priorThrough?:string; verificationFinishedAt?:string; nasdaq?:Nasdaq;
  scheduledPair:{close:string; register:string};
  settings:{capitalCny:Numeric; feeScenario:string; rebalance:string; annualTarget:Numeric};
  pairs:Pair[]; reportPath?:string; noticeEvidencePath?:string; verificationPath?:string;
  blocked?:Record<string,{case:string; reason:string}>;
  candidateEvidence?:Record<string,{openingHaltUntil?:string|null}>;
  openingHaltStudy?:{through:string; affected:Record<ComparisonSide,HaltComparison[]>; resumeFillAt1030:null};
  openingHaltReportPath?:string;
};
type Availability = Clocks & {status:'not_yet_available'};
type WorstIndex = Clocks & {
  status:'verified'; publishedAt:string; windowEndpoint:string;
  windows:Record<string,Record<Horizon,{worst:{start:string; end:string}}|null>>;
};
type Kind = 'latest'|'worst';
type Replay = WorstWindow & Clocks & {status:'verified'; kind:Kind; summary:Record<ComparisonSide,Outcome>};
type Selection = {pair:Pair; years:Horizon; kind:Kind};

const props = defineProps<{cohort?:'next'}>();
const next = props.cohort === 'next';
const heading = next ? '次批候选 · 12 月 11 日续接' : '首批四只候选 · 12 月 11 日续接';
const headingId = next ? 'expansion-next-pairs-title' : 'expansion-pilot-pairs-title';
const windowId = next ? 'expansion-next-window' : 'expansion-pilot-window';
const label = next ? '次批候选' : '首批候选';
const reportEndpoint = expansionAPI+(next ? '/next-pairs' : '/pilot-pairs');
const windowEndpoint = expansionAPI+(next ? '/next-pair-window' : '/pilot-pair-window');
const worstEndpoint = expansionAPI+'/next-worst';
const worstWindowEndpoint = expansionAPI+'/next-worst-window';
const github = 'https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/';
const horizons = [1,2] as const;
const sides = ['candidate','reference'] as const;
const kinds = [{id:'latest',label:'本次新增窗口'},{id:'worst',label:'候选最差窗口'}] as const;
const benchmarks:Record<string,string> = {
  domestic_stock:'沪深300＋五年国债', hong_kong_stock:'恒生指数＋五年国债', us_stock:'标普500＋五年国债',
};
const nasdaqCase = 'nasdaq_100';
const orderReasons:Record<string,string> = {
  filled:'已成交', cash_limited:'可用现金限制', opening_halt:'开盘停牌',
  known_ex_dividend_day:'除息日保护', conservative_9pct_buffer:'价格保护',
};
const clocks = [
  {key:'close',label:'定时收盘归档'}, {key:'register',label:'跨日登记归档'},
  {key:'inputsAsOf',label:'行情回测证据截点'}, {key:'noticeReviewedAt',label:'候选公告复核完成'},
  {key:'verificationFinishedAt',label:'离线复算完成'}, {key:'publishedAt',label:'发布验收时点'},
] as const;
const moneyFormatter = new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const pnlFormatter = new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2,signDisplay:'exceptZero'});
const sharesFormatter = new Intl.NumberFormat('zh-CN');
const money = (value:Numeric) => moneyFormatter.format(Number(value));
const pnl = (value:Numeric) => pnlFormatter.format(Number(value));
const signed = (value:number) => value>0 ? '+'+value : String(value);
const Chart = defineAsyncComponent(()=>import('./Chart.vue'));
const response = shallowRef<Report|Availability>();
const worstIndex = shallowRef<WorstIndex|Availability>();
const worstError = ref('');
const replay = shallowRef<Replay>();
const selected = shallowRef<Selection>();
const loading = ref(true);
const replayLoading = ref(false);
const error = ref('');
const replayError = ref('');
let reportRequest:AbortController|undefined;
let worstRequest:AbortController|undefined;
let windowRequest:AbortController|undefined;

const report = computed(()=>response.value?.status==='verified' ? response.value : undefined);
const agentQuery = computed(()=>response.value ? {asOf:response.value.asOf,observedAt:response.value.observedAt} : undefined);
const agentUrl = computed(()=>agentQuery.value ? reportEndpoint+'?'+new URLSearchParams(agentQuery.value) : reportEndpoint);
const worstAgentUrl = computed(()=>worstEndpoint+'?'+new URLSearchParams(agentQuery.value));
const additions = computed(()=>report.value?.pairs.flatMap(pair=>horizons.flatMap(years=>pair.sides.candidate[years].newWindows)) ?? []);
const groups = computed<{key:string; pair?:Pair; nasdaq?:boolean}[]>(()=>{
  const current = report.value;
  if (!current) return [];
  if (!next) return current.pairs.map(pair=>({key:pair.name,pair}));
  const primary = current.pairs.filter(pair=>pair.name!==nasdaqCase).map(pair=>({key:pair.name,pair}));
  return [...primary,{key:nasdaqCase,pair:current.pairs.find(pair=>pair.name===nasdaqCase),nasdaq:true}];
});
const visibleClocks = computed(()=>clocks.filter(clock=>evidenceTime(clock.key)));
const haltRows = computed(()=>{
  const study = report.value?.openingHaltStudy;
  if (!study) return [];
  return sides.flatMap(side=>study.affected[side].map(row=>({...row,
    label:side==='candidate' ? '纳指候选' : '标普基准',
  })));
});
const chartLines = computed<Line[]>(()=>{
  if (!replay.value) return [];
  const {candidate,reference} = replay.value.lines;
  return [
    {label:'候选权益',color:'#236076',points:candidate.map(row=>({date:row.date,value:Number(row.equity)}))},
    {label:'基准权益',color:'#916110',points:reference.map(row=>({date:row.date,value:Number(row.equity)}))},
    {label:'候选回撤',color:'#236076',pane:1,points:candidate.map(row=>({date:row.date,value:Number(row.drawdown)*100}))},
    {label:'基准回撤',color:'#916110',pane:1,points:reference.map(row=>({date:row.date,value:Number(row.drawdown)*100}))},
  ];
});

function pathLink(path:string|undefined) {
  if (!path) return undefined;
  const parts = path.split('/');
  if (parts[0]!=='reports' || parts.some(part=>!part || part==='.' || part==='..' || /[^a-zA-Z0-9._-]/.test(part))) return undefined;
  return github+parts.map(encodeURIComponent).join('/');
}
function evidenceTime(key:typeof clocks[number]['key']) {
  const current = report.value;
  if (!current) return undefined;
  return key==='close'||key==='register' ? current.scheduledPair[key] : current[key];
}
function sideName(pair:Pair,side:ComparisonSide) {
  return side==='candidate' ? '候选组合' : benchmarks[pair.benchmark ?? 'domestic_stock'] ?? '原对照组';
}
function pairedUrl(pair:Pair,years:Horizon,kind:Kind) {
  const query = new URLSearchParams({...agentQuery.value,case:pair.name,years:String(years)});
  if (!next) query.set('kind',kind);
  return (next && kind==='worst' ? worstWindowEndpoint : windowEndpoint)+'?'+query;
}
function availableKinds(pair:Pair,years:Horizon) {
  return kinds.filter(({id})=>id==='latest' ? pair.sides.candidate[years].newWindows.length>0
    : !next || (worstIndex.value?.status==='verified' && worstIndex.value.windows[pair.name]?.[years]?.worst));
}
function matchesWorstIndex(index:WorstIndex,current:Report) {
  if (!index.publishedAt || index.windowEndpoint!==worstWindowEndpoint || !index.windows) return false;
  return current.pairs.every(pair=>horizons.every(years=>{
    const row = index.windows[pair.name]?.[years];
    const period = pair.sides.candidate[years].after;
    if (!period.count) return row===null;
    return !!row?.worst && row.worst.start===period.worstStart && row.worst.end===period.worstEnd;
  }));
}
function selectedHere(pair:Pair,years:Horizon) {
  return selected.value?.pair.name===pair.name && selected.value.years===years;
}
function resetReplay() {
  windowRequest?.abort();
  selected.value = undefined;
  replay.value = undefined;
  replayError.value = '';
  replayLoading.value = false;
}
function closePair(pair:Pair,event:Event) {
  if (!(event.target as HTMLDetailsElement).open && selected.value?.pair.name===pair.name) resetReplay();
}
function metricDelta(before:number|undefined,after:number|undefined) {
  return before===undefined || after===undefined ? '—' : `${before} → ${after}（${signed(after-before)}）`;
}

async function load() {
  reportRequest?.abort();
  worstRequest?.abort();
  worstIndex.value = undefined;
  worstError.value = '';
  resetReplay();
  const request = new AbortController();
  reportRequest = request;
  error.value = '';
  loading.value = true;
  response.value = undefined;
  try {
    const data = await getJson<Report|Availability>(reportEndpoint,request.signal);
    if (request.signal.aborted) return;
    if (!data?.asOf || !data.observedAt || !data.through || (data.status!=='not_yet_available' &&
      (data.status!=='verified' || !Array.isArray(data.pairs) || !data.settings || !data.scheduledPair ||
        !data.inputsAsOf || !data.noticeReviewedAt || !data.publishedAt ||
        (next ? !data.priorThrough || !data.nasdaq : !data.oldThrough)))) {
      throw Error(label+'续接报告的字段不完整。');
    }
    response.value = data;
    if (next && data.status==='verified') void loadWorstIndex(data);
  } catch (reason) {
    if (!request.signal.aborted) error.value = reason instanceof Error ? reason.message : label+'续接报告读取失败。';
  } finally {
    if (!request.signal.aborted) loading.value = false;
  }
}

async function loadWorstIndex(current:Report) {
  worstRequest?.abort();
  const request = new AbortController();
  worstRequest = request;
  worstError.value = '';
  try {
    const data = await getJson<WorstIndex|Availability>(worstAgentUrl.value,request.signal);
    if (request.signal.aborted) return;
    if (data.asOf!==current.asOf || data.through!==current.through || data.observedAt!==current.observedAt ||
        (data.status!=='not_yet_available' && (data.status!=='verified' || !matchesWorstIndex(data,current)))) {
      throw Error('最差窗口索引与候选续接报告不一致。');
    }
    worstIndex.value = data;
  } catch (reason) {
    if (!request.signal.aborted) worstError.value = reason instanceof Error ? reason.message : '最差窗口索引读取失败。';
  }
}

async function loadReplay(pair:Pair,years:Horizon,kind:Kind) {
  const current = report.value;
  const period = pair.sides.candidate[years];
  const expected = kind==='latest' ? period.newWindows[0]?.outcome : {start:period.after.worstStart,end:period.after.worstEnd};
  if (!current || !expected?.start || !expected.end) return;
  resetReplay();
  const request = new AbortController();
  windowRequest = request;
  selected.value = {pair,years,kind};
  replayLoading.value = true;
  try {
    const data = await getJson<Replay>(pairedUrl(pair,years,kind),request.signal);
    if (request.signal.aborted) return;
    if (data.status!=='verified' || data.kind!==kind || data.through!==current.through ||
      (next && kind==='worst' && (worstIndex.value?.status!=='verified' ||
        data.asOf!==current.asOf || data.observedAt!==current.observedAt ||
        Number(data.summary?.candidate?.pnl)!==Number(period.after.worstPnl))) ||
      !matchesReplayWindow(data,pair.name,years,expected.start,expected.end) ||
      !sides.every(id=>data.summary?.[id]?.start===data.start && data.summary[id].end===data.end && Array.isArray(data.orders?.[id]))) {
      throw Error('同窗回放与已封存报告的日期或账户口径不一致。');
    }
    replay.value = data;
    await nextTick();
    if (request.signal.aborted) return;
    const title = document.getElementById(windowId);
    title?.focus({preventScroll:true});
    title?.scrollIntoView({block:'nearest'});
  } catch (reason) {
    if (!request.signal.aborted) replayError.value = reason instanceof Error ? reason.message : '候选同窗回放读取失败。';
  } finally {
    if (!request.signal.aborted) replayLoading.value = false;
  }
}

onMounted(load);
onBeforeUnmount(()=>{
  reportRequest?.abort();
  worstRequest?.abort();
  windowRequest?.abort();
});
</script>

<template>
  <section class="pilot-pairs" :aria-labelledby="headingId">
    <div class="section-head">
      <h3 :id="headingId" tabindex="-1">{{heading}}</h3>
      <a :href="agentUrl" target="_blank" rel="noopener">Agent {{label}}续接 JSON ↗</a>
    </div>
    <p v-if="loading" role="status" class="muted">正在读取{{label}}的同起点窗口…</p>
    <p v-else-if="error" role="alert">{{error}} <el-button @click="load">重试</el-button></p>
    <p v-else-if="response?.status==='not_yet_available'" role="status">该时点的续接结果尚未发布。</p>
    <template v-else-if="report">
      <p>历史模拟 {{report.oldThrough ?? report.priorThrough}} → {{report.through}}。
        新增 <strong>{{additions.length}}</strong> 个到期配对，候选侧
        <strong>{{additions.filter(window=>Number(window.outcome.pnl)>0).length}}</strong> 个盈利、
        <strong>{{additions.filter(window=>Number(window.outcome.annualized_return)>=Number(report?.settings.annualTarget)).length}}</strong> 个净年化达标。</p>
      <p class="muted">{{next?'各组':'四组'}}均用本金各 {{money(report.settings.capitalCny)}} 元、
        {{report.settings.feeScenario==='base'?'基准费用':report.settings.feeScenario}}、
        {{report.settings.rebalance==='monthly'?'月度再平衡':report.settings.rebalance}}，
        净年化目标 {{fraction(report.settings.annualTarget)}}。滚动窗口可重叠。</p>
      <p v-if="worstIndex?.status==='verified'" class="muted">
        最差期按候选期末净盈亏最低选取，基准使用相同起讫日。回撤和恢复时间在该窗口内计算。
        <a :href="worstAgentUrl" target="_blank" rel="noopener">Agent 最差窗口索引 ↗</a>
      </p>
      <p v-else-if="worstIndex?.status==='not_yet_available'" class="muted">该时点的次批最差窗口尚未发布。</p>
      <p v-else-if="worstError" role="alert">最差窗口暂不可用。{{worstError}} <el-button @click="loadWorstIndex(report)">重试最差窗口</el-button></p>
      <details class="pilot-evidence">
        <summary>核对原件与证据时点（北京时间）</summary>
        <dl class="pilot-facts">
          <div v-for="{key,label} in visibleClocks" :key="key">
            <dt>{{label}}</dt>
            <dd><time v-if="evidenceTime(key)" :datetime="evidenceTime(key)">{{shanghaiClock(evidenceTime(key)!)}}</time></dd>
          </div>
        </dl>
        <p class="muted">当天四只候选的官方停复牌登记、收盘和补采证据按原件校验。候选公告有独立复核时点。</p>
        <div class="actions">
          <a v-if="pathLink(report.reportPath)" :href="pathLink(report.reportPath)" target="_blank" rel="noopener">续接报告原件 ↗</a>
          <a v-if="pathLink(report.noticeEvidencePath)" :href="pathLink(report.noticeEvidencePath)" target="_blank" rel="noopener">公告证据 ↗</a>
          <a v-if="pathLink(report.verificationPath)" :href="pathLink(report.verificationPath)" target="_blank" rel="noopener">复算验证 ↗</a>
        </div>
      </details>
      <p v-for="(block,code) in report.blocked" :key="code" class="muted" role="status">
        {{comparisonName(block.case)}}（{{code}}）待核验 · {{block.reason}}
      </p>
      <template v-for="{key,pair,nasdaq} in groups" :key="key">
      <section v-if="nasdaq && report.nasdaq" class="nasdaq-gap" aria-labelledby="expansion-next-nasdaq-title">
        <h4 id="expansion-next-nasdaq-title">纳指100分段研究</h4>
        <p class="muted">{{report.nasdaq.gapDate}} 的全日精确成交额待证，连续区间仍受阻。</p>
        <p v-if="report.nasdaq.preGap" class="muted">
          缺口前 {{report.nasdaq.preGap.firstSession}} 至 {{report.nasdaq.preGap.lastSession}} ·
          {{report.nasdaq.preGap.sessionCount}} 个交易日。
          <a v-if="pathLink(report.nasdaq.preGap.sourcePath)" :href="pathLink(report.nasdaq.preGap.sourcePath)" target="_blank" rel="noopener">缺口前原报告 ↗</a>
          <a v-else :href="expansionAPI+'/nasdaq-pre-gap'" target="_blank" rel="noopener">缺口前 Agent JSON ↗</a>
        </p>
        <p v-if="report.candidateEvidence?.['513100']?.openingHaltUntil" class="muted">
          {{report.through}} 开盘临停至 {{report.candidateEvidence['513100'].openingHaltUntil}}（北京时间）。
        </p>
      </section>
      <details v-if="pair" class="pilot-case" @toggle.self="closePair(pair,$event)">
        <summary>{{comparisonName(pair.name)}}{{nasdaq ? '（缺口后）' : ''}}<small>一年 {{pair.sides.candidate[1].after.count}} 期 ·
          {{pair.sides.candidate[2].after.count ? '两年 '+pair.sides.candidate[2].after.count+' 期' : '两年尚未到期'}}</small></summary>
        <p class="muted">该组行情 {{pair.firstSession}} 至 {{pair.through}} · {{pair.sessionCount}} 个交易日。</p>
        <dl class="pilot-facts">
          <div v-for="id in sides" :key="id"><dt>{{sideName(pair,id)}}</dt><dd>{{describeAllocation(pair.weights[id])}}</dd></div>
        </dl>
        <section v-for="years in horizons" :key="years" class="pilot-period" :aria-label="comparisonName(pair.name)+'持有 '+years+' 年'">
          <h4>持有 {{years}} 年</h4>
          <p v-if="!pair.sides.candidate[years].after.count" role="status" class="muted">共同区间尚无满 {{years}} 年的窗口。</p>
          <template v-else>
            <div class="table-scroll" tabindex="0" role="region" :aria-label="comparisonName(pair.name)+' '+years+' 年续接前后统计'">
              <table>
                <thead><tr><th scope="col">方案</th><th scope="col">到期窗口</th><th scope="col">盈利次数</th>
                  <th scope="col">达标次数</th><th scope="col">最差盈亏（元）</th></tr></thead>
                <tbody>
                  <tr v-for="id in sides" :key="id">
                    <th scope="row">{{sideName(pair,id)}}</th>
                    <td>{{metricDelta(pair.sides[id][years].before.count,pair.sides[id][years].after.count)}}</td>
                    <td>{{metricDelta(pair.sides[id][years].before.profitable,pair.sides[id][years].after.profitable)}}</td>
                    <td>{{metricDelta(pair.sides[id][years].before.reached,pair.sides[id][years].after.reached)}}</td>
                    <td v-if="pair.sides[id][years].after.worstPnl!==undefined">
                      {{pair.sides[id][years].before.worstPnl===pair.sides[id][years].after.worstPnl ? money(pair.sides[id][years].after.worstPnl!)+'（持平）' :
                      money(pair.sides[id][years].before.worstPnl!)+' → '+money(pair.sides[id][years].after.worstPnl!)}}
                    </td>
                    <td v-else>—</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div class="actions">
              <el-button v-for="{id,label} in availableKinds(pair,years)" :key="id"
                :aria-pressed="selectedHere(pair,years) && selected?.kind===id"
                :loading="replayLoading && selectedHere(pair,years) && selected?.kind===id"
                @click="loadReplay(pair,years,id)">查看{{label}}</el-button>
            </div>
            <template v-if="selected && selectedHere(pair,years)">
              <p v-if="replayError" role="alert">{{replayError}} <el-button @click="loadReplay(pair,years,selected.kind)">重试回放</el-button></p>
              <section v-else-if="replay" class="pilot-window" :aria-labelledby="windowId">
                <div class="section-head">
                  <h5 :id="windowId" tabindex="-1">
                    {{selected.kind==='latest'?'本次新增窗口':'候选最差窗口'}} · {{replay.start}} 至 {{replay.end}}
                  </h5>
                  <a :href="pairedUrl(pair,years,selected.kind)" target="_blank" rel="noopener">Agent 本窗 JSON ↗</a>
                </div>
                <div class="pilot-window-sides">
                  <div v-for="id in sides" :key="id">
                    <p class="pilot-side-title"><strong>{{sideName(pair,id)}}</strong> · 盈亏 {{pnl(replay.summary[id].pnl)}} 元
                      · 净年化 {{fraction(replay.summary[id].annualized_return)}}</p>
                    <p class="muted">期末权益 {{money(replay.lines[id].at(-1)!.equity)}} 元 · 最大回撤 {{fraction(replay.summary[id].max_drawdown)}}。</p>
                    <p class="muted">前高 {{replay.summary[id].peak}} · 谷底 {{replay.summary[id].trough}} · {{recoveryLabel(replay.summary[id])}}。</p>
                  </div>
                </div>
                <Chart :key="pair.name+'-'+years+'-'+selected.kind" :lines="chartLines" :height="365"
                  :label="comparisonName(pair.name)+'与基准同窗净值和回撤'" />
                <details v-for="id in sides" :key="id" class="pilot-orders">
                  <summary>{{sideName(pair,id)}}模拟订单（{{replay.orders[id].length}}）</summary>
                  <div v-if="replay.orders[id].length" class="table-scroll" tabindex="0" role="region" :aria-label="sideName(pair,id)+'模拟订单'">
                    <table>
                      <thead><tr><th scope="col">执行日</th><th scope="col">ETF</th><th scope="col">方向</th>
                        <th scope="col">委托 / 成交（份）</th><th scope="col">模拟成交价（元）</th><th scope="col">费用（元）</th><th scope="col">模拟状态</th></tr></thead>
                      <tbody>
                        <tr v-for="(order,index) in replay.orders[id]" :key="index">
                          <th scope="row">{{order.day}}</th><td>{{order.symbol}}</td><td>{{order.side==='buy'?'买入':'卖出'}}</td>
                          <td>{{order.requested}} / {{order.filled}}</td><td>{{order.modeled_price ?? '—'}}</td><td>{{money(order.fee)}}</td>
                          <td>{{orderReasons[order.reason] ?? order.reason}}</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <p v-else class="muted">本窗没有模拟订单。</p>
                </details>
              </section>
              <p v-else-if="replayLoading" role="status" class="muted">正在载入同窗曲线和模拟订单…</p>
            </template>
          </template>
        </section>
      </details>
      <section v-if="nasdaq && report.openingHaltStudy && haltRows.length" class="nasdaq-gap" aria-labelledby="expansion-next-halt-title">
        <h4 id="expansion-next-halt-title">纳指与标普的开盘临停对照</h4>
        <p v-for="row in haltRows" :key="row.symbol+'-'+row.start">
          {{row.start}} 起点 · {{row.label}}（{{row.symbol}}）开盘拦下 {{sharesFormatter.format(row.blockedRequested)}} 份。
          现行规则的 {{report.openingHaltStudy.through}} 收盘权益 {{money(row.actualClose.equity)}} 元。
          仅取消当日临停限制时，收盘权益变动 {{pnl(row.conditionalMinusActualCny)}} 元。
        </p>
        <p class="muted">两种情景均按同一模拟口径计算。
          <span v-if="report.openingHaltStudy.resumeFillAt1030===null">10:30 实际可成交份额未知。</span>
          <span v-if="haltRows.every(row=>horizons.every(years=>row.horizonStatus[years]==='stillOpen'))">此处起点的一年、两年均尚未到期。</span>
        </p>
        <details>
          <summary>查看两种情景的权益差额和费用明细</summary>
          <div class="table-scroll" tabindex="0" role="region" aria-label="开盘临停逐项对账">
            <table>
              <thead><tr><th scope="col">组合</th><th scope="col">现行权益（元）</th><th scope="col">条件权益（元）</th>
                <th scope="col">价格变动（元）</th><th scope="col">减滑点（元）</th>
                <th scope="col">减佣金（元）</th><th scope="col">权益差（元）</th></tr></thead>
              <tbody>
                <tr v-for="row in haltRows" :key="row.symbol+'-'+row.start">
                  <th scope="row">{{row.label}}</th><td>{{money(row.actualClose.equity)}}</td>
                  <td>{{money(row.conditionalClose.equity)}}</td><td>{{pnl(row.componentsConditionalMinusActual.priceMoveCny)}}</td>
                  <td>{{money(row.componentsConditionalMinusActual.slippageCostCny)}}</td>
                  <td>{{money(row.componentsConditionalMinusActual.commissionCny)}}</td><td>{{pnl(row.conditionalMinusActualCny)}}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
        <div class="actions">
          <a v-if="pathLink(report.openingHaltReportPath)" :href="pathLink(report.openingHaltReportPath)" target="_blank" rel="noopener">开盘临停研究 ↗</a>
          <a :href="agentUrl" target="_blank" rel="noopener">Agent 开盘临停 JSON ↗</a>
        </div>
      </section>
      </template>
    </template>
  </section>
</template>

<style scoped>
.pilot-pairs { padding:12px 14px; margin-bottom:18px; border:1px solid var(--workbench-border); border-radius:8px; }
h3, h4, h5 { margin:0; }
h3 { font-size:1.08rem; }
h4, h5 { font-size:1rem; }
.pilot-pairs p { margin:7px 0; }
details { min-width:0; }
summary { cursor:pointer; padding:8px 0; font-weight:600; }
summary small { font-weight:400; color:var(--workbench-muted); margin-left:10px; }
.pilot-case, .pilot-evidence,.pilot-orders,.nasdaq-gap { border-top:1px solid var(--workbench-border); }
.nasdaq-gap { padding-top:10px; }
.pilot-facts { display:flex; flex-wrap:wrap; gap:8px 24px; margin:6px 0 12px; }
.pilot-facts dd { margin:3px 0 0; color:var(--workbench-muted); }
.pilot-period + .pilot-period { margin-top:14px; }
.pilot-period .table-scroll { margin:8px 0; }
.pilot-period .table-scroll td { white-space:nowrap; }
.pilot-window { margin:8px 0 14px; min-width:0; }
.pilot-window-sides { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px 16px; margin:8px 0; }
.pilot-window .pilot-side-title { margin-bottom:4px; }
@media(max-width:620px) {
  .pilot-pairs { padding:8px 10px; }
  .pilot-window-sides { grid-template-columns:1fr; }
  .pilot-facts { gap:8px 12px; }
  summary small { display:block; padding:2px 0 0; margin-left:15px; }
}
</style>
