<script setup lang="ts">
import {computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, shallowRef, watch} from 'vue';
import {getJson} from '../state';
import {amount, fraction} from '../etfExpansion';
import {
  comparisonName, comparisonsEndpoint, describeAllocation, matchesWorstWindow, recoveryLabel, worstEndpoint,
  type ComparisonReport, type Horizon, type WorstWindow,
} from '../expansionComparison';
import type {Line} from './Chart.vue';

const Chart = defineAsyncComponent(()=>import('./Chart.vue'));
const report = shallowRef<ComparisonReport>();
const windowDetail = shallowRef<WorstWindow>();
const selected = ref('csi_500');
const horizon = ref<Horizon>(1);
const loading = ref(false);
const detailLoading = ref(false);
const error = ref('');
const detailError = ref('');
let summaryRequest:AbortController|undefined;
let detailRequest:AbortController|undefined;
const comparison = computed(()=>report.value?.comparisons.find(row=>row.name===selected.value));
const candidate = computed(()=>comparison.value?.periods.candidate[horizon.value]);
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

async function loadDetail() {
  const current = comparison.value;
  const years = horizon.value;
  if (!current?.periods.candidate[years].count) return;
  detailRequest?.abort();
  const controller = new AbortController();
  detailRequest = controller;
  detailLoading.value = true;
  detailError.value = '';
  windowDetail.value = undefined;
  try {
    const data = await getJson<WorstWindow>(detailUrl.value,controller.signal);
    if (controller.signal.aborted) return;
    if (!matchesWorstWindow(data,current,years)) throw Error('最差窗口日期与对照报告未对上。');
    windowDetail.value = data;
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
onMounted(()=>void load());
onBeforeUnmount(()=>{
  summaryRequest?.abort();
  detailRequest?.abort();
});
</script>

<template>
  <section class="panel" aria-labelledby="expansion-comparison-title">
    <div class="section-head">
      <h2 id="expansion-comparison-title" tabindex="-1">候选回测对照</h2>
      <a :href="comparisonsEndpoint" target="_blank" rel="noopener">Agent 对照 JSON ↗</a>
    </div>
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
        <p class="muted">共同样本 {{comparison.firstSession}} 至 {{comparison.lastSession}} ·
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
            <el-button :loading="detailLoading" @click="loadDetail">查看候选最差盈亏窗口</el-button>
            <a :href="detailUrl" target="_blank" rel="noopener">Agent 同窗 JSON ↗</a>
          </div>
          <p class="muted">最差窗口以候选净盈亏确定；回撤恢复按各组最深回撤窗口统计。滚动窗口可以重叠。</p>
        </template>
        <p v-if="detailError" class="notice" role="alert">{{detailError}}</p>
        <section v-if="windowDetail" class="worst-window" aria-labelledby="expansion-worst-title">
          <h3 id="expansion-worst-title">最差盈亏同窗 · {{windowDetail.start}} 至 {{windowDetail.end}}</h3>
          <p class="muted">蓝线为候选组合，棕线为原对照组。候选 {{windowDetail.orders.candidate.length}} 条订单记录，
            对照 {{windowDetail.orders.reference.length}} 条。</p>
          <Chart :lines="plot" :height="340" label="同起点账户权益（元）与回撤（%）"/>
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
small { display:block; color:var(--workbench-muted); font-size:.82rem; white-space:normal; min-width:140px; max-width:30ch; }
.worst-window { min-width:0; margin-top:16px; }
.worst-window h3 { margin-top:0; }
</style>
