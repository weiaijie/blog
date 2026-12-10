<script setup lang="ts">
import {computed, defineAsyncComponent, onBeforeUnmount, ref, shallowRef} from 'vue';
import {useRoute, useRouter} from 'vue-router';
import {getJson} from '../state';
import {apiUrl, money, names, pct} from '../domain';
import {explain, indicatorValue, reportUrl, signed, type Detail, type Study, type Model} from '../entryHold';
import type {Attribution, Fee, Range} from '../entryHoldStudy';
import type {Line} from './Chart.vue';
import EntryHoldDailyAttribution from './EntryHoldDailyAttribution.vue';

const Chart = defineAsyncComponent(() => import('./Chart.vue'));
const props = defineProps<{
  selection: {start: string; end: string; model: Model; reference: Model};
  study: Study;
  detailEndpoint?: string;
  studyFee?: Fee;
  studyScope?: Range;
}>();
// The enclosing view keys this component by the complete account interval and pair.
const {start, end, model, reference} = props.selection;
const endpoint = props.detailEndpoint ?? apiUrl(reportUrl + '-detail', {start, end, model, reference});
const route = useRoute(), router = useRouter();
const controller = new AbortController();
type StudyDetail = Detail & {scope?: Range; fees?: Fee; attribution?: Attribution};
const data = shallowRef<StudyDetail>();
const error = ref('');
const reasons: Record<string, string> = {
  filled: '已成交', cash_limited: '可用现金限制', opening_halt: '开盘停牌',
  known_ex_dividend_day: '除息日保护', conservative_9pct_buffer: '价格保护',
};

async function load() {
  error.value = '';
  try {
    const detail = await getJson<StudyDetail>(endpoint, controller.signal);
    const aligned = (id: Model) => {
      const rows = detail.models[id]?.curve;
      return rows?.length === detail.signals.length && rows[0].date === start && rows.at(-1)?.date === end &&
        rows.every((row, i) => row.date === detail.signals[i].date);
    };
    if (detail.dataVersion !== props.study.dataVersion || detail.start !== start || detail.end !== end ||
        detail.model !== model || detail.reference !== reference || !detail.signals.length ||
        !aligned(model) || !aligned(reference)) {
      throw Error('模型、日期或数据版本与所选区间不一致。');
    }
    if (props.studyScope && (detail.scope !== props.studyScope || detail.fees !== props.studyFee ||
        detail.attribution?.days.length !== detail.signals.length ||
        detail.signals.some((row,i) => row.date !== detail.attribution?.days[i].date))) {
      throw Error('费用档、研究范围或逐日归因与所选区间不一致。');
    }
    data.value = detail;
  } catch (e) {
    if (!controller.signal.aborted) error.value = (e as Error).message;
  }
}
onBeforeUnmount(() => controller.abort());
void load();

const accounts = computed(() => data.value ? [
  {id: model, color: '#147263', ...data.value.models[model]},
  {id: reference, color: '#bb602c', ...data.value.models[reference]},
] : []);
const lines = computed<Line[]>(() => {
  const series = accounts.value.flatMap(({color, curve, id}) => [
    {label: props.study.models[id], color, pane: 0, points: curve.map(r => ({date: r.date, value: +r.equity}))},
    {label: props.study.models[id], color, pane: 1, points: curve.map(r => ({date: r.date, value: +r.drawdown * 100}))},
  ]);
  if (data.value?.attribution) {
    series.push({label: '累计盈亏差额', color: '#5d417c', pane: 2,
      points: data.value.attribution.days.map(r => ({date:r.date, value:+r.cumulative}))});
  }
  return series;
});
const chartLabel = computed(() => data.value?.attribution
  ? '账户权益（元）、收盘回撤（%）与累计盈亏差额（元）。点选日期核对交易'
  : '上图为账户权益（元），下图为收盘回撤（%）。点选日期核对交易');
const days = computed(() => data.value?.signals ?? []);
const events = computed(() => days.value.flatMap((_, i) =>
  accounts.value.some(a => a.curve[i].orders.length) ? [i] : []));
const firstDifference = computed(() => {
  const [left, right] = accounts.value;
  const changed = left.curve.findIndex((row, i) => row.stock !== right.curve[i].stock);
  return changed >= 0 ? changed : (events.value[0] ?? 0);
});
const index = computed(() => {
  const selected = days.value.findIndex(s => s.date === route.query.day);
  return selected >= 0 ? selected : firstDifference.value;
});
const signal = computed(() => days.value[index.value]);
defineExpose({currentDay: computed(() => data.value ? signal.value.date : undefined)});
const previousEvent = computed(() => events.value.filter(i => i < index.value).at(-1));
const nextEvent = computed(() => events.value.find(i => i > index.value));
const audit = computed(() => accounts.value.map(a => ({
  id: a.id, color: a.color, row: a.curve[index.value], previous: a.curve[index.value - 1],
})));
function choose(day: string) {
  if (days.value.some(s => s.date === day)) void router.replace({query: {...route.query, day}});
}
function jump(i?: number) {
  if (i !== undefined && days.value[i]) choose(days.value[i].date);
}
</script>

<template>
  <div class="actions">
    <a :href="endpoint" target="_blank" rel="noopener">Agent 逐日明细 JSON ↗</a>
    <RouterLink v-if="data" :to="{query: {...route.query, model, reference, day: signal.date}}">本日复现链接</RouterLink>
  </div>
  <div v-if="error" role="alert"><p>{{ error }}</p><el-button @click="load">重新加载明细</el-button></div>
  <p v-else-if="!data" role="status">正在核对两组持仓与交易…</p>
  <template v-else>
    <div class="pair-grid">
      <div v-for="a in accounts" :key="a.id" :style="{'--ink': a.color}">
        <strong>{{ study.models[a.id] }}</strong>
        <p>净盈亏 {{ signed(a.pnl) }} 元　最大回撤 {{ pct(a.maxDrawdown) }}</p>
      </div>
    </div>
    <dl class="difference">
      <div><dt>所选减参照（元）</dt><dd>{{ signed(data.difference.net) }}</dd></div>
      <div><dt>价格贡献</dt><dd>{{ signed(data.difference.price) }}</dd></div>
      <div><dt>分红贡献</dt><dd>{{ signed(data.difference.dividend) }}</dd></div>
      <div><dt>佣金贡献</dt><dd>{{ signed(data.difference.commission) }}</dd></div>
      <div><dt>滑点贡献</dt><dd>{{ signed(data.difference.slippage) }}</dd></div>
    </dl>
    <Chart :lines="lines" :height="data.attribution ? 510 : 384" :label="chartLabel" @select="choose"/>
    <div class="day-controls">
      <el-button :disabled="previousEvent === undefined" @click="jump(previousEvent)">上次委托</el-button>
      <el-button :disabled="index === 0" @click="jump(index - 1)">前一日</el-button>
      <select aria-label="核对交易日" :value="signal.date" @change="choose(($event.target as HTMLSelectElement).value)">
        <option v-for="s in days" :key="s.date" :value="s.date">{{ s.date }}</option>
      </select>
      <el-button :disabled="index + 1 === days.length" @click="jump(index + 1)">后一日</el-button>
      <el-button :disabled="nextEvent === undefined" @click="jump(nextEvent)">下次委托</el-button>
    </div>
    <p v-if="route.query.day && signal.date !== route.query.day" role="alert" class="notice">链接中的日期超出当前交易日范围，已定位到 {{ signal.date }}。</p>
    <EntryHoldDailyAttribution v-if="data.attribution" :result="data.attribution" :day="signal.date" @select="choose"/>
    <h3 aria-live="polite">{{ signal.date }} · 开盘交易与收盘持仓</h3>
    <div class="pair-grid">
      <article v-for="{id,color,row,previous} in audit" :key="id" :style="{'--ink': color}">
        <strong>{{ study.models[id] }}</strong>
        <p v-if="row.orders.length && previous">
          <button class="text-button" @click="jump(index - 1)">{{ previous.date }} 收盘信号</button>
          {{ explain(id, previous, days[index - 1]) }}，目标{{ previous.regime === 'balanced' ? '股债各半' : '全债' }}。
        </p>
        <p v-else>开盘无委托</p>
        <ul v-if="row.orders.length" class="order-list">
          <li v-for="o in row.orders" :key="o.symbol + o.side">
            {{ names[o.symbol] }}{{ o.side === 'buy' ? '买入' : '卖出' }} {{ o.filled }} / {{ o.requested }} 份
            <span v-if="o.price != null">，模拟价 {{ Number(o.price).toFixed(3) }} 元，佣金 {{ money(o.fee) }} 元</span>
            · {{ reasons[o.reason] || o.reason }}
          </li>
        </ul>
        <p>沪深300 {{ row.stock }} 份　国债 {{ row.bond }} 份</p>
        <p>现金 {{ money(row.cash) }} 元　权益 {{ money(row.equity) }} 元</p>
        <p v-if="+row.receivables || +row.availableCash !== +row.cash">可用现金 {{ money(row.availableCash) }} 元　应收分红 {{ money(row.receivables) }} 元</p>
        <p class="decision"><b>收盘目标 · {{ row.regime === 'balanced' ? '股债各半' : '全债' }}</b>
          <span>{{ explain(id, row, signal) }}。</span>
          <span>{{ row.transition === 'hold' ? '延续上次目标' : index + 1 === days.length ? '已到区间末日' : '下一交易日按目标模拟执行' }}</span>
        </p>
      </article>
    </div>
    <h3>当日收盘指标 · 基础三项通过 {{ signal.votes }} 项</h3>
    <dl class="factors">
      <div><dt>较 120 日均线</dt><dd>{{ indicatorValue(signal.trend120, '%') }}</dd><small>高于 0 通过</small></div>
      <div><dt>60 日股票减国债</dt><dd>{{ indicatorValue(signal.relative60, '%') }}</dd><small>高于 0 通过</small></div>
      <div><dt>20 日年化波动</dt><dd>{{ indicatorValue(signal.vol20, '%') }}</dd><small>低于 25% 通过</small></div>
      <div><dt>较前 20 日均量</dt><dd>{{ indicatorValue(signal.volumeRatio, '倍') }}</dd><small>大于 1 倍为放量</small></div>
      <div><dt>沪深300 含分红日收益</dt><dd>{{ indicatorValue(signal.return, '%') }}</dd><small>大于 0 为上涨</small></div>
      <div><dt>KDJ · K / D</dt><dd>{{ Number(signal.k).toFixed(2) }} / {{ Number(signal.d).toFixed(2) }}</dd><small>K 高于 D 通过</small></div>
    </dl>
  </template>
</template>

<style scoped>
.pair-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; }
.pair-grid > * { padding:12px 16px; line-height:1.75; background:var(--workbench-background); border-left:3px solid var(--ink); }
.pair-grid strong { color:var(--ink); font-size:15px; }
.pair-grid p { margin:5px 0 0; font-size:13px; }
.pair-grid .text-button { padding:0; }
.order-list { font-size:13px; margin-block:8px; }
.decision { padding-top:8px; border-top:1px solid var(--workbench-border); }
.decision span { display:block; }
.difference, .factors { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:12px; margin:18px 0; font-variant-numeric:tabular-nums; }
.factors { grid-template-columns:repeat(3,minmax(0,1fr)); }
.factors div { padding:10px; background:var(--workbench-background); }
dt,small { color:var(--workbench-muted); font-size:12px; }
dd { margin:4px 0; font-size:16px; font-weight:650; }
.day-controls { display:flex; flex-wrap:wrap; gap:8px; }
.day-controls select { width:160px; margin:0; }
.day-controls .el-button { margin:0; min-height:40px; }
@media(max-width:940px) {
  .pair-grid { grid-template-columns:1fr; }
  .difference, .factors { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .difference div:first-child { grid-column:1/-1; }
  .day-controls { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:5px; }
  .day-controls select { grid-column:1/-1; grid-row:1; width:100%; }
  .day-controls .el-button { font-size:12px; padding:4px; min-height:44px; }
}
</style>
