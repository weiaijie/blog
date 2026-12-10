<script setup lang="ts">
import {computed, ref, shallowRef, watch} from 'vue';
import {useRoute, useRouter} from 'vue-router';
import EntryHoldDetail from '../components/EntryHoldDetail.vue';
import {money, pct} from '../domain';
import {defaultReference, order, signed, type Model} from '../entryHold';
import {getJson} from '../state';
import {
  chooseStudy, recoveryText, studyDetailUrl, studyEntriesUrl, studyFees, studyRanges, studySummaryUrl,
  type Horizon, type Range, type StudyPick, type StudySummary,
} from '../entryHoldStudy';

const route = useRoute();
const router = useRouter();
const selection = computed(() => chooseStudy(route.query));
const fallback = chooseStudy({})!;
const draft = ref<StudyPick>({...fallback});
const summary = shallowRef<StudySummary>();
const error = ref('');
const formError = ref('');
const retry = ref(0);
const horizon = ref<Horizon>('1');
const detailHeading = ref<HTMLElement>();
const rangeBounds = computed(() => studyRanges[draft.value.scope]);
const summaryHref = computed(() => selection.value ? studySummaryUrl(selection.value) : '');
const detailHref = computed(() => selection.value ? studyDetailUrl(selection.value) : '');
const availableSessions = computed(() => new Set(summary.value?.sessions ?? []));
const modelLabels = computed(() => summary.value?.models);
const yearRows = computed(() => {
  const pick = selection.value;
  const years = summary.value?.yearGroups?.[horizon.value];
  if (!pick || !years) return [];
  return Object.entries(years).sort(([a],[b]) => a.localeCompare(b)).map(([year, models]) => ({
    year, selected: models[pick.model], reference: models[pick.reference],
  }));
});
const chains = computed(() => Object.entries(summary.value?.nonOverlappingChains ?? {})
  .map(([anchor, chain]) => ({anchor, ...chain[horizon.value]}))
  .filter(chain => chain.count > 0));
const compared = computed(() => {
  const pick = selection.value;
  return pick ? summary.value?.comparisonCounts?.[horizon.value]?.[pick.model]?.[pick.reference] : undefined;
});

watch(detailHref, () => {
  draft.value = {...(selection.value ?? fallback)};
  formError.value = '';
}, {immediate:true});

watch([summaryHref, retry], async ([href], _, onCleanup) => {
  summary.value = undefined;
  error.value = '';
  if (!href || !selection.value) return;
  const {fees, scope} = selection.value;
  const controller = new AbortController();
  onCleanup(() => controller.abort());
  try {
    const data = await getJson<StudySummary>(href, controller.signal);
    const range = studyRanges[scope];
    if (controller.signal.aborted) return;
    if (data.scope !== scope || data.parameters.fees !== fees || data.parameters.start !== range.start ||
        data.parameters.end !== range.end || data.sessions[0] !== range.start ||
        data.sessions.at(-1) !== range.end || data.dataVersion !== 'verified-2026-11-27' ||
        order.some(model => !data.models[model] || !data.fullPeriod[model] || !data.periods[1][model] || !data.periods[2][model])) {
      throw Error('汇总的交易日、费用或模型与研究设置不一致。');
    }
    summary.value = data;
  } catch (e) {
    if (!controller.signal.aborted) error.value = (e as Error).message;
  }
}, {immediate:true});

function chooseRange(scope: Range) {
  const {start,end} = studyRanges[scope];
  draft.value = {...draft.value, scope, start, end};
}

function chooseModel(model: Model) {
  draft.value = {...draft.value, model, reference: draft.value.reference === model ?
    defaultReference[model] : draft.value.reference};
}

function submit() {
  formError.value = '';
  const pick = chooseStudy(draft.value);
  if (!pick) {
    formError.value = '请选择两个不同模型，并填写研究范围内且按时间顺序排列的起止日。';
    return;
  }
  if (summary.value && pick.scope === selection.value?.scope &&
      (!availableSessions.value.has(pick.start) || !availableSessions.value.has(pick.end))) {
    formError.value = '起止日均须是已核验交易日，请更改日期。';
    return;
  }
  void router.push({query: pick});
}

function openWindow(model: Model, start: string, end: string) {
  const pick = selection.value;
  if (!pick) return;
  const reference = model === pick.reference ? defaultReference[model] : pick.reference;
  void router.push({query: {...pick, model, reference, start, end}}).then(() => {
    detailHeading.value?.focus({preventScroll:true});
    detailHeading.value?.scrollIntoView({block:'start'});
  });
}
</script>

<template>
  <div class="page-title">
    <div>
      <h1>入场与持有研究</h1>
      <p v-if="summary && selection">沪深300 ETF 与国债 ETF · {{ studyRanges[selection.scope].label }} · {{ summary.parameters.start }} 至 {{ summary.parameters.end }} · {{ money(summary.parameters.capital) }} 元</p>
    </div>
    <RouterLink class="primary-link" to="/entry-hold">原版对照</RouterLink>
  </div>

  <section class="panel">
    <h2>同一段行情对照</h2>
    <p>选定两种规则和一档费用，从同一起点以现金建仓。起止日期使用已核验交易日。</p>
    <form class="study-filters" @submit.prevent="submit">
      <label>研究范围
        <select :value="draft.scope" @change="chooseRange(($event.target as HTMLSelectElement).value as Range)">
          <option v-for="(option,id) in studyRanges" :key="id" :value="id">{{ option.label }}</option>
        </select>
      </label>
      <label>费用档
        <select v-model="draft.fees"><option v-for="(label,id) in studyFees" :key="id" :value="id">{{ label }}</option></select>
      </label>
      <label>起始交易日
        <input v-model="draft.start" type="date" required :min="rangeBounds.start" :max="rangeBounds.end">
      </label>
      <label>结束交易日
        <input v-model="draft.end" type="date" required :min="rangeBounds.start" :max="rangeBounds.end">
      </label>
      <label>所选模型
        <select :value="draft.model" :disabled="!modelLabels" @change="chooseModel(($event.target as HTMLSelectElement).value as Model)">
          <option v-for="id in order" :key="id" :value="id">{{ modelLabels?.[id] ?? id }}</option>
        </select>
      </label>
      <label>参照模型
        <select v-model="draft.reference" :disabled="!modelLabels">
          <option v-for="id in order.filter(id => id !== draft.model)" :key="id" :value="id">{{ modelLabels?.[id] ?? id }}</option>
        </select>
      </label>
      <el-button native-type="submit" type="primary">按所选设置查看</el-button>
    </form>
    <p v-if="formError" role="alert">{{ formError }}</p>
    <p v-if="!selection" role="alert">链接参数无效，请重新选择。</p>
  </section>

  <section v-if="error" class="panel" role="alert">
    <p>{{ error }}</p><el-button @click="retry++">重新加载</el-button>
  </section>
  <p v-else-if="selection && !summary" class="panel" role="status">正在载入费用与窗口统计…</p>
  <template v-if="selection && summary">
    <section class="panel">
      <div class="section-head">
        <div>
          <h2 ref="detailHeading" tabindex="-1">{{ summary.models[selection.model] }} 对 {{ summary.models[selection.reference] }}</h2>
          <p>{{ selection.start }} 至 {{ selection.end }} · {{ studyFees[selection.fees] }}</p>
        </div>
        <RouterLink v-if="selection.start !== summary.parameters.start || selection.end !== summary.parameters.end"
          :to="{query:{...selection,start:summary.parameters.start,end:summary.parameters.end}}">返回完整研究区间</RouterLink>
      </div>
      <EntryHoldDetail :key="detailHref" :selection="selection" :study="summary" :detail-endpoint="detailHref"
        :study-fee="selection.fees" :study-scope="selection.scope"/>
    </section>
    <section class="panel">
      <div class="section-head">
        <h2>完整研究区间</h2>
        <div class="agent-links">
          <a :href="summaryHref" target="_blank" rel="noopener">Agent 汇总 JSON ↗</a>
          <a :href="studyEntriesUrl(selection)" target="_blank" rel="noopener">Agent 逐窗 JSON ↗</a>
        </div>
      </div>
      <div class="table-scroll" tabindex="0" aria-label="完整研究区间各模型表现">
        <table class="study-table">
          <thead><tr><th scope="col">模型</th><th scope="col">净盈亏（元）</th><th scope="col">成交笔数</th>
            <th scope="col">佣金及滑点（元）</th><th scope="col">最大回撤</th><th scope="col">最深回撤恢复</th>
            <th scope="col">日均股票敞口</th></tr></thead>
          <tbody>
            <tr v-for="model in order" :key="model">
              <th scope="row">{{ summary.models[model] }}</th>
              <td>{{ signed(summary.fullPeriod[model].pnl) }}</td>
              <td>{{ summary.fullPeriod[model].trades }}</td>
              <td>{{ money(+summary.fullPeriod[model].commission + +summary.fullPeriod[model].slippage) }}</td>
              <td>{{ pct(summary.fullPeriod[model].maxDrawdown) }}</td>
              <td>
                <div>{{ recoveryText(summary.fullPeriod[model], summary.parameters.end) }}</div>
                <small v-if="summary.fullPeriod[model].drawdownLow">{{ summary.fullPeriod[model].drawdownPeak }} 前高 · {{ summary.fullPeriod[model].drawdownLow }} 谷底</small>
              </td>
              <td>{{ pct(summary.fullPeriod[model].stockExposure) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="panel">
      <div class="section-head">
        <h2>逐日起点窗口</h2>
        <div class="terms" role="group" aria-label="持有期限">
          <button type="button" :aria-pressed="horizon === '1'" @click="horizon = '1'">持有 1 年</button>
          <button type="button" :aria-pressed="horizon === '2'" @click="horizon = '2'">持有 2 年</button>
        </div>
      </div>
      <p>相邻窗口共享交易日。每个窗口独立以现金开始，按实际日历天数年化。</p>
      <p v-if="compared">所选相对参照共 {{ compared.count }} 个共同窗口，跑赢 {{ compared.wins }} 个、持平 {{ compared.ties }} 个、落后 {{ compared.losses }} 个。</p>
      <div class="table-scroll" tabindex="0" aria-label="满期与最差窗口统计">
        <table class="study-table">
          <thead><tr><th scope="col">模型</th><th scope="col">满期</th><th scope="col">赚钱</th><th scope="col">年化 ≥ 4%</th>
            <th scope="col">最差盈亏（元）</th><th scope="col">最差一期</th></tr></thead>
          <tbody>
            <tr v-for="model in order" :key="model">
              <th scope="row">{{ summary.models[model] }}</th>
              <td>{{ summary.periods[horizon][model].count }}</td>
              <td>{{ summary.periods[horizon][model].profitable }}</td>
              <td>{{ summary.periods[horizon][model].reached }}</td>
              <td>{{ summary.periods[horizon][model].worstPnl == null ? '—' : signed(summary.periods[horizon][model].worstPnl!) }}</td>
              <td>
                <button v-if="summary.periods[horizon][model].worstStart && summary.periods[horizon][model].worstEnd"
                  type="button" class="text-button" :aria-label="summary.models[model] + ' 最差一期'"
                  @click="openWindow(model, summary.periods[horizon][model].worstStart!, summary.periods[horizon][model].worstEnd!)">
                  {{ summary.periods[horizon][model].worstStart }} 至 {{ summary.periods[horizon][model].worstEnd }}
                </button>
                <span v-else>无满期窗口</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <h3>按起点年份</h3>
      <div class="table-scroll" tabindex="0" aria-label="所选模型与参照按起点年份对照">
        <table class="study-table">
          <thead><tr><th scope="col">起点年</th><th scope="col">满期</th><th scope="col">{{ summary.models[selection.model] }} · 赚钱 / 达标 / 最差（元）</th>
            <th scope="col">{{ summary.models[selection.reference] }} · 赚钱 / 达标 / 最差（元）</th></tr></thead>
          <tbody>
            <tr v-for="row in yearRows" :key="row.year">
              <th scope="row">{{ row.year }}</th><td>{{ row.selected.count }}</td>
              <td>{{ row.selected.profitable }} / {{ row.selected.reached }} / {{ row.selected.worstPnl == null ? '—' : signed(row.selected.worstPnl) }}</td>
              <td>{{ row.reference.profitable }} / {{ row.reference.reached }} / {{ row.reference.worstPnl == null ? '—' : signed(row.reference.worstPnl) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="panel">
      <h2>非重叠窗口</h2>
      <p>每个锚点下，相邻窗口只共享前一段的满期收盘，持仓与收益计算独立。不同锚点的结果可能共享交易日。</p>
      <div v-for="chain in chains" :key="chain.anchor">
        <h3>{{ chain.anchor }} 锚点 · {{ chain.count }} 个满期窗口</h3>
        <div class="table-scroll" tabindex="0" :aria-label="chain.anchor + ' 锚点按非重叠窗口对照'">
          <table class="study-table">
            <thead><tr><th scope="col">区间</th><th scope="col">{{ summary.models[selection.model] }}（元）</th>
              <th scope="col">{{ summary.models[selection.reference] }}（元）</th></tr></thead>
            <tbody>
              <tr v-for="window in chain.windows" :key="window.start">
                <th scope="row"><button class="text-button" type="button" @click="openWindow(selection.model,window.start,window.end)">{{ window.start }} 至 {{ window.end }}</button></th>
                <td>{{ signed(window.pnl[selection.model]) }}</td><td>{{ signed(window.pnl[selection.reference]) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="chain.tail">末段 {{ chain.tail.start }} 至 {{ chain.tail.through }}，距周年 {{ chain.tail.anniversary }} 还有 {{ chain.tail.calendarDaysShort }} 个日历日。</p>
      </div>
      <p v-if="!chains.length">当前范围无满期的非重叠窗口。</p>
    </section>
  </template>
</template>

<style scoped>
.study-filters { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,165px),1fr)); align-items:end; gap:12px; }
.study-filters label { display:grid; gap:5px; font-size:13px; }
.study-filters input, .study-filters select { min-width:0; width:100%; min-height:42px; margin:0; }
.study-filters .el-button { min-height:42px; }
.study-table th, .study-table td { padding:7px 10px; white-space:nowrap; }
.agent-links { display:flex; flex-wrap:wrap; gap:8px 16px; }
.terms { display:flex; gap:4px; }
.terms button { padding:7px 12px; min-height:40px; border:1px solid var(--workbench-border); border-radius:5px; }
.terms button[aria-pressed=true] { background:#235e79; color:white; }
</style>
