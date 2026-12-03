<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue';
import { apiUrl } from '../domain';
import { getJson } from '../state';

type Source = {provider:string; symbol:string; status:string; httpStatus:number; lastDate:string|null};
type Attempt = {operation:string; finishedAt:string; result:string; sources:Source[]};
type Timing = {day:string|null; status:string; blockedAttempts?:number; scheduledPublishAt?:string|null;
  attempts:Attempt[]};

const endpoint='/api/v1/research/daily-source-timing';
const selected=ref('');
const requested=ref('');
const result=ref<Timing>();
const busy=ref(false);
const error=ref('');
const jsonUrl=computed(()=>requested.value ? apiUrl(endpoint,{day:requested.value}) : endpoint);
let pending:AbortController|undefined;

const states:Record<string,string> = {
  published:'已发布', blocked:'等待通过准入', no_receipts:'尚无定时采集回执',
  waiting_close:'等待当日收盘', market_closed:'当日休市', calendar_unverified:'交易日历待核验',
};
const providers:Record<string,string> = {sina:'新浪',sohu:'搜狐',sse:'上交所'};
const sourceStates:Record<string,string> = {
  target_date_absent:'缺当日日线',response_unavailable:'响应未取得',response_unverified:'响应未通过核验',
};
const time=(value:string)=>new Date(value).toLocaleTimeString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false});
const missing=(attempt:Attempt)=>attempt.sources.filter(row=>row.status!=='target_date_present');

async function load() {
  pending?.abort();
  const request=new AbortController();
  pending=request;
  requested.value=selected.value;
  busy.value=true;
  error.value='';
  result.value=undefined;
  try {
    const data=await getJson<Timing>(jsonUrl.value,request.signal);
    if (!request.signal.aborted) result.value=data;
  } catch (cause) {
    if (!request.signal.aborted) error.value=(cause as Error).message;
  } finally {
    if (!request.signal.aborted) busy.value=false;
  }
}
function opened(event:Event) {
  if ((event.currentTarget as HTMLDetailsElement).open && !result.value && !busy.value) void load();
}
onBeforeUnmount(()=>pending?.abort());
</script>

<template>
  <details class="panel daily-sources" @toggle="opened">
    <summary>18 户收盘行情核验</summary>
    <form class="filter" @submit.prevent="load">
      <label for="daily-source-session">交易日</label>
      <input id="daily-source-session" v-model="selected" type="date">
      <button type="submit" :disabled="busy">查询</button>
      <a :href="jsonUrl" target="_blank" rel="noopener">Agent 同源 JSON ↗</a>
    </form>
    <p v-if="busy" role="status">正在核对收盘行情原件…</p>
    <p v-else-if="error" role="alert">{{error}}</p>
    <template v-else-if="result">
      <p class="result">
        <strong>{{result.day ?? '日期待核验'}}</strong> · {{states[result.status] ?? result.status}}
        <template v-if="result.blockedAttempts"> · {{result.blockedAttempts}} 次未通过</template>
        <template v-if="result.scheduledPublishAt"> · {{time(result.scheduledPublishAt)}} 发布（北京时间）</template>
      </p>
      <div v-if="result.attempts.length" class="source-table" tabindex="0" aria-label="收盘采集回执">
        <table>
          <thead><tr><th scope="col">完成时刻</th><th scope="col">结果</th><th scope="col">逐源核对</th></tr></thead>
          <tbody>
            <tr v-for="attempt in result.attempts" :key="attempt.operation">
              <th scope="row">{{time(attempt.finishedAt)}}</th>
              <td>{{attempt.result==='published' ? '已发布' : '未通过'}}</td>
              <td v-if="missing(attempt).length">
                <div v-for="source in missing(attempt)" :key="source.provider+source.symbol">
                  {{providers[source.provider] ?? source.provider}} {{source.symbol}} ·
                  {{sourceStates[source.status] ?? source.status}}
                  <small v-if="source.lastDate">最新返回 {{source.lastDate}}</small>
                </div>
              </td>
              <td v-else-if="attempt.result==='published'">三源行情通过正式准入</td>
              <td v-else>查看回执了解具体核验条件</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </details>
</template>

<style scoped>
.daily-sources summary{cursor:pointer;font-size:18px;font-weight:650}
.filter{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin:14px 0}
.filter input,.filter button{font:inherit;padding:5px 8px;border:1px solid #a4b6c1;border-radius:4px;background:white;color:#23344a}
.filter button{cursor:pointer}
.filter a{margin-inline-start:auto}
.result{font-variant-numeric:tabular-nums}
.source-table{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{text-align:left;vertical-align:top;padding:8px 6px;border-bottom:1px solid #d8e2e8}
td small{display:block;color:#526b7b}
</style>
