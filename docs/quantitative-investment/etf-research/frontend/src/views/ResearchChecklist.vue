<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { apiUrl } from '../domain';
import { getJson, market, options } from '../state';

type Comparison = 'policy' | 'etf' | 'margin' | 'combined';
type Gates = { pairs: number; folds: number; policyEvents: number };
type Assessment = {
  completedPairs: number | null;
  folds: number | null;
  policyEvents: number | null;
  shortfall: Gates | null;
};
type Progress = {
  reportedAt: string;
  firstQualifiedArchive: { date: string; midtermOn: string; finalOn: string } | null;
  latestQualifiedEvidence: { session: string; status: string } | null;
  sessions: { day: string; expected: boolean; status: string }[];
  counts: { expected: number; qualified: number };
  decisionCounts: { expected: number; eligibleInputDays: number };
  labelCounts: { due: number; ready: number; holding: number };
  labelQueue?: { nextMaturity: { notBefore: string } | null };
  evaluation: {
    status: string;
    archiveState: string;
    assessedAt: string | null;
    archiveIssues: { unverified: number };
    thresholds: Gates;
    comparisons: Partial<Record<Comparison, Assessment>>;
    studySchedule: {
      phase: 'initial_training' | 'out_of_sample' | 'observation_period_elapsed';
      firstHoldoutOn: string;
      folds: { missingCalendarYear: number | null }[];
    } | null;
  };
};

const endpoint = '/api/v1/research/observation';
const comparisons: { id: Comparison; label: string; policy: boolean }[] = [
  { id: 'policy', label: '政策', policy: true },
  { id: 'etf', label: 'ETF 份额净值', policy: false },
  { id: 'margin', label: '两融', policy: false },
  { id: 'combined', label: '组合', policy: true },
];
const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hour12: false,
});
const data = ref<Progress>();
const busy = ref(false);
const failed = ref(false);
const lifecycle = new AbortController();
const admittedThrough = computed(() => {
  const through = options.value?.evidence?.through;
  return through === options.value?.last ? through : undefined;
});
const qualifiedThrough = computed(() => {
  const archive = data.value?.latestQualifiedEvidence;
  return archive?.status === 'verified' ? archive.session : undefined;
});
const awaitingDay = computed(() => {
  const latest = data.value?.sessions.find(row => row.expected);
  return latest?.status !== 'qualified' ? latest?.day : undefined;
});
const milestones = computed(() => {
  const origin = data.value?.firstQualifiedArchive;
  return origin ? [
    { label: '观察起点', date: origin.date },
    { label: '首个样本外季度', date: data.value?.evaluation.studySchedule?.firstHoldoutOn },
    { label: '6 个月复盘', date: origin.midtermOn },
    { label: '12 个月结题', date: origin.finalOn },
  ] : [];
});
const phase = computed(() => {
  if (!milestones.value.length) return '等待首份合格归档';
  switch (data.value?.evaluation.studySchedule?.phase) {
    case 'initial_training': return '积累初期训练样本';
    case 'out_of_sample': return '样本外观察进行中';
    case 'observation_period_elapsed': return '已满 12 个月';
    default: return '研究阶段待核验';
  }
});
const calendarUnknownYears = computed(() => [...new Set((data.value?.evaluation.studySchedule?.folds ?? [])
  .map(fold => fold.missingCalendarYear).filter(year => year !== null))].sort());
const evaluationStatus = computed(() => {
  const evaluation = data.value?.evaluation;
  if (!evaluation) return '等待评估';
  if (evaluation.archiveState === 'unverified' || evaluation.archiveIssues.unverified > 0
      || evaluation.status === 'final_evidence_unverified') return '评估归档待核验';
  if (evaluation.archiveState !== 'verified' || evaluation.status === 'observation_origin_pending') return '等待评估归档';
  if (evaluation.status === 'evaluation_available') return '结题评估已核验';
  if (evaluation.status === 'final_labels_pending') return '等待最后的五日标签';
  if (evaluation.studySchedule?.phase === 'observation_period_elapsed') return '等待结题评估';
  if (gates.value.every(group => group.metrics.every(metric => metric.count != null && metric.count >= metric.threshold))) {
    return '数量达到门槛，继续观察';
  }
  return '继续积累样本';
});
const gates = computed(() => {
  if (!data.value) return [];
  const { comparisons: assessed, thresholds, status, archiveState } = data.value.evaluation;
  const hasAssessment = archiveState === 'verified' && status !== 'observation_origin_pending';
  return comparisons.map(({ id, label, policy }) => {
    const group = hasAssessment ? assessed[id] : undefined;
    const metrics = [
      { label: '配对日', count: group?.completedPairs, threshold: thresholds.pairs, remaining: group?.shortfall?.pairs },
      { label: '样本外季度', count: group?.folds, threshold: thresholds.folds, remaining: group?.shortfall?.folds },
    ];
    if (policy) metrics.push({ label: '独立政策事件', count: group?.policyEvents,
      threshold: thresholds.policyEvents, remaining: group?.shortfall?.policyEvents });
    return { id, label, metrics };
  });
});

async function refresh() {
  busy.value = true;
  failed.value = false;
  try {
    data.value = await getJson<Progress>(endpoint, lifecycle.signal);
  } catch {
    if (!lifecycle.signal.aborted) failed.value = true;
  } finally {
    busy.value = false;
  }
}

onMounted(refresh);
onBeforeUnmount(() => lifecycle.abort());
</script>

<template>
  <section class="home-data-status" aria-labelledby="home-data-heading">
    <h2 id="home-data-heading">当前数据状态</h2>
    <dl class="data-cutoffs">
      <div>
        <dt>18 户前瞻估值</dt>
        <dd><time v-if="market?.asOf" :datetime="market.asOf">{{ market.asOf }}</time><span v-else>待核验</span></dd>
        <dd v-if="market" class="cutoff-note">{{ market.sessions }} 个收盘估值日</dd>
      </div>
      <div>
        <dt>四只 ETF 回测行情</dt>
        <dd><time v-if="admittedThrough" :datetime="admittedThrough">{{ admittedThrough }}</time><span v-else>待核验</span></dd>
        <dd v-if="admittedThrough" class="cutoff-note">最新核验版截止日</dd>
      </div>
      <div aria-live="polite">
        <dt>独立研究资料</dt>
        <dd><time v-if="qualifiedThrough" :datetime="qualifiedThrough">{{ qualifiedThrough }}</time><span v-else>待核验</span></dd>
        <dd v-if="data || failed" class="cutoff-note">
          <span v-if="data">{{ data.counts.qualified }} / {{ data.counts.expected }} 日合格</span>
          <span v-if="awaitingDay"> · {{ awaitingDay }} 尚未合格</span>
          <span v-if="data?.latestQualifiedEvidence?.status === 'unverified'"> · 原件待核验</span>
          <span v-if="failed">{{ data ? ' · 刷新失败，显示上次读数' : '读取失败' }}</span>
        </dd>
      </div>
    </dl>
  </section>
  <section class="panel" aria-labelledby="research-checklist-title" :aria-busy="busy">
    <div class="section-head">
      <h2 id="research-checklist-title">独立前瞻研究</h2>
      <el-button :loading="busy" @click="refresh">刷新清单</el-button>
    </div>
    <p v-if="failed" role="alert" class="fail">
      {{ data ? '刷新失败，以下为上次核验的进度。' : '暂时无法读取研究状态。' }}
    </p>
    <p v-else-if="!data" role="status" class="muted">读取研究进度中…</p>
    <template v-if="data">
      <div class="study-timeline">
        <div class="study-timeline-head">
          <h3>研究时间表</h3>
          <p class="study-phase">{{ phase }}</p>
        </div>
        <dl v-if="milestones.length" class="study-dates">
          <div v-for="item in milestones" :key="item.label">
            <dt>{{ item.label }}</dt>
            <dd><time v-if="item.date" :datetime="item.date">{{ item.date }}</time><span v-else>待核验</span></dd>
          </div>
        </dl>
        <p v-if="calendarUnknownYears.length" class="muted calendar-pending">
          {{ calendarUnknownYears.join('、') }} 年交易日历待核验。
        </p>
      </div>
      <p class="muted checklist-time">数据读取时间 <time :datetime="data.reportedAt">{{ clock.format(new Date(data.reportedAt)) }}</time>（北京时间）</p>
      <ol class="checklist">
        <li>
          <h3>采集并核验公开资料</h3>
          <p><strong>{{ data.counts.qualified }} / {{ data.counts.expected }}</strong> 个应采交易日通过</p>
          <p class="muted">包括政策原文、两只 ETF 份额净值和沪市市场数据。</p>
        </li>
        <li>
          <h3>保存盘前模型输入</h3>
          <p><strong>{{ data.decisionCounts.eligibleInputDays }} / {{ data.decisionCounts.expected }}</strong> 个应决策日有合格输入</p>
          <p class="muted">到点保存当时可用的证据，供后续检查。</p>
        </li>
        <li>
          <h3>核算持有五日的结果</h3>
          <p><strong>{{ data.labelCounts.ready }} / {{ data.labelCounts.due }}</strong> 个到期窗口已核验，{{ data.labelCounts.holding }} 个仍在持有期</p>
          <p v-if="data.labelQueue?.nextMaturity" class="muted">
            下一期最早可核对时间 {{ clock.format(new Date(data.labelQueue.nextMaturity.notBefore)) }}。
          </p>
        </li>
        <li class="research-gate">
          <div class="study-timeline-head">
            <h3>样本外检验门槛</h3>
            <p>{{ evaluationStatus }}</p>
          </div>
          <p v-if="data.evaluation.assessedAt" class="muted">
            最近评估 <time :datetime="data.evaluation.assessedAt">{{ clock.format(new Date(data.evaluation.assessedAt)) }}</time>
          </p>
          <div class="gate-groups">
            <div v-for="group in gates" :key="group.id" class="gate-group">
              <h4>{{ group.label }}</h4>
              <dl class="gate-metrics">
                <div v-for="metric in group.metrics" :key="metric.label">
                  <dt>{{ metric.label }}</dt>
                  <dd>{{ metric.count ?? '未知' }} / {{ metric.threshold }}
                    <small v-if="metric.count != null && metric.remaining">还差 {{ metric.remaining }}</small>
                  </dd>
                </div>
              </dl>
            </div>
          </div>
        </li>
      </ol>
    </template>
    <div class="actions">
      <RouterLink to="/policy">查看缺证与训练详情</RouterLink>
      <a v-if="data" :href="apiUrl(endpoint, { asOf: data.reportedAt })" target="_blank" rel="noopener">Agent 同时点结果 · JSON</a>
    </div>
  </section>
</template>

<style scoped>
.home-data-status { margin-block: 0 18px; }
.home-data-status h2 { color: var(--workbench-muted); font-size: .91rem; margin: 0 0 7px; }
.data-cutoffs {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin: 0;
  border: 1px solid var(--workbench-border);
  border-radius: 6px;
  background: var(--workbench-surface);
}
.data-cutoffs > div { min-width: 0; padding: 10px 14px; }
.data-cutoffs > div + div { border-inline-start: 1px solid var(--workbench-border); }
.data-cutoffs dt { font-size: .87rem; font-weight: 600; }
.data-cutoffs dd { margin: 3px 0 0; font-weight: 700; font-size: 1.17rem; font-variant-numeric: tabular-nums; }
.data-cutoffs .cutoff-note { color: var(--workbench-muted); font-weight: 400; font-size: .82rem; }
.study-timeline {
  padding: 14px;
  margin-block: 0 10px;
  border-inline-start: 3px solid #235e79;
  background: var(--workbench-background);
}
.study-timeline-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 10px; }
.study-timeline-head h3, .study-timeline-head p { margin: 0; }
.study-phase { color: #235e79; font-weight: 600; }
.study-dates { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 12px 0 0; }
.study-dates dt, .gate-metrics dt { color: var(--workbench-muted); font-size: .82rem; }
.study-dates dd, .gate-metrics dd { margin: 3px 0 0; font-variant-numeric: tabular-nums; }
.study-dates dd { font-weight: 600; }
.calendar-pending { margin: 8px 0 0; font-size: .85rem; }
.checklist-time { margin: 0 0 14px; font-size: .85rem; }
.checklist {
  padding: 0;
  margin: 0 0 16px;
  list-style: none;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.checklist > li {
  padding: 14px;
  border: 1px solid var(--workbench-border);
  border-radius: 6px;
}
.checklist h3 { margin: 0 0 5px; }
.checklist p { margin: 4px 0 0; }
.checklist strong { font-variant-numeric: tabular-nums; }
.research-gate { grid-column: 1 / -1; }
.gate-groups { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-top: 12px; }
.gate-group { background: var(--workbench-background); padding: 11px; }
.gate-group h4 { margin: 0 0 8px; }
.gate-metrics { display: flex; flex-wrap: wrap; gap: 8px 14px; margin: 0; }
.gate-metrics small { display: block; color: var(--workbench-muted); }
@media (max-width: 740px) {
  .data-cutoffs { grid-template-columns: minmax(0, 1fr); }
  .data-cutoffs > div { display: grid; grid-template-columns: minmax(0, 1fr) max-content; column-gap: 8px; align-items: baseline; }
  .data-cutoffs > div + div { border-inline-start: 0; border-block-start: 1px solid var(--workbench-border); }
  .data-cutoffs dd { margin: 0; }
  .data-cutoffs .cutoff-note { grid-column: 1 / -1; margin-top: 2px; }
  .study-dates { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .checklist, .gate-groups { grid-template-columns: minmax(0, 1fr); }
}
</style>
