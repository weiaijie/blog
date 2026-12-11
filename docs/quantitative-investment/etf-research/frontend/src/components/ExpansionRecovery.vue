<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, ref, shallowRef, watch} from 'vue';
import {expansionAPI} from '../etfExpansion';
import {commonWindowsEndpoint, drawdownEndpoint, type ComparisonSide, type Horizon} from '../expansionComparison';
import {getJson} from '../state';

type Distribution = {median:number; p90NearestRank:number};
type Outcome = {
  state:'recovered'|'unrecovered'|'no_drawdown'; maxDrawdown:string; maxDrawdownPct:string;
  peak:string|null; trough:string|null; recovery:string|null; troughToRecoverySessions:number|null;
  peakToRecoverySessions:number|null; observedSinceTroughSessions:number|null;
};
type WindowKey = {start:string; end:string};
type WindowDetail = WindowKey & {comparison:string; years:Horizon; candidate:Outcome; reference:Outcome};
type RecoverySummary = {
  recoveredByMaturity:number; unrecoveredAtMaturity:number; noDrawdownWindows:number;
  troughToRecoverySessions:Distribution|null; peakToRecoverySessions:Distribution|null;
  deepestWindow:WindowKey; longestRecoveredWindow:WindowKey|null; longestObservedUnrecoveredWindow:WindowKey|null;
};
type Pair = Record<ComparisonSide,RecoverySummary> & {
  windows:number;
  paired:{bothRecovered:{
    count:number; candidateEarlierDate:number; sameDate:number; referenceEarlierDate:number;
    medianCandidateMinusReferenceSessions:number|null;
  }};
};
type Report = {
  through:string;
  cohorts:Record<Horizon,{windowCount:number; comparisonCount:number; comparisons:Partial<Record<string,Pair>>}>;
};

const props = defineProps<{comparison:string; years:Horizon; keys?:[string,string][]}>();
const emit = defineEmits<{replay:[side:ComparisonSide]}>();
const endpoint = expansionAPI+'/recovery-windows';
const reportUrl = 'https://github.com/weiaijie/blog/tree/redesign-pc/docs/quantitative-investment/etf-research/reports/2026-12-12-expansion-recovery-windows';
const sides = [{side:'candidate',label:'候选组合'},{side:'reference',label:'原对照组'}] as const;
const stateLabels:Record<Outcome['state'], string> = {recovered:'已恢复',unrecovered:'期末仍未恢复',no_drawdown:'无回撤'};
const report = shallowRef<Report>();
const detail = shallowRef<WindowDetail>();
const summaryLoading = ref(true);
const detailLoading = ref(false);
const summaryError = ref('');
const detailError = ref('');
const start = ref('');
let summaryRequest:AbortController|undefined;
let detailRequest:AbortController|undefined;

const cohort = computed(()=>report.value?.cohorts[props.years]);
const pair = computed(()=>cohort.value?.comparisons[props.comparison]);
const recovered = computed(()=>pair.value?.paired.bothRecovered);
const query = computed(()=>new URLSearchParams({case:props.comparison, years:String(props.years)}).toString());
const detailUrl = computed(()=>endpoint+'?'+query.value+'&'+new URLSearchParams({start:start.value}));
const keys = computed(()=>props.keys?.length === pair.value?.windows ? props.keys ?? [] : []);
const shortcuts = computed(()=>{
  const current = pair.value?.candidate;
  return pair.value ? [
    {label:'候选最深回撤',window:current?.deepestWindow},
    {label:'原对照最深回撤',window:pair.value.reference.deepestWindow},
    {label:'候选恢复用时最长',window:current?.longestRecoveredWindow},
    {label:'候选未恢复观察最长',window:current?.longestObservedUnrecoveredWindow},
  ].filter(option=>option.window && keys.value.some(([from,to])=>from===option.window?.start && to===option.window.end)) : [];
});
const replaySides = computed(()=>detail.value && pair.value ? sides.filter(({side})=>{
  const exact = pair.value?.[side].deepestWindow;
  return exact?.start===detail.value?.start && exact?.end===detail.value?.end;
}) : []);
const recoveryOrder = computed(()=>{
  const current = detail.value;
  if (!current?.candidate.recovery || !current.reference.recovery) return '';
  if (current.candidate.recovery === current.reference.recovery) return '双方同日回到各自前高。';
  return current.candidate.recovery < current.reference.recovery ? '候选组合先回到前高。' : '原对照组先回到前高。';
});

async function load() {
  summaryRequest?.abort();
  const controller = new AbortController();
  summaryRequest = controller;
  summaryLoading.value = true;
  summaryError.value = '';
  try {
    const response = await getJson<Report>(endpoint,controller.signal);
    if (!response?.through || !response.cohorts?.[1] || !response.cohorts?.[2])
      throw Error('回撤恢复汇总缺少已封存的期限。');
    if (!controller.signal.aborted) report.value = response;
  } catch (reason) {
    if (!controller.signal.aborted) summaryError.value = (reason as Error).message;
  } finally {
    if (!controller.signal.aborted) summaryLoading.value = false;
  }
}

async function loadWindow() {
  detailRequest?.abort();
  detail.value = undefined;
  detailError.value = '';
  const key = keys.value.find(([from])=>from===start.value);
  if (!key) {
    detailLoading.value = false;
    return;
  }
  const controller = new AbortController();
  detailRequest = controller;
  detailLoading.value = true;
  try {
    const result = await getJson<WindowDetail>(detailUrl.value,controller.signal);
    if (controller.signal.aborted) return;
    if (result.comparison !== props.comparison || result.years !== props.years ||
        result.start !== key[0] || result.end !== key[1] || !result.candidate || !result.reference)
      throw Error('逐窗恢复结果与所选起止日未对上。');
    detail.value = result;
  } catch (reason) {
    if (!controller.signal.aborted) detailError.value = (reason as Error).message;
  } finally {
    if (!controller.signal.aborted) detailLoading.value = false;
  }
}

function pick(day:string) {
  start.value = day;
  void loadWindow();
}

watch(()=>[props.comparison,props.years],()=>{
  detailRequest?.abort();
  start.value = '';
  detail.value = undefined;
  detailError.value = '';
  detailLoading.value = false;
});
onMounted(load);
onBeforeUnmount(()=>{
  summaryRequest?.abort();
  detailRequest?.abort();
});
</script>

<template>
  <section class="recovery-panel" aria-labelledby="expansion-recovery-title">
    <div class="section-head recovery-heading">
      <h3 id="expansion-recovery-title">共同窗口回撤恢复</h3>
      <div class="recovery-links">
        <a :href="pair ? endpoint+'?'+query : endpoint" target="_blank" rel="noopener">Agent 恢复汇总 JSON ↗</a>
        <a :href="commonWindowsEndpoint" target="_blank" rel="noopener">共同窗口 JSON ↗</a>
        <a :href="reportUrl" target="_blank" rel="noopener">恢复报告与逐窗 CSV ↗</a>
      </div>
    </div>
    <p v-if="summaryLoading" class="muted" role="status">正在读取回撤恢复汇总…</p>
    <div v-else-if="summaryError" class="actions">
      <p role="alert">{{summaryError}}</p><el-button @click="load">重试恢复汇总</el-button>
    </div>
    <p v-else-if="!pair || !cohort" class="notice" role="status">
      证据不足。该候选没有进入满 {{years}} 年的共同窗口，恢复次数和时长留空。
    </p>
    <template v-else>
      <p class="muted">{{cohort.comparisonCount}} 组共享 {{pair.windows}} 个满 {{years}} 年窗口，
        行情截至 {{report?.through}}。每期各侧以收盘权益回到该期最深回撤前的各自前高为准。</p>
      <div class="table-scroll" tabindex="0" role="region" aria-label="恢复次数和交易日数">
        <table class="recovery-table">
          <thead><tr><th scope="col">指标</th><th scope="col">候选组合</th><th scope="col">原对照组</th></tr></thead>
          <tbody>
            <tr><th scope="row">到期已恢复</th><td>{{pair.candidate.recoveredByMaturity}}</td><td>{{pair.reference.recoveredByMaturity}}</td></tr>
            <tr><th scope="row">期末仍未恢复</th><td>{{pair.candidate.unrecoveredAtMaturity}}</td><td>{{pair.reference.unrecoveredAtMaturity}}</td></tr>
            <tr v-if="pair.candidate.noDrawdownWindows || pair.reference.noDrawdownWindows">
              <th scope="row">无回撤</th><td>{{pair.candidate.noDrawdownWindows}}</td><td>{{pair.reference.noDrawdownWindows}}</td>
            </tr>
            <tr><th scope="row">谷底后恢复中位数（交易日）</th>
              <td>{{pair.candidate.troughToRecoverySessions?.median ?? '—'}}</td>
              <td>{{pair.reference.troughToRecoverySessions?.median ?? '—'}}</td></tr>
            <tr><th scope="row">谷底后恢复 P90（交易日）</th>
              <td>{{pair.candidate.troughToRecoverySessions?.p90NearestRank ?? '—'}}</td>
              <td>{{pair.reference.troughToRecoverySessions?.p90NearestRank ?? '—'}}</td></tr>
          </tbody>
        </table>
      </div>
      <p v-if="recovered?.count" class="recovery-order">
        双方均已恢复的 {{recovered.count}} 窗，按各自恢复日比较，
        候选先 <strong>{{recovered.candidateEarlierDate}}</strong> · 同日 <strong>{{recovered.sameDate}}</strong> ·
        原对照先 <strong>{{recovered.referenceEarlierDate}}</strong>。
      </p>
      <p v-else class="recovery-order">双方均恢复的窗口为 0，恢复日期先后留空。</p>
      <p class="muted">谷底后用时只统计已恢复窗口。双方各自的谷底日期可以不同。</p>
      <div v-if="keys.length" class="recovery-controls">
        <label>共同起点和到期日
          <select v-model="start" @change="loadWindow">
            <option value="">请选择 {{keys.length}} 个共同窗口之一</option>
            <option v-for="[from,to] in keys" :key="from" :value="from">{{from}} 至 {{to}}</option>
          </select>
        </label>
        <div class="recovery-shortcuts" role="group" aria-label="选择代表恢复窗口">
          <el-button v-for="{label,window} in shortcuts" :key="label" @click="window && pick(window.start)">{{label}}</el-button>
        </div>
      </div>
      <p v-else class="muted">共同起点列表暂不可用。</p>
      <p v-if="detailLoading" class="muted" role="status">正在读取该期恢复明细…</p>
      <div v-else-if="detailError" class="actions">
        <p role="alert">{{detailError}}</p><el-button @click="loadWindow">重试该期查询</el-button>
      </div>
      <div v-else-if="detail" class="recovery-detail" role="region" aria-label="所选共同窗口恢复明细">
        <div class="section-head recovery-heading">
          <h4>{{detail.start}} 至 {{detail.end}}</h4>
          <a :href="detailUrl" target="_blank" rel="noopener">Agent 该期恢复 JSON ↗</a>
        </div>
        <p v-if="recoveryOrder">{{recoveryOrder}}</p>
        <div class="recovery-outcomes">
          <article v-for="{side,label} in sides" :key="side" :aria-label="label+'恢复明细'">
            <h5>{{label}} · {{stateLabels[detail[side].state]}}</h5>
            <p>最大回撤 {{detail[side].maxDrawdownPct}}%</p>
            <template v-if="detail[side].state!=='no_drawdown'">
              <p>前高 {{detail[side].peak}}<br>谷底 {{detail[side].trough}}</p>
              <p v-if="detail[side].state==='recovered'">
                恢复 {{detail[side].recovery}}<br>
                谷底后 {{detail[side].troughToRecoverySessions}} 个交易日 · 前高后 {{detail[side].peakToRecoverySessions}} 个交易日
              </p>
              <p v-else>谷底后已观察 {{detail[side].observedSinceTroughSessions}} 个交易日。</p>
            </template>
          </article>
        </div>
        <div v-for="{side,label} in replaySides" :key="side" class="actions">
          <el-button @click="emit('replay',side)">回放该期{{label}}最深回撤</el-button>
          <a :href="drawdownEndpoint(comparison,years,side)" target="_blank" rel="noopener">Agent 该期逐日回放 JSON ↗</a>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.recovery-panel { min-width:0; border-top:1px solid var(--workbench-border); margin-top:18px; padding-top:14px; }
.recovery-heading { flex-wrap:wrap; gap:6px 16px; }
.recovery-heading h3,.recovery-heading h4 { margin:0; }
.recovery-links,.recovery-shortcuts { display:flex; flex-wrap:wrap; gap:6px 12px; }
.recovery-links { font-size:.88rem; }
.recovery-table { table-layout:fixed; font-variant-numeric:tabular-nums; }
.recovery-table th,.recovery-table td { white-space:normal; overflow-wrap:anywhere; }
.recovery-table th:first-child { width:48%; }
.recovery-controls { display:flex; flex-wrap:wrap; align-items:end; gap:8px 16px; }
.recovery-controls label { min-width:0; }
.recovery-controls select { display:block; max-width:100%; }
.recovery-shortcuts .el-button { margin:0; }
.recovery-detail { margin-top:14px; }
.recovery-outcomes { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; }
.recovery-outcomes article { min-width:0; padding:9px 10px; border:1px solid var(--workbench-border); border-radius:6px; }
.recovery-outcomes h5 { font-size:.96rem; margin:0 0 6px; }
.recovery-outcomes p { margin:3px 0; font-variant-numeric:tabular-nums; }
@media (max-width:530px) {
  .recovery-controls label { flex:1 1 100%; }
  .recovery-controls select { width:100%; }
  .recovery-outcomes { grid-template-columns:1fr; }
  .recovery-table th,.recovery-table td { padding:5px; }
}
</style>
