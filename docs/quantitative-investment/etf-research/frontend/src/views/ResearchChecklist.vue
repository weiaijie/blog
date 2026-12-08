<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue';
import { getJson } from '../state';

type Comparison = 'policy' | 'etf' | 'margin' | 'combined';
type Progress = {
  reportedAt: string;
  counts: { expected: number; qualified: number };
  decisionCounts: { expected: number; eligibleInputDays: number };
  labelCounts: { due: number; ready: number; holding: number };
  labelQueue?: { nextMaturity: { notBefore: string } | null };
  evaluation: {
    thresholds: { pairs: number };
    comparisons: Partial<Record<Comparison, { completedPairs: number | null }>>;
  };
};

const endpoint = '/api/v1/research/observation';
const comparisons: { id: Comparison; label: string }[] = [
  { id: 'policy', label: '政策' },
  { id: 'etf', label: 'ETF 份额净值' },
  { id: 'margin', label: '两融' },
  { id: 'combined', label: '组合' },
];
const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hour12: false,
});
const data = ref<Progress>();
const busy = ref(false);
const failed = ref(false);
const lifecycle = new AbortController();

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
  <section class="panel" aria-labelledby="research-checklist-title" :aria-busy="busy">
    <div class="section-head">
      <h2 id="research-checklist-title">前瞻研究清单</h2>
      <el-button :loading="busy" @click="refresh">刷新清单</el-button>
    </div>
    <p v-if="failed" role="alert" class="fail">
      {{ data ? '刷新失败，以下为上次核验的进度。' : '暂时无法读取研究状态。' }}
    </p>
    <p v-else-if="!data" role="status" class="muted">读取研究进度中…</p>
    <template v-if="data">
      <p class="muted checklist-time">数据读取时间 {{ clock.format(new Date(data.reportedAt)) }}（北京时间）</p>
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
        <li>
          <h3>检验模型能否改进结果</h3>
          <p>各组已完成的样本外配对日</p>
          <dl class="checklist-pairs">
            <div v-for="{ id, label } in comparisons" :key="id">
              <dt>{{ label }}</dt>
              <dd>{{ data.evaluation.comparisons[id]?.completedPairs ?? '未知' }} / {{ data.evaluation.thresholds.pairs }}</dd>
            </div>
          </dl>
        </li>
      </ol>
    </template>
    <div class="actions">
      <RouterLink to="/policy">查看缺证与训练详情</RouterLink>
      <a :href="endpoint" target="_blank" rel="noopener">Agent 同源结果 · JSON</a>
    </div>
  </section>
</template>

<style scoped>
.checklist-time { margin: 0 0 14px; }
.checklist {
  padding: 0;
  margin: 0 0 16px;
  list-style: none;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.checklist > li {
  padding: 14px;
  border: 1px solid #d8e2e8;
  border-radius: 6px;
}
.checklist h3 { margin: 0 0 5px; }
.checklist p { margin: 4px 0 0; }
.checklist strong, .checklist-pairs { font-variant-numeric: tabular-nums; }
.checklist-pairs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 3px 9px;
  margin: 6px 0 0;
  font-size: 12px;
}
.checklist-pairs > div { display: flex; justify-content: space-between; gap: 4px; }
.checklist-pairs dd { margin: 0; white-space: nowrap; }
@media (max-width: 740px) { .checklist { grid-template-columns: minmax(0, 1fr); } }
</style>
