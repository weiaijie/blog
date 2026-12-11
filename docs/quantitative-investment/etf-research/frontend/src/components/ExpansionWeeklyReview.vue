<script setup lang="ts">
import {computed, onBeforeUnmount, ref, shallowRef} from 'vue';
import {getJson} from '../state';
import ExpansionDayEvidence from './ExpansionDayEvidence.vue';
import {
  expansionAdmissionLabel, expansionPhaseLabel, expansionReviewUrl, shanghaiClock, verifiedReview,
  type ExpansionPeriod, type ExpansionReviewReport, type ExpansionReviewResponse, type ExpansionSession,
} from '../etfExpansion';

const props = defineProps<{period:ExpansionPeriod; observedAt:string; sessionLedger:ExpansionSession[]}>();
type CommonWindowEvidence = {
  through:string;
  sha256:string;
  cohorts:Partial<Record<'1'|'2',{windowCount:number; comparisonCount:number}>>;
};
type ReviewReport = ExpansionReviewReport & {
  counts:ExpansionReviewReport['counts'] & {missingPhases?:number|null; latePhases?:number|null};
  research:ExpansionReviewReport['research'] & {commonWindowEvidence?:CommonWindowEvidence};
};
const report = shallowRef<ReviewReport>();
const error = ref('');
const loading = ref(false);
let request:AbortController|undefined;
const labels = {
  collecting:'采集中',
  awaiting_register:'等待跨日登记',
  awaiting_seal:'待复盘',
  sealed:'已封存',
};
const attemptLabels:Record<string,string> = {
  evidence_collected:'已收证据', failed:'失败', unsealed:'待封存', unsealed_as_of:'此时点待封存', invalid_receipt:'回执完整性异常',
};
const status = computed(()=>props.period.reviewStatus);
const label = computed(()=>{
  if (!status.value) return '复盘状态待核验';
  if (status.value.state==='collecting' && !props.period.sessions.length) return '预告';
  return labels[status.value.state] ?? '复盘状态待核验';
});
const url = computed(()=>expansionReviewUrl(props.period.review,props.observedAt));
const days = computed(()=>report.value?.days ??
  props.period.sessions.map(day=>{
    const row = props.sessionLedger.find(item=>item.day===day);
    return {day,phases:row?.phases,evidence:row?.evidence,admission:null};
  }));
const numbers = computed(()=>{
  const counts = report.value?.counts;
  if (!counts) return [];
  const perDay = (value:number)=>value+' / '+counts.expectedSessions+' 日';
  const expectedPhases = counts.expectedSessions * 2;
  const perPhase = (value:number)=>value+' / '+expectedPhases+' 个环节';
  return [
    ['应采交易日',counts.expectedSessions],
    ['收盘实收日',perDay(counts.closeCaptured)],
    ['登记实收日',perDay(counts.registerCaptured)],
    ['定时双回执',perDay(counts.scheduledPairs)],
    ['定时收盘齐全且收到登记',perDay(counts.completeMarketSessions)],
    ...(counts.completePriceSessions===undefined ? [] : [['三源价格齐全日（含补证）',perDay(counts.completePriceSessions)]]),
    ...(counts.missingPhases==null ? [] : [['缺失环节',perPhase(counts.missingPhases)]]),
    ...(counts.latePhases==null ? [] : [['逾时环节',perPhase(counts.latePhases)]]),
    ['请求次数',counts.requestCount],
    ['传输失败请求',counts.requestCount ? counts.failedRequests+' / '+counts.requestCount+' 次' : '0 次（无请求）'],
    ['重试请求',counts.retryRequests],
    ['非定时尝试',counts.manualAttempts],
    ...(counts.admittedBenchmarkSessions===undefined ? [] : [['原四只准入日',perDay(counts.admittedBenchmarkSessions)]]),
    ['全池准入日',counts.admittedSessions==null ? '尚无结论' : perDay(counts.admittedSessions)],
    ...(counts.unknownAdmissionSessions===undefined ? [] : [['全池准入待核日',perDay(counts.unknownAdmissionSessions)]]),
    ...(counts.blockedAdmissionSessions===undefined ? [] : [['全池准入受阻日',perDay(counts.blockedAdmissionSessions)]]),
  ];
});
const commonWindows = computed(()=>report.value?.research.commonWindowEvidence);
const comparisonHorizons = ['1','2'] as const;

async function load() {
  if (status.value?.state!=='sealed' || report.value || loading.value) return;
  const controller = new AbortController();
  request = controller;
  loading.value = true;
  error.value = '';
  try {
    const result = await getJson<ExpansionReviewResponse>(url.value,controller.signal);
    if (controller.signal.aborted) return;
    const reviewed = verifiedReview(result,props.period);
    if (!reviewed) throw Error('复盘日期或封存摘要未对上。');
    report.value = reviewed;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = (reason as Error).message;
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}
function expanded(event:Event) {
  if ((event.currentTarget as HTMLDetailsElement).open) void load();
}
onBeforeUnmount(()=>request?.abort());
</script>

<template>
  <details class="review-period" @toggle="expanded">
    <summary>
      <strong>第 {{period.review}} 期 · {{label}}</strong>
      <span class="muted">已纳入 {{period.sessions.length}} / 5 个应采交易日<template v-if="period.sessions.length">
        · 定时双回执 {{period.schedulePairs}} / {{period.sessions.length}} 日</template></span>
    </summary>
    <div class="period-body">
      <div class="period-links">
        <span v-if="status?.dueAt">当期截止 <time :datetime="status.dueAt">{{shanghaiClock(status.dueAt)}}</time></span>
        <span v-if="status?.sealedAt">封存 <time :datetime="status.sealedAt">{{shanghaiClock(status.sealedAt)}}</time></span>
        <a v-if="status" :href="url" target="_blank" rel="noopener">Agent 第 {{period.review}} 期 JSON ↗</a>
      </div>
      <p v-if="loading" role="status" class="muted">正在载入封存复盘…</p>
      <p v-else-if="error" role="alert">{{error}} <el-button @click="load">重试</el-button></p>
      <template v-if="report">
        <dl class="review-counts" aria-label="复盘执行与来源覆盖">
          <div v-for="[title,value] in numbers" :key="title">
            <dt>{{title}}</dt><dd>{{value}}</dd>
          </div>
        </dl>
        <p class="muted">每个应采日有收盘和登记两个环节。两份定时回执均已取得的日期计为定时双回执。距计划时点满 10 分钟后就绪计为逾时。</p>
        <p class="muted">传输失败按请求次数统计。响应可读但缺目标日等情况反映在来源覆盖。</p>
        <p class="muted">复盘统计截至 <time :datetime="report.asOf">{{shanghaiClock(report.asOf)}}</time>（北京时间）。</p>
      </template>
      <template v-else-if="status?.state!=='sealed'">
        <p v-if="status?.state==='awaiting_register'" class="muted">等待第五个交易日的跨日登记回执。</p>
        <p v-else-if="status?.state==='awaiting_seal'" class="muted">等待核验并封存本期复盘。</p>
      </template>

      <table v-if="days.length" class="day-table">
        <caption>当期逐日取证</caption>
        <thead><tr><th scope="col">交易日</th><th scope="col">收盘</th><th scope="col">跨日登记</th></tr></thead>
        <tbody>
          <tr v-for="day in days" :key="day.day">
            <th scope="row">
              {{day.day}}
              <small v-if="day.evidence || day.admission">
                {{expansionAdmissionLabel(day.evidence?.allAdmission ?? day.admission ?? '')}}
              </small>
            </th>
            <td v-for="phase in ['close','register'] as const" :key="phase">
              {{day.phases ? expansionPhaseLabel(day.phases[phase]) : '待核验'}}
              <time v-if="day.phases?.[phase].readyAt" :datetime="day.phases[phase].readyAt!">
                {{shanghaiClock(day.phases[phase].readyAt!)}}
              </time>
            </td>
          </tr>
        </tbody>
      </table>
      <template v-for="day in days" :key="day.day">
        <ExpansionDayEvidence v-if="day.evidence" :day="day.day" :evidence="day.evidence"
          :observed-at="report?.asOf ?? observedAt" />
      </template>
      <template v-if="report">
        <details>
          <summary>逐日请求、重试与失败明细</summary>
          <ul class="review-list" aria-label="逐日取证请求明细">
            <li v-for="day in report.days" :key="day.day">
              <strong>{{day.day}}</strong>
              <p v-if="!day.attempts.length" class="muted">当日暂无收报。</p>
              <ul v-else>
                <li v-for="attempt in day.attempts" :key="attempt.id">
                  {{attempt.phase==='register'?'跨日登记':'收盘'}} · {{attempt.scheduled?'定时':'非定时'}} ·
                  {{attemptLabels[attempt.state] ?? '待核验'}} · {{shanghaiClock(attempt.finishedAt ?? attempt.startedAt)}}
                  <template v-if="attempt.requestCount!==undefined"> · 请求 {{attempt.requestCount}} 次</template>
                  <template v-if="attempt.retryCount!==undefined"> · 重试 {{attempt.retryCount}} 次</template>
                  <span v-if="attempt.failedAttempts.length" class="failed-attempt">失败来源 {{attempt.failedAttempts.join('、')}}</span>
                </li>
              </ul>
            </li>
          </ul>
        </details>
        <details>
          <summary>逐基金概况（{{report.funds.length}} 只）</summary>
          <ul class="review-list fund-list" aria-label="逐基金概况">
            <li v-for="fund in report.funds" :key="fund.code">
              <strong>{{fund.name}} · {{fund.code}}</strong>
              <p>定时三源行情 {{fund.threeSourceDays}} / {{report.counts.expectedSessions}} 日 ·
                定时公告目录 {{fund.catalogDays}} / {{report.counts.expectedSessions}} 日</p>
              <p v-if="fund.volumeDays!==undefined" class="muted">
                定时成交量额核验 {{fund.volumeDays}} / {{report.counts.expectedSessions}} 日
              </p>
              <p v-if="fund.missingVolumeDays?.length" class="muted">缺量额 {{fund.missingVolumeDays.join('、')}}</p>
              <p v-if="fund.missingQuoteDays.length" class="muted">缺行情 {{fund.missingQuoteDays.join('、')}}</p>
              <p v-if="fund.missingCatalogDays.length" class="muted">缺公告目录 {{fund.missingCatalogDays.join('、')}}</p>
            </li>
          </ul>
        </details>
        <details>
          <summary>封存校验和研究范围</summary>
          <p>当期留存的研究基线涵盖 {{report.research.pairedCases}} 组回测对照、{{report.research.holdingsFunds}} 只基金持仓和
            {{report.research.indexesVerified}} 个有核验结果的指数。它们是本期跟踪的已有证据。</p>
          <template v-if="commonWindows">
            <p class="muted">当期封存的共同窗口数据截至 {{commonWindows.through}}。</p>
            <dl class="review-counts" aria-label="封存共同窗口分母">
              <template v-for="years in comparisonHorizons" :key="years">
                <div v-if="commonWindows.cohorts[years]">
                  <dt>{{years}} 年共同窗口</dt>
                  <dd>每组 {{commonWindows.cohorts[years]!.windowCount}} 期 · {{commonWindows.cohorts[years]!.comparisonCount}} 组</dd>
                </div>
              </template>
            </dl>
          </template>
          <dl class="hashes">
            <div><dt>复盘文件 SHA-256</dt><dd><code>{{status?.reportSha256}}</code></dd></div>
            <div><dt>归档清单 SHA-256</dt><dd><code>{{status?.manifestSha256}}</code></dd></div>
            <div v-if="commonWindows"><dt>共同窗口归档 SHA-256</dt><dd><code>{{commonWindows.sha256}}</code></dd></div>
          </dl>
        </details>
      </template>
    </div>
  </details>
</template>

<style scoped>
.review-period { margin-top:10px; padding:10px 13px; border:1px solid var(--workbench-border); border-radius:6px; }
.review-period>summary strong { margin-right:10px; }
.period-body { padding-top:8px; }
.period-links { display:flex; gap:6px 16px; flex-wrap:wrap; font-size:.89rem; }
.review-counts { display:grid; grid-template-columns:repeat(auto-fit,minmax(116px,1fr)); gap:8px; }
.review-counts div { background:var(--workbench-background); padding:7px 9px; border-radius:4px; }
.review-counts dt, small, .day-table time { display:block; color:var(--workbench-muted); font-size:.82rem; }
.review-counts dd { margin:4px 0 0; font-weight:650; font-variant-numeric:tabular-nums; }
.day-table { table-layout:fixed; white-space:normal; overflow-wrap:anywhere; }
.day-table th,.day-table td { text-align:left; vertical-align:top; padding:6px 7px; font-size:.86rem; }
.day-table caption { text-align:left; font-weight:650; margin:12px 0 6px; }
.period-body details { margin-top:10px; }
.review-list { list-style:none; margin:6px 0; padding:0; }
.review-list li { min-width:0; overflow-wrap:anywhere; }
.review-list>li { padding:6px 0; border-bottom:1px solid var(--workbench-border); }
.review-list li>ul { padding-left:18px; line-height:1.8; }
.review-list li p { margin:3px 0; }
.fund-list { display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:0 12px; }
.failed-attempt { display:block; color:#8b361f; }
.hashes dt { font-weight:650; }
.hashes dd { margin:3px 0 9px; overflow-wrap:anywhere; }
@media(max-width:480px) {
  .review-period { padding:8px; }
  .review-period>summary .muted { display:block; margin-left:12px; }
  .day-table th,.day-table td { padding-inline:4px; }
}
</style>
