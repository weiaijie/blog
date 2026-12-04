<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue';
import { getJson } from '../state';

type Sample = {day:string; quoteAt:string; eligibleStocks:number;
  movement:{up:number;down:number;flat:number}; advancingShare:string};
type Attempt = {run:string; mode:string|null; state:string; startedAt?:string; slot:string|null;
  readyAt:string|null; lastCheckedAt?:string|null; snapshot:string|null; sample:Sample|null};
type Coverage = {day:string; state:string; asOf:string; slots:string[]; nextSlot:string|null;
  attempts:Attempt[]; scheduledSample:Attempt|null; referenceSample:(Sample&{snapshot:string})|null};
const endpoint='/api/v1/research/observation/breadth';
const data=ref<Coverage>();
const selected=ref('');
const link=ref(endpoint);
const busy=ref(false);
const error=ref('');
let pending:AbortController|undefined;
const states:Record<string,string>={
  before_pilot:'早于连续采集起点', non_trading_day:'非交易日', calendar_unverified:'交易日历待核验',
  awaiting_close:'等待收盘', awaiting_first_slot:'等待首轮采集', awaiting_receipt:'等待采集回执',
  awaiting_retry:'等待同日补采', missing_receipt:'缺定时回执', pending_receipt:'等待封存回执',
  unsealed_attempt:'已有尝试，缺封存回执', evidence_unverified:'回执待核验', unverified:'回执待核验',
  blocked:'来源核验受阻', source_blocked:'来源核验受阻', mirror_pending:'镜像待核验', verified:'双盘已核验',
};
const label=(state:string)=>states[state] ?? state;
const clock=(value?:string|null)=>value
  ? new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}) : '—';
const percent=(value:string)=>Number(value).toLocaleString('zh-CN',{style:'percent',minimumFractionDigits:2,maximumFractionDigits:2});
const number=(value:number)=>value.toLocaleString('zh-CN');
async function load(day=''){
  pending?.abort();
  const request=new AbortController();
  pending=request;
  const url=day ? endpoint+'?'+new URLSearchParams({day}).toString() : endpoint;
  busy.value=true;
  error.value='';
  try {
    const response=await getJson<Coverage>(url,request.signal);
    if (request.signal.aborted) return;
    data.value=response;
    selected.value=response.day;
    link.value=endpoint+'?'+new URLSearchParams({day:response.day,asOf:response.asOf}).toString();
  } catch (failure) {
    if (!request.signal.aborted) error.value=(failure as Error).message;
  } finally {
    if (!request.signal.aborted) busy.value=false;
  }
}
onMounted(()=>load());
onBeforeUnmount(()=>pending?.abort());
</script>

<template>
  <details class="panel breadth-panel">
    <summary>沪市广度试点<span v-if="data && !error"> · {{label(data.state)}}</span></summary>
    <form class="breadth-controls" @submit.prevent="load(selected)">
      <label>交易日 <input v-model="selected" type="date" required></label>
      <button type="submit" :disabled="busy">查询</button>
      <button type="button" :disabled="busy" @click="load()">今天</button>
      <a :href="link" target="_blank" rel="noopener">Agent 同时点 JSON ↗</a>
    </form>
    <p v-if="busy" role="status">正在读取广度回执…</p>
    <p v-if="error" role="alert">{{error}}</p>
    <template v-else-if="data">
      <p class="muted">{{data.day}} · {{label(data.state)}}<template v-if="data.nextSlot && !data.scheduledSample"> · 下次采集 {{clock(data.nextSlot)}}（北京时间）</template></p>
      <section v-if="data.scheduledSample?.sample" class="breadth-result" aria-label="合格定时样本">
        <h3>合格定时样本</h3>
        <p><strong>{{percent(data.scheduledSample.sample.advancingShare)}}</strong> 上涨占比 · {{number(data.scheduledSample.sample.eligibleStocks)}} 只可比股票</p>
        <p>上涨 {{number(data.scheduledSample.sample.movement.up)}} · 下跌 {{number(data.scheduledSample.sample.movement.down)}} · 平盘 {{number(data.scheduledSample.sample.movement.flat)}}</p>
        <p class="muted">
          行情 {{clock(data.scheduledSample.sample.quoteAt)}} · 首次核验 {{clock(data.scheduledSample.readyAt)}}
          <template v-if="data.scheduledSample.lastCheckedAt && data.scheduledSample.lastCheckedAt!==data.scheduledSample.readyAt">
            · 最近复核 {{clock(data.scheduledSample.lastCheckedAt)}}
          </template>
        </p>
      </section>
      <section v-if="data.referenceSample && !data.scheduledSample" class="breadth-result" aria-label="人工核验参考">
        <h3>{{data.referenceSample.day}} 人工核验参考</h3>
        <p><strong>{{percent(data.referenceSample.advancingShare)}}</strong> 上涨占比 · {{number(data.referenceSample.eligibleStocks)}} 只可比股票</p>
        <p>上涨 {{number(data.referenceSample.movement.up)}} · 下跌 {{number(data.referenceSample.movement.down)}} · 平盘 {{number(data.referenceSample.movement.flat)}}</p>
      </section>
      <ul v-if="data.attempts.length" class="attempts" aria-label="各次采集回执">
        <li v-for="attempt in data.attempts" :key="attempt.run">
          <strong>{{attempt.mode==='scheduled' ? '定时采集' : attempt.mode==='manual' ? '人工核验' : '待核对'}} · {{label(attempt.state)}}</strong>
          <span>{{clock(attempt.startedAt)}}<template v-if="attempt.lastCheckedAt || attempt.readyAt"> · 回执 {{clock(attempt.lastCheckedAt ?? attempt.readyAt)}}</template></span>
          <details v-if="attempt.snapshot"><summary>归档校验值</summary><code>{{attempt.snapshot}}</code></details>
        </li>
      </ul>
    </template>
  </details>
</template>

<style scoped>
.breadth-panel { margin-block:12px; }
.breadth-panel > summary { cursor:pointer; font-weight:650; }
.breadth-panel > summary span { font-weight:400; }
.breadth-controls { display:flex; align-items:center; gap:8px 12px; flex-wrap:wrap; margin:14px 0; }
.breadth-controls label { display:flex; align-items:center; gap:8px; }
.breadth-result { border-inline-start:3px solid #457c72; padding-inline-start:12px; margin-block:12px; }
.breadth-result h3, .breadth-result p { margin:5px 0; }
.breadth-result strong { font-size:1.3rem; font-variant-numeric:tabular-nums; }
.attempts { padding-inline-start:18px; }
.attempts li { margin-block:8px; }
.attempts li > span { display:block; }
.attempts code { overflow-wrap:anywhere; }
</style>
