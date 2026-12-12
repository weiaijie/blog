<script setup lang="ts">
import {computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, shallowRef, watch} from 'vue';
import {getJson} from '../state';
import {amount, fraction} from '../etfExpansion';
import {
  commonWindowsEndpoint, comparisonName, comparisonsEndpoint, describeAllocation, drawdownEndpoint,
  matchesDrawdownWindow, matchesWorstWindow, recoveryLabel, worstEndpoint,
  type CommonWindowsReport, type ComparisonReport, type ComparisonSide, type DrawdownReplay,
  type Horizon, type WorstWindow,
} from '../expansionComparison';
import type {Line} from './Chart.vue';
import ExpansionRecovery from './ExpansionRecovery.vue';
import ExpansionPilotPairs from './ExpansionPilotPairs.vue';

type ReplayKind = 'worst'|ComparisonSide;

const Chart = defineAsyncComponent(()=>import('./Chart.vue'));
const report = shallowRef<ComparisonReport>();
const commonReport = shallowRef<CommonWindowsReport>();
const windowDetail = shallowRef<WorstWindow|DrawdownReplay>();
const selected = ref('csi_500');
const horizon = ref<Horizon>(1);
const replayKind = ref<ReplayKind>('worst');
const loading = ref(false);
const commonLoading = ref(false);
const detailLoading = ref(false);
const error = ref('');
const commonError = ref('');
const detailError = ref('');
let summaryRequest:AbortController|undefined;
let commonRequest:AbortController|undefined;
let detailRequest:AbortController|undefined;
const drawdownSides = [
  {side:'candidate',label:'候选组合'},
  {side:'reference',label:'原对照组'},
] as const;
const orderReasons:Record<string,string> = {
  filled:'已成交', cash_limited:'可用现金限制', opening_halt:'开盘停牌',
  known_ex_dividend_day:'除息日保护', conservative_9pct_buffer:'价格保护',
};
const comparison = computed(()=>report.value?.comparisons.find(row=>row.name===selected.value));
const candidate = computed(()=>comparison.value?.periods.candidate[horizon.value]);
const commonCohort = computed(()=>commonReport.value?.cohorts[horizon.value]);
const commonPair = computed(()=>commonCohort.value?.comparisons[selected.value]);
const replayTitle = computed(()=>replayKind.value==='worst' ? '最差盈亏同窗'
  : (replayKind.value==='candidate' ? '候选组合' : '原对照组')+'最深回撤同窗');
const windowDrawdowns = computed(()=>{
  const detail = windowDetail.value;
  return detail && 'side' in detail
    ? drawdownSides.map(({side,label})=>({side,label,summary:detail.summary[side]}))
    : [];
});
const rows = computed(()=>{
  const current = comparison.value;
  if (!current) return [];
  return [
    {key:'candidate',label:'候选组合',weights:describeAllocation(current.weights.candidate),period:current.periods.candidate[horizon.value]},
    {key:'reference',label:'原对照组',weights:describeAllocation(current.weights.reference),period:current.periods.reference[horizon.value]},
  ];
});
const detailUrl = computed(()=>worstEndpoint(selected.value,horizon.value));
const waiting = computed(()=>report.value?.waiting.map(comparisonName).join('、') ?? '');
const plot = computed<Line[]>(()=>{
  if (!windowDetail.value) return [];
  const {candidate,reference} = windowDetail.value.lines;
  return [
    {label:'候选权益',color:'#236076',points:candidate.map(row=>({date:row.date,value:Number(row.equity)}))},
    {label:'原对照权益',color:'#916110',points:reference.map(row=>({date:row.date,value:Number(row.equity)}))},
    {label:'候选回撤',color:'#236076',pane:1,points:candidate.map(row=>({date:row.date,value:Number(row.drawdown)*100}))},
    {label:'原对照回撤',color:'#916110',pane:1,points:reference.map(row=>({date:row.date,value:Number(row.drawdown)*100}))},
  ];
});
const unknown = '未知';

function selectCase(name:string) {
  if (!report.value || report.value.comparisons.some(row=>row.name===name)) selected.value = name;
}

defineExpose({selectCase});

async function load() {
  summaryRequest?.abort();
  const controller = new AbortController();
  summaryRequest = controller;
  loading.value = true;
  error.value = '';
  try {
    const result = await getJson<ComparisonReport>(comparisonsEndpoint,controller.signal);
    if (controller.signal.aborted) return;
    report.value = result;
    if (!result.comparisons.some(row=>row.name===selected.value)) selected.value = result.comparisons[0]?.name ?? '';
  } catch (reason) {
    if (!controller.signal.aborted) error.value = (reason as Error).message;
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

async function loadCommonWindows() {
  commonRequest?.abort();
  const controller = new AbortController();
  commonRequest = controller;
  commonLoading.value = true;
  commonError.value = '';
  try {
    const result = await getJson<CommonWindowsReport>(commonWindowsEndpoint,controller.signal);
    if (!controller.signal.aborted) commonReport.value = result;
  } catch (reason) {
    if (!controller.signal.aborted) commonError.value = (reason as Error).message;
  } finally {
    if (!controller.signal.aborted) commonLoading.value = false;
  }
}

async function loadDetail(kind:ReplayKind) {
  const current = comparison.value;
  const cohort = commonCohort.value;
  const years = horizon.value;
  if (!current?.periods.candidate[years].count) return;
  detailRequest?.abort();
  const controller = new AbortController();
  detailRequest = controller;
  replayKind.value = kind;
  detailLoading.value = true;
  detailError.value = '';
  windowDetail.value = undefined;
  try {
    if (kind==='worst') {
      const data = await getJson<WorstWindow>(worstEndpoint(current.name,years),controller.signal);
      if (controller.signal.aborted) return;
      if (!matchesWorstWindow(data,current,years)) throw Error('最差窗口日期与对照报告未对上。');
      windowDetail.value = data;
    } else if (cohort) {
      const data = await getJson<DrawdownReplay>(drawdownEndpoint(current.name,years,kind),controller.signal);
      if (controller.signal.aborted) return;
      if (!matchesDrawdownWindow(data,cohort,current.name,years,kind)) throw Error('回撤窗口与共同样本报告未对上。');
      windowDetail.value = data;
    }
  } catch (reason) {
    if (!controller.signal.aborted) detailError.value = (reason as Error).message;
  } finally {
    if (!controller.signal.aborted) detailLoading.value = false;
  }
}

watch([selected,horizon],()=>{
  detailRequest?.abort();
  windowDetail.value = undefined;
  detailError.value = '';
  detailLoading.value = false;
});
onMounted(()=>{
  void load();
  void loadCommonWindows();
});
onBeforeUnmount(()=>{
  summaryRequest?.abort();
  commonRequest?.abort();
  detailRequest?.abort();
});
</script>

<template>
  <section class="panel" aria-labelledby="expansion-comparison-title">
    <div class="section-head">
      <h2 id="expansion-comparison-title" tabindex="-1">候选回测对照</h2>
      <a :href="comparisonsEndpoint" target="_blank" rel="noopener">Agent 对照 JSON ↗</a>
    </div>
    <ExpansionPilotPairs />
    <ExpansionPilotPairs cohort="next" />
    <p v-if="loading" class="muted" role="status">正在载入同起点回测…</p>
    <p v-else-if="error" role="alert">{{error}} <el-button @click="load">重试</el-button></p>
    <template v-else-if="report">
      <div class="comparison-controls">
        <label>候选方案
          <select v-model="selected">
            <option v-for="row in report.comparisons" :key="row.name" :value="row.name">{{comparisonName(row.name)}}</option>
          </select>
        </label>
        <div class="actions" role="group" aria-label="候选回测期限">
          <el-button v-for="years in [1,2] as const" :key="years" :type="horizon===years?'primary':'default'"
            :aria-pressed="horizon===years" @click="horizon=years">持有 {{years}} 年</el-button>
        </div>
      </div>
      <template v-if="comparison">
        <p class="muted">该候选与原对照的样本 {{comparison.firstSession}} 至 {{comparison.lastSession}} ·
          {{comparison.sessionCount}} 个交易日 · 本金各 {{amount(comparison.settings.capitalCny)}} 元 ·
          {{comparison.settings.feeScenario==='base'?'基准费用':comparison.settings.feeScenario}} ·
          {{comparison.settings.rebalance==='monthly'?'月度再平衡':comparison.settings.rebalance}}。</p>
        <p v-if="!candidate?.count" role="status" class="notice">
          证据不足。共同区间中尚无满 {{horizon}} 年的同起点窗口，收益、回撤和恢复时间留空。
        </p>
        <template v-else>
          <div class="table-scroll" tabindex="0" role="region" aria-label="持有期同起点回测指标">
            <table>
              <thead><tr><th scope="col">方案</th><th scope="col">同起点窗口</th><th scope="col">盈利</th>
                <th scope="col">年化达 {{fraction(comparison.settings.annualTarget)}}</th>
                <th scope="col">最差盈亏（元）</th><th scope="col">最深回撤</th><th scope="col">最深回撤恢复</th></tr></thead>
              <tbody><tr v-for="row in rows" :key="row.key">
                <th scope="row">{{row.label}}<small>{{row.weights}}</small></th>
                <td>{{row.period.count}}</td><td>{{row.period.profitable ?? unknown}}</td><td>{{row.period.reached ?? unknown}}</td>
                <td>{{row.period.worstPnl === undefined ? unknown : amount(row.period.worstPnl)}}</td>
                <td>{{fraction(row.period.maximumDrawdown ?? null)}}</td><td>{{recoveryLabel(row.period.drawdownWindow)}}</td>
              </tr></tbody>
            </table>
          </div>
          <div class="actions">
            <el-button :loading="detailLoading && replayKind==='worst'" @click="loadDetail('worst')">查看候选最差盈亏窗口</el-button>
            <a :href="detailUrl" target="_blank" rel="noopener">Agent 同窗 JSON ↗</a>
          </div>
          <p class="muted">上表和最差盈亏按该组自己的到期窗口计算。滚动窗口可以重叠。</p>
        </template>
        <section class="drawdown-replay" aria-labelledby="expansion-drawdown-title">
          <h3 id="expansion-drawdown-title">最深回撤回放</h3>
          <p v-if="commonLoading" class="muted" role="status">正在读取共同窗口…</p>
          <p v-else-if="commonError" role="alert">共同窗口读取失败。{{commonError}} <el-button @click="loadCommonWindows">重试</el-button></p>
          <template v-else-if="commonCohort && commonPair">
            <p class="muted">{{commonCohort.comparisonCount}} 组共享 {{commonCohort.windowCount}} 个满 {{horizon}} 年窗口。
              按所选组合在这些窗口中的最深回撤定位一期，再叠加同日起止的双方曲线。</p>
            <div v-for="{side,label} in drawdownSides" :key="side" class="actions drawdown-actions">
              <template v-if="commonPair[side].deepestWindow">
                <el-button :loading="detailLoading && replayKind===side" @click="loadDetail(side)">查看{{label}}最深回撤</el-button>
                <a :href="drawdownEndpoint(selected,horizon,side)" target="_blank" rel="noopener">Agent {{label}}回撤 JSON ↗</a>
              </template>
              <p v-else class="muted">{{label}}尚无可回放的回撤窗口。</p>
            </div>
          </template>
          <p v-else class="muted">该方案没有进入满 {{horizon}} 年的共同窗口。</p>
        </section>
        <ExpansionRecovery :comparison="selected" :years="horizon" :keys="commonCohort?.keys" @replay="loadDetail" />
        <p v-if="detailError" class="notice" role="alert">{{detailError}}</p>
        <section v-if="windowDetail" class="worst-window" aria-labelledby="expansion-worst-title">
          <h3 id="expansion-worst-title">{{replayTitle}} · {{windowDetail.start}} 至 {{windowDetail.end}}</h3>
          <dl v-if="windowDrawdowns.length" class="drawdown-stats">
            <div v-for="{side,label,summary} in windowDrawdowns" :key="side">
              <dt>{{label}}同窗最大回撤 <strong>{{fraction(summary.max_drawdown)}}</strong></dt>
              <dd>前高 {{summary.peak}} · 谷底 {{summary.trough}}</dd>
              <dd>恢复 {{recoveryLabel(summary)}}</dd>
            </div>
          </dl>
          <p class="muted">蓝线为候选组合，棕线为原对照组。</p>
          <Chart :lines="plot" :height="340" label="同起点账户权益（元）与回撤（%）"/>
          <details v-for="{side,label} in drawdownSides" :key="side" class="replay-orders">
            <summary>{{label}}模拟订单 · {{windowDetail.orders[side].length}} 条</summary>
            <div v-if="windowDetail.orders[side].length" class="table-scroll" tabindex="0" role="region" :aria-label="label+'模拟订单明细'">
              <table>
                <thead><tr>
                  <th scope="col">执行日</th><th scope="col">信号日</th><th scope="col">ETF</th><th scope="col">方向</th>
                  <th scope="col">申请份额</th><th scope="col">成交份额</th><th scope="col">模型价格（元）</th>
                  <th scope="col">佣金（元）</th><th scope="col">结果</th>
                </tr></thead>
                <tbody>
                  <tr v-for="(order,i) in windowDetail.orders[side]" :key="i">
                    <th scope="row">{{order.day}}</th><td>{{order.signal}}</td><td>{{order.symbol}}</td>
                    <td>{{order.side==='buy'?'买入':'卖出'}}</td><td>{{amount(order.requested)}}</td>
                    <td>{{amount(order.filled)}}</td><td>{{order.modeled_price ?? unknown}}</td><td>{{amount(order.fee)}}</td>
                    <td>{{orderReasons[order.reason] ?? order.reason}}<small v-if="order.outside_range">超出当日高低价</small></td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-else class="muted">该组合在本窗口没有模拟订单。</p>
          </details>
        </section>
      </template>
      <p v-else class="muted">暂无达到共同样本准入条件的候选方案。</p>
      <p v-if="waiting" class="muted">仍待准入 {{report.waiting.length}} 只，{{waiting}}。</p>
    </template>
  </section>
</template>

<style scoped>
.comparison-controls { display:flex; flex-wrap:wrap; gap:8px 16px; align-items:end; margin-bottom:10px; }
.comparison-controls label { min-width:min(200px,100%); }
.comparison-controls .actions { margin:0; }
.drawdown-replay { margin-top:18px; padding-top:14px; border-top:1px solid var(--workbench-border); }
.drawdown-replay h3 { margin-top:0; }
.drawdown-actions { flex-wrap:wrap; }
.drawdown-stats { display:flex; flex-wrap:wrap; gap:10px 24px; }
.drawdown-stats dd { margin:3px 0 0; color:var(--workbench-muted); }
small { display:block; color:var(--workbench-muted); font-size:.82rem; white-space:normal; min-width:140px; max-width:30ch; }
.worst-window { min-width:0; margin-top:16px; }
.worst-window h3 { margin-top:0; }
.replay-orders + .replay-orders { margin-top:12px; }
.replay-orders td, .replay-orders tbody th { white-space:nowrap; }
</style>
