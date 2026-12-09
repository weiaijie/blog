<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { getJson } from '../state';

type Slot={at:string; state:string};
type Source={status:string;readyAt:string|null};
type VerifiedSource={timing:string;firstVerifiedAt:string|null;archiveSha256:string|null};
type QualifiedArchive={
  status:string;
  earliestArchive:{id:string;archiveSha256:string;archivedAt:string}|null;
  scheduledDeadlineAt:string|null;
};
type DecisionTiming={
  entryDay:string|null; status:string; eveningCutoffAt:string;
  decision:{cutoffAt:string;availableVariants:Record<string,boolean>}|null;
  sources:Record<string,VerifiedSource>;
  qualifiedArchiveAtDecision?:QualifiedArchive;
};
type Day={
  day:string; cutoffAt:string|null; qualification:string; scheduledAttempts:number; manualAttempts:number;
  verifiedSlots:number; slots:Slot[]; sources:Record<string,Source>; archiveIssues:{id:string;status:string}[];
  decisionTiming?:DecisionTiming;
};
type Comparison=
  | {status:'verified';asOf:string;pairedDecisions:number;variants:Record<string,{evening:number;actual:number}>;reportUrl:string}
  | {status:'unverified'|'outside_cutoff'};
type Report={
  asOf:string; targetSessions:number; trackedSessions:number; completedWindows:number; collecting:boolean;
  calendarUnknownYear:number|null; daysWithScheduledArchive:number; daysWithVerifiedTimer:number;
  qualifiedOnTime:number; days:Day[]; eveningComparison?:Comparison;
  qualifiedAtActualDecision?:Record<string,number>;
};
const endpoint='/api/v1/research/observation/continuity?decisionTiming=1';
const report=ref<Report>();
const agentEndpoint=computed(()=>report.value ? `${endpoint}&asOf=${encodeURIComponent(report.value.asOf)}` : endpoint);
const error=ref('');
const request=new AbortController();
const states:Record<string,string>={
  on_time:'按时合格', qualified_late:'迟到后合格', awaiting_cutoff:'等待截止',
  cutoff_unknown:'截止待核验', incomplete:'截止时数据未齐', no_scheduled_archive:'截止时无定时归档',
};
const slots:Record<string,string>={
  verified:'已核验定时时点', unconfirmed_clock:'归档存在，触发时点未核实',
  upcoming:'尚未到时', awaiting_archive:'等待归档', not_verified:'未见该时点的核验归档',
};
const sources:Record<string,string>={
  policy:'官方政策', '510300':'510300 份额净值', '511010':'511010 份额净值', turnover:'沪市成交额', margin:'沪市两融',
};
const labels:Record<string,string>={
  on_time:'已按时取得', late:'截止后取得', missing:'尚缺证据', cutoff_unknown:'已取得，截止待核验',
};
const variants:Record<string,string>={
  baseline:'量价基准', etf:'ETF 份额净值', margin:'沪市两融', policy:'政策事件', combined:'综合模型',
};
const timingLabels:Record<string,string>={
  same_evening:'当晚 22:20 前', later_before_decision:'晚间截止后、实际决定前',
  after_decision:'实际决定后', decision_not_verified:'已取得，盘前决定待核验', unverified:'暂无带定时证明的归档',
};
const archiveTimingLabels:Record<string,string>={
  available_at_decision:'实际决定时已齐', after_decision_by_deadline:'决定后到齐，赶上 08:55',
  after_deadline:'08:55 后到齐', no_qualified_archive:'完整归档仍缺', decision_unverified:'实际决定待核验',
};
const archiveTimingSummary=computed(()=>Object.entries(archiveTimingLabels).map(([key,label])=>({
  key,label,count:report.value?.qualifiedAtActualDecision?.[key] ?? 0,
})).filter(({key,count})=>count>0||key==='available_at_decision'||key==='after_decision_by_deadline'));
const decisions:Record<string,string>={
  pending:'等待盘前决定', pending_archive:'等待决定封存', missing:'截止后未见回执',
  missed_deadline:'错过截止', failed:'决定失败', unverified:'回执待核验', incomplete:'封存未完成',
  calendar_unknown:'下一交易日待核验', prelaunch:'决定任务尚未启动', not_scheduled:'该日无决定任务',
  study_origin_pending:'研究起点待核验', missing_inputs:'基准输入未齐', eligible_inputs:'输入已核验',
};
const time=(value:string)=>new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false});
onMounted(async()=>{
  try { report.value=await getJson<Report>(endpoint,request.signal); }
  catch(reason){ if(!request.signal.aborted) error.value=(reason as Error).message; }
});
onBeforeUnmount(()=>request.abort());
</script>

<template>
  <section class="continuity" aria-labelledby="continuity-title">
    <div class="continuity-head">
      <h3 id="continuity-title">首 20 个应采交易日</h3>
      <a :href="agentEndpoint" target="_blank" rel="noopener">Agent 同时点结果 ↗</a>
    </div>
    <p v-if="error" role="alert">{{error}}</p>
    <p v-else-if="!report" role="status">正在核对采集回执…</p>
    <template v-if="report">
      <p>已跟踪 {{report.trackedSessions}} / {{report.targetSessions}} 日 · 已过截止 {{report.completedWindows}} 日 · 截至 08:55 已齐 {{report.qualifiedOnTime}} 日</p>
      <ul v-if="report.qualifiedAtActualDecision" class="clock-totals" aria-label="实际决定时的完整归档">
        <li v-for="row in archiveTimingSummary" :key="row.key">{{row.label}} <strong>{{row.count}} 日</strong></li>
      </ul>
      <p class="muted">有定时归档 {{report.daysWithScheduledArchive}} 日 · 定时时点已核验 {{report.daysWithVerifiedTimer}} 日 · 以次一交易日 08:55 为截止</p>
      <p v-if="report.calendarUnknownYear" class="muted">{{report.calendarUnknownYear}} 年交易日历待核验。</p>
      <section v-if="report.eveningComparison?.status==='verified'" class="evening-comparison" aria-labelledby="timing-comparison-title">
        <div class="continuity-head">
          <h4 id="timing-comparison-title">只用晚间证据与实际盘前决定</h4>
          <a :href="report.eveningComparison.reportUrl" target="_blank" rel="noopener">核验报告 ↗</a>
        </div>
        <p class="muted">已归档的对照截至 {{time(report.eveningComparison.asOf)}}。数字是满足输入条件的决定次数。</p>
        <table>
          <thead><tr><th scope="col">模型</th><th scope="col">当晚 22:20</th><th scope="col">实际盘前</th></tr></thead>
          <tbody>
            <template v-for="(name,key) in variants" :key="key">
              <tr v-if="report.eveningComparison.variants[key]">
                <th scope="row">{{name}}</th>
                <td>{{report.eveningComparison.variants[key].evening}} / {{report.eveningComparison.pairedDecisions}}</td>
                <td>{{report.eveningComparison.variants[key].actual}} / {{report.eveningComparison.pairedDecisions}}</td>
              </tr>
            </template>
          </tbody>
        </table>
      </section>
      <p v-else-if="report.eveningComparison?.status==='unverified'" class="muted">已归档的晚间对照暂无法核验。</p>
      <details v-for="row in report.days" :key="row.day">
        <summary>{{row.day}} · {{states[row.qualification] ?? row.qualification}}</summary>
        <p class="muted">{{row.scheduledAttempts}} 次定时归档 · {{row.manualAttempts}} 次手工归档
          <template v-if="row.cutoffAt"> · 截止 {{time(row.cutoffAt)}}</template>
          <template v-if="row.archiveIssues.length"> · {{row.archiveIssues.length}} 份归档有待核验</template>
        </p>
        <div class="continuity-grids">
          <ul aria-label="来源就绪">
            <li v-for="(part,key) in row.sources" :key="key">{{sources[key] ?? key}} · {{labels[part.status] ?? part.status}}
              <small v-if="part.readyAt">{{time(part.readyAt)}}</small></li>
          </ul>
          <ul aria-label="定时时点核验">
            <li v-for="slot in row.slots" :key="slot.at">{{time(slot.at)}} · {{slots[slot.state] ?? slot.state}}</li>
          </ul>
        </div>
        <div v-if="row.decisionTiming" class="decision-timing">
          <h4>下一次盘前决定 <small v-if="row.decisionTiming.entryDay">{{row.decisionTiming.entryDay}}</small></h4>
          <p class="muted">{{decisions[row.decisionTiming.status] ?? '状态待核对'}}
            <template v-if="row.decisionTiming.decision"> · 证据读取 {{time(row.decisionTiming.decision.cutoffAt)}}</template>
          </p>
          <p v-if="row.decisionTiming.qualifiedArchiveAtDecision">
            完整归档 · {{archiveTimingLabels[row.decisionTiming.qualifiedArchiveAtDecision.status] ?? '待核验'}}
            <template v-if="row.decisionTiming.qualifiedArchiveAtDecision.earliestArchive">
              · {{time(row.decisionTiming.qualifiedArchiveAtDecision.earliestArchive.archivedAt)}}
            </template>
          </p>
          <ul v-if="row.decisionTiming.decision" class="variant-status" aria-label="模型输入资格">
            <li v-for="(name,key) in variants" :key="key">{{name}} · {{row.decisionTiming.decision.availableVariants[key] ? '满足条件' : '未满足'}}</li>
          </ul>
          <ul aria-label="带定时器证明的首次归档">
            <li v-for="(source,key) in row.decisionTiming.sources" :key="key">
              {{sources[key] ?? key}} · {{timingLabels[source.timing] ?? '状态待核对'}}
              <small v-if="source.firstVerifiedAt">{{time(source.firstVerifiedAt)}}</small>
            </li>
          </ul>
        </div>
      </details>
    </template>
  </section>
</template>

<style scoped>
.continuity{border-top:1px solid #d8e2e8;margin-top:18px;padding-top:14px}
.continuity-head{display:flex;align-items:center;justify-content:space-between;gap:6px 16px;flex-wrap:wrap}
.continuity-head h3{margin:0}
.continuity p{margin:8px 0}
.clock-totals{display:flex;flex-wrap:wrap;gap:6px 18px;list-style:none;padding:0;margin:8px 0;color:#31465e}
.clock-totals strong{font-variant-numeric:tabular-nums}
.continuity summary{cursor:pointer;padding:7px 0;font-weight:600}
.continuity-grids{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,275px),1fr));gap:10px 18px}
.continuity-grids ul{margin:0 0 10px;padding-inline-start:20px}
.continuity-grids li{margin:4px 0}
.continuity-grids small{color:#526b7b;margin-inline-start:6px}
.evening-comparison{margin:16px 0;padding:12px 14px;background:#f3f7fa;border:1px solid #d8e2e8;border-radius:8px}
.evening-comparison h4,.decision-timing h4{margin:0}
.evening-comparison table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
.evening-comparison th,.evening-comparison td{text-align:left;padding:7px 4px;border-bottom:1px solid #d8e2e8}
.evening-comparison th[scope=row]{font-weight:500}
.decision-timing{margin:8px 0 12px;padding:10px 12px;background:#f3f7fa;border-radius:8px}
.decision-timing ul{padding-inline-start:20px;margin:8px 0}
.decision-timing .variant-status{display:flex;flex-wrap:wrap;gap:6px 18px}
.decision-timing small{color:#526b7b}
</style>
