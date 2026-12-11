<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, ref, shallowRef} from 'vue';
import {expansionAPI, shanghaiClock} from '../etfExpansion';
import {getJson} from '../state';

type Iopv = {valueCny:string; gapPct:string; disseminatedAt:string|null};
type FundTiming = {
  code:string;
  name:string;
  tradingDay:string;
  localCloseAt:string;
  closeCny:string;
  sameValuationNav:{
    valueCny:string; observedAt:string; gapPct:string; independentMatch?:boolean;
    sourcePath?:string; previousEmptyAt?:string;
    regulatoryCrossCheck?:{valueCny:string; observedAt:string; sourcePath:string};
  }|null;
  navKnownAtClose:{valueCny:string; valuationDay:string; publishedAt:string}|null;
  closingNavPremiumPct:string|null;
  creationBasket:{navCny:string; valuationDay:string; gapPct:string; lastModifiedAt:string|null}|null;
  dayIopv:Iopv|null;
  minuteIopv:(Iopv & {minuteLabel:string})|null;
  sourcePath:string;
};
type FxTiming = {
  day:string;
  currency:string;
  cnyPerUnit:string;
  referenceAt:string;
  observedAt:string;
  kind:'central_parity'|'domestic_reference';
};
type CloseChange = {
  code:string;
  name:string;
  firstTradingDay:string;
  lastTradingDay:string;
  status:'available'|'missing_same_day_nav';
  marketPriceChangeCny:string;
  marketReturnPct:string;
  navDrivenChangeCny:string|null;
  premiumDrivenChangeCny:string|null;
  premiumChangePp:string|null;
  missingNavDates:string[];
  marketFxCurrency:'HKD'|'USD';
  marketFx1500ReturnPct:string|null;
  reconciliationErrorCny:string|null;
};
type TimingReport = {
  asOf:string;
  rows:FundTiming[];
  fxRows:FxTiming[];
  sources:{label:string; path:string}[];
  changes?:CloseChange[];
};

const endpoint = expansionAPI + '/cross-border-timing';
const sourceRoot = 'docs/quantitative-investment/etf-research/';
const report = shallowRef<TimingReport>();
const selectedDay = ref('');
const error = ref('');
const loading = ref(true);
let request:AbortController|undefined;

const days = computed(() => {
  const quoteDays = report.value?.rows.map(row => row.tradingDay) ?? [];
  const referenceDays = report.value?.fxRows.map(row => row.day) ?? [];
  return Array.from(new Set([...quoteDays,...referenceDays])).sort().reverse();
});
const rows = computed(() => report.value?.rows.filter(row => row.tradingDay === selectedDay.value) ?? []);
const fxRows = computed(() => report.value?.fxRows.filter(row => row.day === selectedDay.value) ?? []);
const changes = computed(() => report.value?.changes ?? []);

function sourceUrl(path:string) {
  const relative = path.startsWith(sourceRoot) ? path.slice(sourceRoot.length) : path;
  const parts = relative.split('/');
  if (/[\\:\x00-\x1f]/.test(relative) || parts.some(part => !part || part === '.' || part === '..')) return '';
  return 'https://github.com/weiaijie/blog/blob/redesign-pc/' + sourceRoot + parts.map(encodeURIComponent).join('/');
}

function signed(value:string) {
  return (Number(value) > 0 ? '+' : '') + value;
}

const percent = (value:string) => signed(value) + '%';
const monthDay = (day:string) => Number(day.slice(5,7)) + '月' + Number(day.slice(8)) + '日';

function minuteLabel(value:string) {
  return value.includes('T') ? shanghaiClock(value) : value;
}

async function load() {
  request?.abort();
  const controller = new AbortController();
  request = controller;
  loading.value = true;
  error.value = '';
  try {
    const result = await getJson<TimingReport>(endpoint,controller.signal);
    if (!Array.isArray(result.rows) || !Array.isArray(result.fxRows) || !Array.isArray(result.sources)) {
      throw Error('跨境时点数据不完整。');
    }
    if (controller.signal.aborted) return;
    report.value = result;
    if (!days.value.includes(selectedDay.value)) selectedDay.value = days.value[0] ?? '';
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
  <section class="panel" aria-labelledby="expansion-cross-border-title">
    <div class="section-head">
      <h2 id="expansion-cross-border-title">跨境净值与折溢价</h2>
      <a :href="endpoint" target="_blank" rel="noopener">Agent 跨境时点 JSON ↗</a>
    </div>
    <p v-if="loading" class="muted" role="status">正在载入跨境时点证据…</p>
    <div v-else-if="error" class="actions">
      <p role="alert">{{error}}</p>
      <el-button @click="load">重试时点查询</el-button>
    </div>
    <p v-else-if="!days.length" class="muted" role="status">此观测时点暂无跨境收盘证据。</p>
    <template v-else>
      <div class="date-filter">
        <label for="expansion-cross-border-day">境内交易日</label>
        <select id="expansion-cross-border-day" v-model="selectedDay">
          <option v-for="day in days" :key="day" :value="day">{{day}}</option>
        </select>
        <span class="muted">下列时间均为北京时间。价差按场内收盘价相对各项证据计算。</span>
      </div>
      <p v-if="!rows.length" class="muted" role="status">此交易日的基金收盘证据尚未就绪。</p>
      <div v-else class="timing-funds">
        <details v-for="row in rows" :key="row.tradingDay + row.code">
          <summary>
            <strong>{{row.name}} <small>{{row.code}}</small></strong>
            <span class="close-price">收盘 {{row.closeCny}} 元</span>
            <span class="muted closing-evidence">
              {{row.navKnownAtClose ? '15:00 已有正式净值证据' : '15:00 已公开正式净值未知'}}
            </span>
          </summary>
          <div class="timing-detail">
            <p class="muted">境内收盘 {{shanghaiClock(row.localCloseAt)}}</p>
            <dl class="timing-metrics">
              <div>
                <dt>15:00 已公开正式净值</dt>
                <dd v-if="row.navKnownAtClose">
                  <strong>{{row.navKnownAtClose.valueCny}} 元</strong>
                  <span v-if="row.closingNavPremiumPct !== null">折溢价 {{percent(row.closingNavPremiumPct)}}</span>
                  <small>估值日 {{row.navKnownAtClose.valuationDay}}</small>
                  <small>公布 {{shanghaiClock(row.navKnownAtClose.publishedAt)}}</small>
                </dd>
                <dd v-else>未知</dd>
              </div>
              <div>
                <dt>同估值日正式净值</dt>
                <dd v-if="row.sameValuationNav">
                  <strong>{{row.sameValuationNav.valueCny}} 元</strong>
                  <span>事后价差 {{percent(row.sameValuationNav.gapPct)}}</span>
                  <small>项目收报 {{shanghaiClock(row.sameValuationNav.observedAt)}}</small>
                  <small v-if="row.sameValuationNav.previousEmptyAt">上次查询暂无此净值 {{shanghaiClock(row.sameValuationNav.previousEmptyAt)}}</small>
                  <small v-if="row.sameValuationNav.independentMatch === true">独立来源一致</small>
                  <small v-else-if="row.sameValuationNav.independentMatch === false">官方单源</small>
                  <a v-if="row.sameValuationNav.sourcePath && sourceUrl(row.sameValuationNav.sourcePath)"
                     :href="sourceUrl(row.sameValuationNav.sourcePath)" target="_blank" rel="noopener">净值核验来源 ↗</a>
                  <small v-if="row.sameValuationNav.regulatoryCrossCheck">
                    证监会同估值日核对 {{row.sameValuationNav.regulatoryCrossCheck.valueCny}} 元。
                    项目实收 {{shanghaiClock(row.sameValuationNav.regulatoryCrossCheck.observedAt)}}。
                    <a v-if="sourceUrl(row.sameValuationNav.regulatoryCrossCheck.sourcePath)"
                       :href="sourceUrl(row.sameValuationNav.regulatoryCrossCheck.sourcePath)" target="_blank" rel="noopener">查看监管来源 ↗</a>
                  </small>
                </dd>
                <dd v-else>未知</dd>
              </div>
              <div>
                <dt>申赎清单净值</dt>
                <dd v-if="row.creationBasket">
                  <strong>{{row.creationBasket.navCny}} 元</strong>
                  <span>价差 {{percent(row.creationBasket.gapPct)}}</span>
                  <small>估值日 {{row.creationBasket.valuationDay}}</small>
                  <small v-if="row.creationBasket.lastModifiedAt">文件修改 {{shanghaiClock(row.creationBasket.lastModifiedAt)}}</small>
                </dd>
                <dd v-else>未知</dd>
              </div>
              <div>
                <dt>日线 IOPV</dt>
                <dd v-if="row.dayIopv">
                  <strong>{{row.dayIopv.valueCny}} 元</strong>
                  <span>价差 {{percent(row.dayIopv.gapPct)}}</span>
                  <small>{{row.dayIopv.disseminatedAt ? '播发 ' + shanghaiClock(row.dayIopv.disseminatedAt) : '播发秒数未知'}}</small>
                </dd>
                <dd v-else>未知</dd>
              </div>
              <div>
                <dt>分钟 IOPV</dt>
                <dd v-if="row.minuteIopv">
                  <strong>{{row.minuteIopv.valueCny}} 元</strong>
                  <span>价差 {{percent(row.minuteIopv.gapPct)}}</span>
                  <small>分钟标签 {{minuteLabel(row.minuteIopv.minuteLabel)}}</small>
                  <small>{{row.minuteIopv.disseminatedAt ? '播发 ' + shanghaiClock(row.minuteIopv.disseminatedAt) : '播发秒数未知'}}</small>
                </dd>
                <dd v-else>未知</dd>
              </div>
            </dl>
            <a v-if="sourceUrl(row.sourcePath)" :href="sourceUrl(row.sourcePath)" target="_blank" rel="noopener">查看基金核验报告 ↗</a>
          </div>
        </details>
      </div>

      <section v-if="changes.length" class="timing-changes" aria-labelledby="expansion-cross-border-changes-title">
        <h3 id="expansion-cross-border-changes-title">相邻两日收盘变化拆分</h3>
        <p class="muted">
          {{changes[0]!.firstTradingDay}} 至 {{changes[0]!.lastTradingDay}}，金额为人民币元/份。
          以盘后收得的同估值日净值对称分解。净值贡献用两日平均溢价倍数乘净值变化，
          折溢价贡献用两日平均净值乘溢价率变化，两项加总核对收盘价变化。
        </p>
        <div class="table-scroll" tabindex="0" role="region" aria-label="相邻两日收盘变动明细">
          <table class="timing-change-table">
            <thead>
              <tr><th scope="col">基金</th><th scope="col">收盘变化</th><th scope="col">净值贡献</th>
                <th scope="col">折溢价贡献</th><th scope="col">汇率参考</th></tr>
            </thead>
            <tbody>
              <tr v-for="change in changes" :key="change.code">
                <th scope="row">
                  {{change.name}} <small>{{change.code}}</small>
                  <small v-if="change.missingNavDates.length">缺 {{change.missingNavDates.map(monthDay).join('、')}}净值</small>
                </th>
                <td><strong>{{signed(change.marketPriceChangeCny)}}</strong><small>{{percent(change.marketReturnPct)}}</small></td>
                <td>{{change.status==='available' && change.navDrivenChangeCny!==null ? signed(change.navDrivenChangeCny) : '未知'}}</td>
                <td>
                  <span>{{change.status==='available' && change.premiumDrivenChangeCny!==null ? signed(change.premiumDrivenChangeCny) : '未知'}}</span>
                  <small v-if="change.status==='available' && change.premiumChangePp!==null">{{signed(change.premiumChangePp)}} 个百分点</small>
                  <small v-if="change.status==='available' && change.reconciliationErrorCny!==null">加总差 {{change.reconciliationErrorCny}}</small>
                </td>
                <td><small>{{change.marketFxCurrency}}</small><span>{{change.marketFx1500ReturnPct===null?'未知':percent(change.marketFx1500ReturnPct)}}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="muted">汇率参考是中国外汇交易中心 15:00 每单位外币兑人民币的参考价变动。基金实际估值汇率及取价时点仍未知。</p>
      </section>

      <h3>人民币汇率参考</h3>
      <p class="muted">
        所列日期的美股常规收盘为北京时间次日 05:00，境内汇率参考按各自时点列示。
        <a href="https://www.nasdaq.com/market-activity/stock-market-holiday-schedule" target="_blank" rel="noopener">纳斯达克交易时段 ↗</a>
      </p>
      <ul v-if="fxRows.length" class="timing-fx">
        <li v-for="fx in fxRows" :key="fx.currency + fx.referenceAt">
          <strong>1 {{fx.currency}} = {{fx.cnyPerUnit}} 元</strong>
          <span>{{fx.kind === 'central_parity' ? '中间价' : '境内市场参考'}}</span>
          <small>参考时点 {{shanghaiClock(fx.referenceAt)}}</small>
          <small>项目收报 {{shanghaiClock(fx.observedAt)}}</small>
        </li>
      </ul>
      <p v-else class="muted">此交易日暂无已核验的汇率参考。</p>
      <ul v-if="report?.sources.length" class="timing-sources" aria-label="核验来源">
        <template v-for="source in report.sources" :key="source.path">
          <li v-if="sourceUrl(source.path)">
            <a :href="sourceUrl(source.path)" target="_blank" rel="noopener">{{source.label}} ↗</a>
          </li>
        </template>
      </ul>
    </template>
  </section>
</template>

<style scoped>
.date-filter { display:flex; align-items:center; flex-wrap:wrap; gap:8px 12px; margin:0 0 12px; }
.date-filter label { font-weight:600; }
.date-filter select { font:inherit; color:inherit; background:transparent; border:1px solid var(--workbench-border); border-radius:6px; padding:5px 8px; min-height:36px; }
.timing-funds { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,22rem),1fr)); align-items:start; gap:8px; }
.timing-funds details { min-width:0; margin:0; padding:8px 10px; border:1px solid var(--workbench-border); border-radius:8px; }
.timing-funds summary { cursor:pointer; padding:3px 0; }
.timing-funds summary small, .timing-metrics small, .timing-fx small { color:var(--workbench-muted); }
.close-price { display:inline-block; margin-inline-start:.5rem; font-variant-numeric:tabular-nums; }
.closing-evidence { display:block; margin-top:3px; }
.timing-detail { margin-top:10px; overflow-wrap:anywhere; }
.timing-metrics { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,12rem),1fr)); gap:8px 12px; margin:10px 0; }
.timing-metrics > div { border-top:1px solid var(--workbench-border); padding:6px 0; }
.timing-metrics dd { margin:3px 0 0; font-variant-numeric:tabular-nums; }
.timing-metrics dd span { margin-inline-start:.45rem; }
.timing-fx { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,14rem),1fr)); gap:8px 12px; }
.timing-fx li { padding:7px 0; border-top:1px solid var(--workbench-border); font-variant-numeric:tabular-nums; }
.timing-fx li span { margin-inline-start:.45rem; }
.timing-metrics small, .timing-fx small { display:block; margin-top:2px; }
.timing-change-table th, .timing-change-table td { vertical-align:top; padding:7px 8px; }
.timing-change-table small { display:block; color:var(--workbench-muted); white-space:normal; }
.timing-change-table th:first-child { white-space:normal; }
.timing-fx, .timing-sources { list-style:none; margin:0; padding:0; }
.timing-sources { display:flex; flex-wrap:wrap; gap:6px 12px; margin-top:10px; overflow-wrap:anywhere; }
@media(max-width:600px) {
  .timing-change-table { min-width:23rem; font-size:.82rem; }
  .timing-change-table th, .timing-change-table td { padding:6px 5px; }
}
</style>
