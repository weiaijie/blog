<script setup lang="ts">
import {onBeforeUnmount, onMounted, ref, shallowRef} from 'vue';
import {expansionAPI} from '../etfExpansion';
import {getJson} from '../state';
import ExpansionPilotExecution from './ExpansionPilotExecution.vue';

type QualificationStatus = 'baseline'|'admitted'|'blocked'|'unreviewed';
type GateStatus = 'verified'|'blocked'|'unknown';
type Qualification = {
  code:string; name:string; status:QualificationStatus; pairId?:string; from?:string; through?:string; note?:string;
  gates:{label:string; status:GateStatus; detail?:string}[];
  sources:{label:string; path:string}[];
};
type QualificationScopeSummary = {
  candidateCount:number;
  minimumAdmittedAdditions:number;
  historicalAdmitted:string[];
  historicalMinimumMet:boolean;
  dailyTrackingVerified:string[];
  historicalAndDailyTracking:string[];
  oneAndTwoYears:string[];
  oneAndTwoYearsAndDailyTracking:string[];
  officialRegisterAligned:string[];
  independentIntradayVerified:string[];
  independentIntradayUnknown:string[];
};
type QualificationReport = {
  scope:'historical_comparison'; asOf:string;
  rows:Qualification[]; counts:Record<QualificationStatus,number>;
  scopeSummary?:QualificationScopeSummary;
};

const emit = defineEmits<{compare:[pairId:string]}>();
const endpoint = expansionAPI + '/qualifications';
const labels:Record<QualificationStatus,string> = {
  baseline:'原基准', admitted:'候选已准入', blocked:'候选受阻', unreviewed:'尚待核验',
};
const gateLabels:Record<GateStatus,string> = {verified:'已核验', blocked:'受阻', unknown:'未知'};
const statuses = Object.keys(labels) as QualificationStatus[];
const report = shallowRef<QualificationReport>();
const loading = ref(true);
const error = ref('');
let request:AbortController|undefined;

function sourceUrl(path:string) {
  const parts = path.split('/');
  if (/[\\:\x00-\x1f]/.test(path) || parts.some(part => !part || part === '.' || part === '..')) return '';
  return 'https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/'
    + parts.map(encodeURIComponent).join('/');
}

async function load() {
  request?.abort();
  const controller = new AbortController();
  request = controller;
  loading.value = true;
  error.value = '';
  try {
    const result = await getJson<QualificationReport>(endpoint,controller.signal);
    if (result.scope !== 'historical_comparison' || !Array.isArray(result.rows) || !result.counts) {
      throw Error('服务返回的候选准入数据格式不完整。');
    }
    if (!controller.signal.aborted) report.value = result;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = (reason as Error).message;
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

onMounted(load);
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <section class="panel" aria-labelledby="expansion-qualifications-title">
    <div class="section-head">
      <h2 id="expansion-qualifications-title">候选回测准入</h2>
      <a :href="endpoint" target="_blank" rel="noopener">Agent 准入 JSON ↗</a>
    </div>
    <p class="muted">查看各只 ETF 的历史对照资格。当天的价格、公告与跨日登记见下方交易日运行验收。</p>
    <p v-if="loading" class="muted" role="status">正在载入历史准入证据…</p>
    <div v-else-if="error" class="actions">
      <p role="alert">{{error}}</p>
      <el-button @click="load">重试准入查询</el-button>
    </div>
    <p v-else-if="!report?.rows.length" class="muted" role="status">暂无可展示的历史准入记录。</p>
    <template v-else>
      <dl class="stats qualification-counts">
        <div v-for="status in statuses" :key="status">
          <dt>{{labels[status]}}</dt><dd>{{report.counts[status]}} 只</dd>
        </div>
      </dl>
      <dl v-if="report.scopeSummary" class="qualification-scope" aria-label="候选证据覆盖">
        <div>
          <dt>历史对照正式准入</dt>
          <dd>
            <strong>{{report.scopeSummary.historicalAdmitted.length}}/{{report.scopeSummary.candidateCount}}</strong>
            <small>至少 {{report.scopeSummary.minimumAdmittedAdditions}} 只，{{report.scopeSummary.historicalMinimumMet ? '已达到' : '未达到'}}</small>
          </dd>
        </div>
        <div>
          <dt>日频跟踪已验证</dt>
          <dd><strong>{{report.scopeSummary.dailyTrackingVerified.length}}/{{report.scopeSummary.candidateCount}}</strong></dd>
        </div>
        <div>
          <dt>历史准入且有日频跟踪</dt>
          <dd><strong>{{report.scopeSummary.historicalAndDailyTracking.length}}/{{report.scopeSummary.candidateCount}}</strong></dd>
        </div>
        <div>
          <dt>一年、两年均有同窗结果</dt>
          <dd>
            <strong>{{report.scopeSummary.oneAndTwoYears.length}}/{{report.scopeSummary.candidateCount}}</strong>
            <small>同时有日频跟踪 {{report.scopeSummary.oneAndTwoYearsAndDailyTracking.length}}/{{report.scopeSummary.candidateCount}}</small>
          </dd>
        </div>
        <div>
          <dt>官方停复牌登记已对照</dt>
          <dd><strong>{{report.scopeSummary.officialRegisterAligned.length}}/{{report.scopeSummary.candidateCount}}</strong></dd>
        </div>
        <div>
          <dt>独立盘中停复牌证据</dt>
          <dd>
            <strong>{{report.scopeSummary.independentIntradayVerified.length}}/{{report.scopeSummary.candidateCount}} 已证实</strong>
            <small>{{report.scopeSummary.independentIntradayUnknown.length}} 只未知</small>
          </dd>
        </div>
      </dl>
      <ul class="qualification-list">
        <li v-for="row in report.rows" :key="row.code">
          <details>
            <summary>
              <span class="qualification-name">{{row.name}} <small>{{row.code}}</small></span>
              <span class="qualification-state" :class="row.status">{{labels[row.status]}}</span>
            </summary>
            <div class="qualification-detail">
              <p v-if="row.from && row.through" class="muted">已核验区间 {{row.from}} 至 {{row.through}}</p>
              <p v-else-if="row.through" class="muted">记录截至 {{row.through}}</p>
              <p v-if="row.note">{{row.note}}</p>
              <dl v-if="row.gates.length" class="qualification-gates">
                <div v-for="(gate,i) in row.gates" :key="i">
                  <dt>{{gate.label}}</dt>
                  <dd><strong>{{gateLabels[gate.status]}}</strong><span v-if="gate.detail">{{gate.detail}}</span></dd>
                </div>
              </dl>
              <div v-if="row.sources.length || (row.status==='admitted' && row.pairId)" class="actions">
                <el-button v-if="row.status==='admitted' && row.pairId" @click="emit('compare',row.pairId)">查看同起点对照</el-button>
                <template v-for="source in row.sources" :key="source.path">
                  <a v-if="sourceUrl(source.path)" :href="sourceUrl(source.path)" target="_blank" rel="noopener">{{source.label}} ↗</a>
                </template>
              </div>
            </div>
          </details>
        </li>
      </ul>
    </template>
  </section>
  <ExpansionPilotExecution @compare="emit('compare',$event)" />
</template>

<style scoped>
.qualification-counts { margin-bottom:12px; }
.qualification-scope { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:8px; margin:0 0 12px; }
.qualification-scope > div { min-width:0; padding:8px 10px; border:1px solid var(--workbench-border); border-radius:8px; overflow-wrap:anywhere; }
.qualification-scope dt, .qualification-scope small { color:var(--workbench-muted); font-size:.83rem; }
.qualification-scope dd { display:flex; flex-wrap:wrap; align-items:baseline; gap:2px 8px; margin:3px 0 0; }
.qualification-scope strong { font-variant-numeric:tabular-nums; }
.qualification-list { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:8px; list-style:none; margin:0; padding:0; }
.qualification-list li { min-width:0; }
.qualification-list details { border:1px solid var(--workbench-border); border-radius:8px; margin:0; padding:8px 10px; }
.qualification-list summary { cursor:pointer; padding:3px 0; }
.qualification-name { font-weight:600; }
.qualification-name small { color:var(--workbench-muted); font-weight:400; }
.qualification-state { display:inline-block; margin-inline-start:8px; font-size:.83rem; color:var(--workbench-muted); }
.qualification-state.admitted { color:#1f644b; }
.qualification-state.blocked { color:#8e482b; font-weight:600; }
.qualification-detail { margin-top:8px; overflow-wrap:anywhere; }
.qualification-detail p, .qualification-gates { margin:0 0 8px; }
.qualification-gates > div { padding:4px 0; border-top:1px solid var(--workbench-border); }
.qualification-gates dd { margin:0; }
.qualification-gates dd span { margin-inline-start:6px; }
@media(max-width:960px) { .qualification-list, .qualification-scope { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media(max-width:610px) { .qualification-list { grid-template-columns:1fr; } }
</style>
