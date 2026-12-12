<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, ref} from 'vue';
import Chart, {type Line} from '../components/Chart.vue';

type Numeric = string | number | null;
type Candle = [date: string, open: number, high: number, low: number, close: number];
type Day = [date: string, equityCny: Numeric, drawdownPct: Numeric];
type Order = {day: string; shares: number; fillPrice: Numeric; commissionCny: Numeric; transferFeeCny: Numeric; signalDay?: string; totalDebitCny?: Numeric};
type Scenario = {
  id: string; label: string; endingEquityCny: Numeric; pnlCny: Numeric; returnPct: Numeric; maxDrawdownPct: Numeric;
  peak: string | null; trough: string | null; recovery: string | null; orders: Order[]; daily: Day[];
  finalShares?: number; cashCny?: Numeric; marketValueCny?: Numeric;
  attribution: {pricePnlCny: Numeric; dividendsCny: Numeric; commissionCny: Numeric; transferFeesCny: Numeric; slippageCny: Numeric};
};
type Study = {
  asOf: string; symbol: string; name: string;
  coverage: {from: string; through: string; sessions: number; sources: string[]; quoteReadyAt?: string};
  sources: {label: string; url: string}[];
  financials: {label: string; netIncomeCny: Numeric; yoyPct: Numeric; source: string}[];
  observations: string[];
  peers: {code: string; name: string; comparison: string; source: string}[];
  banks: {code: string; name: string; nimPct: Numeric; nplPct: Numeric; cet1Pct: Numeric; dividendCny2025: Numeric; source: string}[];
  candles: Candle[]; scenarios: Scenario[];
  assumptions: {initialCashCny: Numeric; commissionRate: Numeric; minimumCommissionCny: Numeric; slippageBps: Numeric; transferRate: Numeric};
  limitations: string[]; notes?: string[];
  valuation?: {
    priceDay: string; closeCny: Numeric; reportDate: string; ttmNetIncomeCny: Numeric; ttmPe: Numeric;
    historyDividendYieldPct: Numeric; payoutRatio2025Pct: Numeric; operatingCashFlowYtdCny?: Numeric;
    operatingCashFlowYoyPct?: Numeric; liabilitiesToAssetsPct?: Numeric; source: string;
  };
};

const endpoint = '/stock-research.json';
const result = ref<Study>();
const loading = ref(true);
const error = ref('');
const selected = ref('');
const metric = ref<'equity' | 'drawdown'>('equity');
let pending: AbortController | undefined;

function amount(value: Numeric) {
  if (value == null || String(value).trim() === '') return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}
const decimals = new Intl.NumberFormat('zh-CN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const precise = new Intl.NumberFormat('zh-CN', {minimumFractionDigits: 4, maximumFractionDigits: 4});
function format(value: Numeric, unit = '', multiplier = 1, digits: 2 | 4 = 2) {
  const n = amount(value);
  return n == null ? '未知' : (digits === 4 ? precise : decimals).format(n * multiplier) + unit;
}
function sourceUrl(text: string) {
  try {
    const url = new URL(text);
    return ['https:', 'http:'].includes(url.protocol) ? url.href : undefined;
  } catch {
    return undefined;
  }
}

async function load() {
  pending?.abort();
  const controller = new AbortController();
  pending = controller;
  loading.value = true;
  error.value = '';
  result.value = undefined;
  try {
    const response = await fetch(endpoint, {cache: 'no-store', signal: controller.signal});
    if (response.status === 404) throw new Error('股票专题数据尚未发布（HTTP 404）。');
    if (!response.ok) throw new Error(`股票专题数据暂无法读取（HTTP ${response.status}）。`);
    const study: Study = await response.json();
    if (!study.coverage || !Array.isArray(study.candles) || !Array.isArray(study.scenarios)) {
      throw new Error('股票专题数据结构无法核验。');
    }
    if (controller.signal.aborted) return;
    result.value = study;
    selected.value = study.scenarios[0]?.id ?? '';
  } catch (failure) {
    if (!controller.signal.aborted) error.value = failure instanceof Error ? failure.message : '股票专题数据暂无法读取。';
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

const candles = computed(() => result.value?.candles.map(([date, open, high, low, close]) => ({date, open, high, low, close})));
const markers = computed(() => result.value?.scenarios.find(row => row.id === selected.value)?.orders.map(
  order => ({date: order.day, buy: true})));
const colors = ['#235e79', '#98672b'];
const lines = computed<Line[]>(() => result.value?.scenarios.map((row, index) => ({
  label: row.label, color: colors[index % colors.length]!,
  points: row.daily.flatMap(([date, equity, drawdown]) => {
    const value = amount(metric.value === 'equity' ? equity : drawdown);
    return value == null ? [] : [{date, value}];
  }),
})).filter(line => line.points.length) ?? []);
const attributionLabels = {
  pricePnlCny: '价格盈亏', dividendsCny: '分红', commissionCny: '佣金',
  transferFeesCny: '过户费', slippageCny: '滑点',
} as const;

onMounted(load);
onBeforeUnmount(() => pending?.abort());
</script>

<template>
  <div class="page-title stock-title">
    <div>
      <h1>股票专题</h1>
      <p>个人研究与历史模拟，使用虚拟本金。模拟标的为长江电力，同业与银行仅展示研究资料。</p>
    </div>
    <a v-if="result" class="primary-link" :href="endpoint" target="_blank" rel="noopener">Agent 同源 JSON</a>
  </div>
  <p v-if="loading" class="panel" role="status">正在加载股票专题数据…</p>
  <section v-else-if="error" class="panel" aria-labelledby="stock-error-title">
    <h2 id="stock-error-title">股票专题暂不可用</h2>
    <p role="alert">{{error}}</p>
    <el-button @click="load">重新加载</el-button>
  </section>
  <template v-else-if="result">
    <section class="panel" aria-labelledby="stock-candles-title">
      <div class="section-head">
        <div>
          <h2 id="stock-candles-title">{{result.name}} <span class="stock-code">{{result.symbol}}</span></h2>
          <p class="muted stock-context">未复权日 K · {{result.coverage.from}} 至 {{result.coverage.through}} · {{result.coverage.sessions}} 个交易日</p>
        </div>
        <label v-if="result.scenarios.length" class="marker-select">图上买入标记
          <select v-model="selected">
            <option value="">隐藏标记</option>
            <option v-for="row in result.scenarios" :key="row.id" :value="row.id">{{row.label}}</option>
          </select>
        </label>
      </div>
      <Chart v-if="candles?.length" :candles="candles" :markers="markers" :height="320" :label="result.name+'未复权日 K · 买入标记来自历史模拟'" />
      <p v-else class="muted">当前归档没有可展示的日 K。</p>
      <p class="muted stock-context">归档截至 {{result.asOf}}<span v-if="result.coverage.sources.length"> · 行情来源 {{result.coverage.sources.join('、')}}</span><span v-if="result.coverage.quoteReadyAt"> · 核验就绪 {{result.coverage.quoteReadyAt}}</span></p>
    </section>

    <section class="panel" aria-labelledby="stock-simulation-title">
      <div class="section-head">
        <h2 id="stock-simulation-title">建仓方式模拟</h2>
        <span class="muted">虚拟本金 {{format(result.assumptions.initialCashCny,' 元')}}</span>
      </div>
      <div v-if="result.scenarios.length" class="scenario-grid">
        <article v-for="row in result.scenarios" :key="row.id" class="scenario-card">
          <h3>{{row.label}}</h3>
          <p v-if="row.daily.length" class="muted stock-context">{{row.daily[0]![0]}} 至 {{row.daily.at(-1)![0]}}</p>
          <dl class="stats compact scenario-stats">
            <div><dt>期末账户资产</dt><dd>{{format(row.endingEquityCny,' 元')}}</dd></div>
            <div><dt>净盈亏</dt><dd>{{format(row.pnlCny,' 元')}}</dd></div>
            <div><dt>区间收益</dt><dd>{{format(row.returnPct,'%',1,4)}}</dd></div>
            <div><dt>最大收盘回撤</dt><dd>{{format(row.maxDrawdownPct,'%',1,4)}}</dd></div>
          </dl>
          <p v-if="row.cashCny != null" class="stock-balance">期末现金 {{format(row.cashCny,' 元')}}<span v-if="row.marketValueCny != null"> · 持仓市值 {{format(row.marketValueCny,' 元')}}</span><span v-if="row.finalShares != null"> · {{row.finalShares}} 股</span></p>
          <p class="muted stock-context">前高 {{row.peak ?? '未知'}} · 谷底 {{row.trough ?? '未知'}} · 恢复 {{row.recovery ?? (row.trough ? '截至期末未恢复' : '未知')}}</p>
          <details>
            <summary>模拟买入 {{row.orders.length}} 笔与盈亏明细</summary>
            <div v-if="row.orders.length" class="table-scroll" tabindex="0" :aria-label="row.label+'模拟买入明细'">
              <table>
                <thead><tr><th scope="col">交易日</th><th scope="col">信号日</th><th scope="col">股数</th><th scope="col">成交价（元）</th><th scope="col">佣金（元）</th><th scope="col">过户费（元）</th><th scope="col">本笔扣款（元）</th></tr></thead>
                <tbody><tr v-for="(order,i) in row.orders" :key="order.day+'-'+i"><th scope="row">{{order.day}}</th><td>{{order.signalDay ?? '未知'}}</td><td>{{order.shares}}</td><td>{{format(order.fillPrice,'',1,4)}}</td><td>{{format(order.commissionCny)}}</td><td>{{format(order.transferFeeCny)}}</td><td>{{format(order.totalDebitCny ?? null)}}</td></tr></tbody>
              </table>
            </div>
            <p v-else class="muted">这个区间没有模拟买入成交。</p>
            <dl class="stock-attribution">
              <div v-for="(label,key) in attributionLabels" :key="key"><dt>{{label}}</dt><dd>{{format(row.attribution[key],' 元')}}</dd></div>
            </dl>
          </details>
        </article>
      </div>
      <p v-else class="muted">尚无已归档的模拟结果。</p>
      <div v-if="lines.length" class="stock-chart-compare">
        <label class="marker-select">账户对照图
          <select v-model="metric"><option value="equity">账户资产（元）</option><option value="drawdown">收盘回撤（%）</option></select>
        </label>
        <ul class="stock-legend" aria-label="图例"><li v-for="line in lines" :key="line.label"><span :style="{backgroundColor:line.color}" aria-hidden="true"></span>{{line.label}}</li></ul>
        <Chart :lines="lines" :height="300" :label="metric==='equity' ? '建仓方式的每日账户资产（元）' : '建仓方式的每日收盘回撤（%）'" />
      </div>
      <p class="muted stock-context">佣金 {{format(result.assumptions.commissionRate,'%',100,4)}}，最低 {{format(result.assumptions.minimumCommissionCny,' 元')}} · 滑点 {{format(result.assumptions.slippageBps,' 基点')}} · 过户费率 {{format(result.assumptions.transferRate,'%',100,4)}}</p>
    </section>

    <section class="panel" aria-labelledby="stock-financial-title">
      <h2 id="stock-financial-title">长江电力披露</h2>
      <div v-if="result.valuation" class="stock-valuation">
        <h3>按核验收盘价估算</h3>
        <p class="muted stock-context">
          价格日 {{result.valuation.priceDay}} · 财报期末 {{result.valuation.reportDate}}
          · <a v-if="sourceUrl(result.valuation.source)" :href="sourceUrl(result.valuation.source)" target="_blank" rel="noopener">查看估值披露</a><span v-else>{{result.valuation.source}}</span>
        </p>
        <dl class="stock-valuation-list">
          <div><dt>收盘价</dt><dd>{{format(result.valuation.closeCny,' 元')}}</dd></div>
          <div><dt>滚动市盈率</dt><dd>{{format(result.valuation.ttmPe,' 倍')}}</dd></div>
          <div><dt>历史股息率</dt><dd>{{format(result.valuation.historyDividendYieldPct,'%')}}</dd></div>
          <div><dt>2025 年分红比例</dt><dd>{{format(result.valuation.payoutRatio2025Pct,'%')}}</dd></div>
          <div><dt>滚动归母净利润</dt><dd>{{format(result.valuation.ttmNetIncomeCny,' 元')}}</dd></div>
          <div v-if="result.valuation.operatingCashFlowYtdCny != null"><dt>年内经营现金流净额</dt><dd>{{format(result.valuation.operatingCashFlowYtdCny,' 元')}}</dd></div>
          <div v-if="result.valuation.operatingCashFlowYoyPct != null"><dt>年内经营现金流同比</dt><dd>{{format(result.valuation.operatingCashFlowYoyPct,'%')}}</dd></div>
          <div v-if="result.valuation.liabilitiesToAssetsPct != null"><dt>资产负债率</dt><dd>{{format(result.valuation.liabilitiesToAssetsPct,'%')}}</dd></div>
        </dl>
      </div>
      <div v-if="result.financials.length" class="table-scroll" tabindex="0" aria-label="长江电力披露指标">
        <table>
          <thead><tr><th scope="col">报告期</th><th scope="col">归母净利润（元）</th><th scope="col">同比</th><th scope="col">来源</th></tr></thead>
          <tbody><tr v-for="row of result.financials" :key="row.label"><th scope="row">{{row.label}}</th><td>{{format(row.netIncomeCny)}}</td><td>{{format(row.yoyPct,'%')}}</td><td><a v-if="sourceUrl(row.source)" :href="sourceUrl(row.source)" target="_blank" rel="noopener">查看披露</a><span v-else>{{row.source || '未知'}}</span></td></tr></tbody>
        </table>
      </div>
      <ul v-if="result.observations.length" class="stock-list"><li v-for="note in result.observations" :key="note">{{note}}</li></ul>
    </section>

    <section v-if="result.peers.length" class="panel" aria-labelledby="stock-peers-title">
      <h2 id="stock-peers-title">水电同业对照</h2>
      <ul class="stock-research-list">
        <li v-for="row in result.peers" :key="row.code"><strong>{{row.name}}</strong> <span class="stock-code">{{row.code}}</span><p>{{row.comparison}} <a v-if="sourceUrl(row.source)" :href="sourceUrl(row.source)" target="_blank" rel="noopener">查看披露</a><span v-else-if="row.source" class="muted">{{row.source}}</span></p></li>
      </ul>
    </section>

    <section v-if="result.banks.length" class="panel" aria-labelledby="stock-banks-title">
      <h2 id="stock-banks-title">银行财务参考</h2>
      <div class="table-scroll" tabindex="0" aria-label="银行披露指标">
        <table>
          <thead><tr><th scope="col">银行</th><th scope="col">净息差</th><th scope="col">不良贷款率</th><th scope="col">核心一级资本充足率</th><th scope="col">2025 年每股分红（元）</th><th scope="col">来源</th></tr></thead>
          <tbody><tr v-for="row in result.banks" :key="row.code"><th scope="row">{{row.name}} {{row.code}}</th><td>{{format(row.nimPct,'%')}}</td><td>{{format(row.nplPct,'%')}}</td><td>{{format(row.cet1Pct,'%')}}</td><td>{{format(row.dividendCny2025,'',1,4)}}</td><td><a v-if="sourceUrl(row.source)" :href="sourceUrl(row.source)" target="_blank" rel="noopener">查看披露</a><span v-else>{{row.source || '未知'}}</span></td></tr></tbody>
        </table>
      </div>
    </section>

    <section class="panel" aria-labelledby="stock-sources-title">
      <h2 id="stock-sources-title">取证与研究口径</h2>
      <ul v-if="result.limitations.length || result.notes?.length" class="stock-list"><li v-for="entry in [...result.limitations, ...(result.notes ?? [])]" :key="entry">{{entry}}</li></ul>
      <ul v-if="result.sources.length" class="stock-list">
        <li v-for="source in result.sources" :key="source.label+'-'+source.url"><a v-if="sourceUrl(source.url)" :href="sourceUrl(source.url)" target="_blank" rel="noopener">{{source.label}}</a><span v-else>{{source.label}}</span></li>
      </ul>
    </section>
  </template>
</template>

<style scoped>
.stock-title { align-items: flex-start; }
.stock-code { color:var(--workbench-muted); font-size:.82em; font-variant-numeric:tabular-nums; }
.stock-context { margin:4px 0; overflow-wrap:anywhere; }
.marker-select { flex:0 1 15rem; max-width:100%; }
.scenario-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,25rem),1fr)); gap:12px; }
.scenario-card { min-width:0; border:1px solid var(--workbench-border); border-radius:6px; padding:14px; }
.scenario-card h3 { margin:0 0 4px; }
.scenario-stats { gap:10px; margin:12px 0; }
.stock-balance { margin:0 0 5px; font-size:12px; font-variant-numeric:tabular-nums; }
.scenario-card details { margin-top:12px; }
.scenario-card summary { cursor:pointer; padding:9px 0; font-weight:600; }
.stock-attribution { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,7.5rem),1fr)); gap:9px; margin:12px 0 0; }
.stock-attribution dd { margin:4px 0 0; font-variant-numeric:tabular-nums; overflow-wrap:anywhere; }
.stock-attribution dt { color:var(--workbench-muted); font-size:12px; }
.stock-chart-compare { margin-top:16px; }
.stock-legend { list-style:none; display:flex; flex-wrap:wrap; gap:8px 16px; padding:0; margin:12px 0; }
.stock-legend li { display:flex; align-items:center; gap:6px; }
.stock-legend span { width:12px; height:3px; flex-shrink:0; }
.stock-valuation { border-bottom:1px solid var(--workbench-border); padding-bottom:12px; margin-bottom:14px; }
.stock-valuation h3 { margin:0 0 4px; font-size:15px; }
.stock-valuation-list { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,9rem),1fr)); gap:10px 14px; margin:12px 0 0; }
.stock-valuation-list dt { color:var(--workbench-muted); font-size:12px; }
.stock-valuation-list dd { margin:5px 0 0; overflow-wrap:anywhere; font-variant-numeric:tabular-nums; }
.stock-research-list { margin:0; padding:0; list-style:none; }
.stock-research-list li + li { border-top:1px solid var(--workbench-border); margin-top:12px; padding-top:12px; }
.stock-research-list p { margin:4px 0 0; overflow-wrap:anywhere; }
.stock-list { padding-left:20px; line-height:1.8; overflow-wrap:anywhere; }
@media(max-width:650px) {
  .marker-select { flex-basis:100%; }
  .scenario-card { padding:10px; }
  .scenario-stats dd { font-size:15px; }
}
</style>
