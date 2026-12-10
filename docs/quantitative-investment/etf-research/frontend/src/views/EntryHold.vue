<script setup lang="ts">
import {computed, onBeforeUnmount, ref, shallowRef, watch} from 'vue';
import {useRoute, useRouter} from 'vue-router';
import {getJson} from '../state';
import {money, pct} from '../domain';
import {defaultReference, order, referenceQuery, reportUrl, signed, type Model, type Study, type Term} from '../entryHold';
import EntryHoldDetail from '../components/EntryHoldDetail.vue';

const route = useRoute();
const router = useRouter();
const study = shallowRef<Study>();
const error = ref('');
const heading = ref<HTMLElement>();
const detail = ref<InstanceType<typeof EntryHoldDetail>>();
const term = ref<Term>('full');
const periods = {full: '完整区间', '1': '持有 1 年', '2': '持有 2 年'};
const pairs = [
  {name: '量价', model: 'both_entry', reference: 'volume_daily'},
  {name: 'KDJ', model: 'kdj_entry', reference: 'kdj_daily'},
] as const;
const controller = new AbortController();

async function load() {
  error.value = '';
  try {
    const data = await getJson<Study>(reportUrl, controller.signal);
    if (data.dataVersion !== 'verified-2026-11-27' || data.parameters.fees !== 'base' ||
        order.some(m => !data.models[m] || !data.fullPeriod[m] || !data.periods[1][m] || !data.periods[2][m])) {
      throw Error('实验版本或分组不完整，请检查报告。');
    }
    study.value = data;
  } catch (e) {
    if (!controller.signal.aborted) error.value = (e as Error).message;
  }
}
onBeforeUnmount(() => controller.abort());
void load();

const selected = computed(() => {
  const {model = 'both_entry', reference, year = 'full'} = route.query;
  if (!study.value || !order.includes(model as Model) || !['full','1','2'].includes(String(year))) return;
  const id = model as Model;
  const other = reference === undefined ? defaultReference[id] : reference as Model;
  if (!order.includes(other) || id === other || typeof year !== 'string') return;
  const {start,end} = study.value.parameters;
  const worst = year === 'full' ? null : study.value.periods[year as '1'|'2'][id];
  if (worst && (!worst.worstStart || !worst.worstEnd)) return;
  return {model: id, reference: other, year: year as Term, start: worst?.worstStart ?? start, end: worst?.worstEnd ?? end};
});
watch(() => selected.value?.year, value => {
  if (value) term.value = value;
}, {immediate: true});

function inspect(model: Model, year: Term, reference = defaultReference[model]) {
  term.value = year;
  void router.push({query: {model, reference, year}}).then(() => {
    heading.value?.focus({preventScroll:true});
    heading.value?.scrollIntoView({block:'start'});
  });
}

function changeReference(reference: Model) {
  if (!selected.value) return;
  const day = detail.value?.currentDay ?? (typeof route.query.day === 'string' ? route.query.day : undefined);
  void router.push({query: referenceQuery(selected.value, reference, day)});
}

const summaries = computed(() => {
  const data = study.value;
  if (!data) return [];
  return pairs.map(pair => {
    const a = data.fullPeriod[pair.model], b = data.fullPeriod[pair.reference];
    return {...pair, a, b, delta: +a.pnl - +b.pnl, saved: +b.commission + +b.slippage - +a.commission - +a.slippage};
  });
});
const rows = computed(() => {
  const data = study.value;
  if (!data) return [];
  return order.map(model => ({
    model, name: data.models[model], total: data.fullPeriod[model],
    period: term.value === 'full' ? null : data.periods[term.value][model],
  }));
});
</script>

<template>
  <div class="page-title">
    <div>
      <h1>入场与持有</h1>
      <p v-if="study">沪深300 ETF 与国债 ETF · {{ study.parameters.start }} 至 {{ study.parameters.end }} · 每户 {{ money(study.parameters.capital) }} 元 · 基准费用</p>
    </div>
    <div class="study-links">
      <RouterLink class="primary-link" to="/entry-hold/study">长历史与费用对照</RouterLink>
      <a :href="reportUrl" target="_blank" rel="noopener">Agent 汇总 JSON ↗</a>
    </div>
  </div>
  <div v-if="error" role="alert"><p>{{ error }}</p><el-button @click="load">重新加载</el-button></div>
  <p v-else-if="!study" role="status">正在载入历史实验…</p>
  <template v-else>
    <section class="panel">
      <h2>只在入场时确认，净盈亏变化多少？</h2>
      <p>原版每天检查附加条件。入场版买入股票前才检查，持有后基础三项少于两票就转为全债。</p>
      <div class="pairs">
        <button v-for="pair in summaries" :key="pair.model" class="pair"
          :aria-pressed="selected?.model === pair.model && selected.reference === pair.reference && selected.year === 'full'"
          @click="inspect(pair.model, 'full', pair.reference)">
          <span class="pair-head"><strong>{{ pair.name }} · 入场版减原版</strong><span>查看同段走势 ↓</span></span>
          <strong class="amount" :class="+pair.delta >= 0 ? 'pass' : 'fail'">{{ signed(pair.delta) }} 元</strong>
          <span>成交 {{ pair.b.trades }} → {{ pair.a.trades }} 笔　5 日内买回 {{ pair.b.quickReentries }} → {{ pair.a.quickReentries }} 次</span>
          <span>佣金和滑点合计{{ pair.saved >= 0 ? '减少' : '增加' }} {{ money(Math.abs(pair.saved)) }} 元</span>
        </button>
      </div>
    </section>
    <section class="panel">
      <div class="section-head">
        <h2>九种规则对照</h2>
        <div class="terms" role="group" aria-label="比较期限">
          <button v-for="key in (['full','1','2'] as const)" :key="key"
            :aria-pressed="term === key" @click="term = key">{{ periods[key] }}</button>
        </div>
      </div>
      <p v-if="term === 'full'" class="muted">成交笔数含两只 ETF。买回指清空沪深300 ETF 后，在接下来 5 个交易日内重新持有。</p>
      <p v-else class="muted">每个交易日从现金独立起步，按实际日历天数年化。相邻窗口重叠，次数只描述历史样本。</p>
      <div class="table-scroll" tabindex="0" :aria-label="periods[term] + '统计'">
        <table class="results">
          <thead><tr>
            <th>模型</th>
            <template v-if="term === 'full'">
              <th>净盈亏（元）</th><th>最大回撤</th><th>成交笔数</th><th>佣金（元）</th>
              <th>滑点（元）</th><th>清仓次数</th><th>5 日内买回</th>
            </template>
            <template v-else>
              <th>满期</th><th>赚钱</th><th>亏损</th><th>持平</th><th>年化 ≥ 4%</th><th>最差盈亏（元）</th>
            </template>
            <th>{{ term === 'full' ? '详情' : '最差区间' }}</th>
          </tr></thead>
          <tbody>
            <tr v-for="r in rows" :key="r.model" :class="{current: selected?.model === r.model && selected.year === term}">
              <th scope="row">{{ r.name }}</th>
              <template v-if="r.period">
                <td data-label="满期">{{ r.period.count }}</td>
                <td data-label="赚钱">{{ r.period.profitable }}</td>
                <td data-label="亏损">{{ r.period.losing }}</td>
                <td data-label="持平">{{ r.period.flat }}</td>
                <td data-label="年化 ≥ 4%">{{ r.period.reached }}</td>
                <td data-label="最差盈亏（元）">{{ money(r.period.worstPnl) }}</td>
              </template>
              <template v-else>
                <td data-label="净盈亏（元）" :class="+r.total.pnl >= 0 ? 'pass' : 'fail'">{{ signed(r.total.pnl) }}</td>
                <td data-label="最大回撤">{{ pct(r.total.maxDrawdown) }}</td>
                <td data-label="成交笔数">{{ r.total.trades }}</td>
                <td data-label="佣金（元）">{{ money(r.total.commission) }}</td>
                <td data-label="滑点（元）">{{ money(r.total.slippage) }}</td>
                <td data-label="清仓次数">{{ r.total.exits }}</td>
                <td data-label="5 日内买回">{{ r.total.quickReentries }}</td>
              </template>
              <td class="view">
                <button v-if="!r.period || r.period.count" class="text-button" @click="inspect(r.model, term)"
                  :aria-label="r.name + ' ' + periods[term] + (r.period ? ' 最差一期' : ' 同区间对照')">
                  <template v-if="r.period">{{ r.period.worstStart }} 至 {{ r.period.worstEnd }} ↓</template>
                  <template v-else>查看走势 ↓</template>
                </button>
                <span v-else>无满期窗口</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
    <section v-if="selected" class="panel">
      <div class="section-head">
        <h2 ref="heading" tabindex="-1">{{ study.models[selected.model] }} · {{ periods[selected.year] }}{{ selected.year === 'full' ? '' : '最差一期' }}</h2>
        <button v-if="selected.year !== 'full'" class="text-button" @click="inspect(selected.model,'full',selected.reference)">返回完整区间</button>
      </div>
      <div class="comparison">
        <strong>{{ selected.start }} 至 {{ selected.end }}</strong>
        <label>同区间参照
          <select :value="selected.reference" @change="changeReference(($event.target as HTMLSelectElement).value as Model)">
            <option v-for="id in order.filter(id => id !== selected?.model)" :key="id" :value="id">{{ study.models[id] }}</option>
          </select>
        </label>
      </div>
      <EntryHoldDetail ref="detail" :key="[selected.model,selected.reference,selected.start,selected.end].join('/')"
        :selection="selected" :study="study"/>
    </section>
    <div v-else role="alert" class="notice">该链接的模型或区间无效，请在表中选择一组查看。</div>
  </template>
</template>

<style scoped>
.study-links { display:flex; flex-wrap:wrap; gap:8px 16px; align-items:center; }
.pairs { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px; }
.pair { display:grid; gap:6px; padding:14px 18px; background:var(--workbench-surface); color:var(--workbench-muted); border:1px solid var(--workbench-border); border-radius:6px; font-size:13px; line-height:1.6; text-align:left; font-variant-numeric:tabular-nums; }
.pair:hover, .pair[aria-pressed=true] { background:#f0f7fa; border-color:#457c94; }
.pair-head { display:flex; align-items:baseline; justify-content:space-between; flex-wrap:wrap; color:var(--el-color-primary); }
.pair-head strong { color:var(--workbench-text); font-size:15px; }
.amount { font-size:clamp(20px,2vw,27px); line-height:1.3; }
.terms { display:flex; gap:3px; background:#edf2f5; border-radius:6px; padding:3px; }
.terms button { color:var(--workbench-muted); padding:8px 14px; font-size:13px; border:0; border-radius:5px; background:transparent; }
.terms button[aria-pressed=true] { background:#235e79; color:white; font-weight:600; }
.results th, .results td { padding:6px 10px; }
.results .current { background:#edf5f8; }
.comparison, .comparison label { display:flex; flex-wrap:wrap; gap:8px 18px; align-items:center; }
.comparison { justify-content:space-between; }
.comparison select { width:auto; margin:0; }
@media (max-width:760px) {
  .pairs { grid-template-columns:1fr; gap:10px; }
  .pair { font-size:12px; padding:12px; }
  .terms { flex:1; }
  .terms button { flex:1; padding-inline:4px; min-height:42px; white-space:nowrap; }
  .results, .results tbody { display:block; }
  .results thead { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); }
  .results tr { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px 12px; padding:12px; border-bottom:1px solid var(--workbench-border); }
  .results td, .results th { padding:0; text-align:left; border:0; white-space:normal; }
  .results th, .view { grid-column:1/-1; font-weight:650; }
  .results td[data-label]::before { display:block; content:attr(data-label); color:var(--workbench-muted); font-size:12px; }
  .results .view button { min-height:42px; padding-inline:0; text-align:left; }
}
</style>
