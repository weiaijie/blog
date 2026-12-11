<script setup lang="ts">
import {computed, onBeforeUnmount, ref, shallowRef, watch} from 'vue';
import {amount, evidenceUrl, expansionAPI, fundLabel, shanghaiClock} from '../etfExpansion';
import {getJson} from '../state';

type Numeric = number|string;
type EquityCode = '159920'|'513180';
type Holding = {code:string; fairValueCny:Numeric; navFraction:Numeric; portfolioContribution:Numeric};
type Fund = {
  netAssetsCny:Numeric; directEquityCount:number; directEquityFairValueCny:Numeric;
  marketTableFairValueCny:Numeric; directEquityNavFraction:Numeric; rows:Holding[];
  source:{url:string; publishedDate:string; requestedAt:string; receivedAt:string|null; marketPage:number};
};
type Snapshot = {asOf:string; observedAt:string; periodEnd:string; checkedAt:string};
type Verified = Snapshot & {
  status:'verified'; funds:Record<EquityCode,Fund>;
  portfolio:{
    weights:Record<string,Numeric>; directEquityPortfolioFraction:Numeric;
    repeatedSecurityCount:number; repeatedKnownExposure:Numeric; matchedLowerExposure:Numeric;
    priorTopHoldingsRepeatedCount:number; priorTopHoldingsRepeatedExposure:Numeric;
    repeatedSecurities:{
      code:string; name:string; byFund:Record<EquityCode,Numeric>;
      portfolioFraction:Numeric; matchedLowerFraction:Numeric;
    }[];
    nestedFundLookthrough:null;
  };
};
type Response = Verified | (Snapshot & {status:'not_yet_available'});

const props = defineProps<{asOf:string}>();
const endpoint = computed(() => expansionAPI + '/holdings-direct?' + new URLSearchParams({asOf:props.asOf}));
const reportUrl = 'https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/reports/2026-12-12-hk-h1-full-direct-equity/README.md';
const fundCodes = ['159920','513180'] as const;
const allocationCodes = [...fundCodes,'511010'];
const shortPercent = new Intl.NumberFormat('zh-CN',{style:'percent',maximumFractionDigits:2});
const precisePercent = new Intl.NumberFormat('zh-CN',{style:'percent',minimumFractionDigits:5,maximumFractionDigits:5});
const percent = (value:Numeric) => precisePercent.format(Number(value));
const allocationPercent = (value:Numeric) => shortPercent.format(Number(value));
const response = shallowRef<Response>();
const loading = ref(true);
const error = ref('');
let request:AbortController|undefined;

async function load(url = endpoint.value) {
  request?.abort();
  const controller = new AbortController();
  request = controller;
  loading.value = true;
  error.value = '';
  try {
    const data = await getJson<Response>(url,controller.signal);
    if (!data?.periodEnd || !data.checkedAt ||
        (data.status !== 'not_yet_available' && (data.status !== 'verified' || !data.portfolio ||
          !fundCodes.every(code => Array.isArray(data.funds?.[code]?.rows))))) {
      throw Error('服务返回的港股直持数据不完整。');
    }
    if (!controller.signal.aborted) response.value = data;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '港股直持查询失败。';
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

watch(endpoint,(url) => load(url),{immediate:true});
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <section class="panel hk-direct" aria-labelledby="hk-direct-title">
    <div class="section-head">
      <h2 id="hk-direct-title">中报全部直接港股</h2>
      <div class="hk-links">
        <a :href="endpoint" target="_blank" rel="noopener">Agent 直持 JSON ↗</a>
        <a :href="reportUrl" target="_blank" rel="noopener">复算报告 ↗</a>
      </div>
    </div>
    <p v-if="loading" class="muted" role="status">正在载入两份中报…</p>
    <div v-else-if="error" class="actions">
      <p role="alert">{{error}}</p>
      <el-button @click="load()">重试直持查询</el-button>
    </div>
    <template v-else-if="response">
      <p v-if="response.status === 'not_yet_available'" class="muted" role="status">
        查询日 {{response.asOf}} 的中报证据尚未就绪。目标报告期末 {{response.periodEnd}}。
      </p>
      <template v-else>
        <div class="hk-context">
          <span>报告期末 {{response.periodEnd}}</span>
          <span>查询日 {{response.asOf}}</span>
          <span>证据核对完成 <time :datetime="response.checkedAt">{{shanghaiClock(response.checkedAt)}}</time>（北京时间）</span>
        </div>
        <p class="muted hk-weights">
          固定示例配比
          <span v-for="code in allocationCodes" :key="code">
            {{fundLabel(code)}} {{allocationPercent(response.portfolio.weights[code])}}
          </span>
        </p>
        <dl class="hk-stats">
          <div><dt>组合直接港股</dt><dd>{{percent(response.portfolio.directEquityPortfolioFraction)}}</dd></div>
          <div><dt>共同持有 {{response.portfolio.repeatedSecurityCount}} 只 · 合计</dt>
            <dd>{{percent(response.portfolio.repeatedKnownExposure)}}</dd></div>
          <div><dt>逐券较小贡献之和</dt><dd>{{percent(response.portfolio.matchedLowerExposure)}}</dd></div>
          <div><dt>同日仅看前列 · 共 {{response.portfolio.priorTopHoldingsRepeatedCount}} 只</dt>
            <dd>{{percent(response.portfolio.priorTopHoldingsRepeatedExposure)}}</dd></div>
        </dl>
        <p class="muted">
          以上占组合净值。共同比较按香港上市证券代码匹配。「较小贡献」逐只取两只基金中较小的那份。
          513180 转投的 03088 同日底层证券权重仍未知。
        </p>
        <details class="hk-details">
          <summary>展开 {{response.portfolio.repeatedSecurityCount}} 只共同持有证券</summary>
          <div class="table-scroll" role="region" tabindex="0" aria-label="共同持有港股逐只贡献">
            <table class="hk-table hk-shared">
              <thead><tr><th scope="col">证券</th><th scope="col">159920</th><th scope="col">513180</th>
                <th scope="col">合计与较小贡献</th></tr></thead>
              <tbody>
                <tr v-for="row in response.portfolio.repeatedSecurities" :key="row.code">
                  <th scope="row">{{row.name}}<small>{{row.code}}</small></th>
                  <td v-for="code in fundCodes" :key="code">{{percent(row.byFund[code])}}</td>
                  <td>{{percent(row.portfolioFraction)}}<small>较小 {{percent(row.matchedLowerFraction)}}</small></td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
        <div class="hk-funds">
          <article v-for="code in fundCodes" :key="code">
            <div class="section-head">
              <h3>{{fundLabel(code)}}</h3>
              <a v-if="evidenceUrl(response.funds[code].source.url)" :href="evidenceUrl(response.funds[code].source.url)"
                 target="_blank" rel="noopener">官方中报 ↗</a>
            </div>
            <dl class="hk-fund-stats">
              <div><dt>基金净资产</dt><dd>{{amount(response.funds[code].netAssetsCny)}} 元</dd></div>
              <div><dt>{{response.funds[code].directEquityCount}} 只直持股占基金净值</dt>
                <dd>{{percent(response.funds[code].directEquityNavFraction)}}</dd></div>
            </dl>
            <p class="muted hk-source">
              披露日 {{response.funds[code].source.publishedDate}}。
              请求时间 <time :datetime="response.funds[code].source.requestedAt">{{shanghaiClock(response.funds[code].source.requestedAt)}}</time>（北京时间）。
              收报时刻
              <time v-if="response.funds[code].source.receivedAt" :datetime="response.funds[code].source.receivedAt ?? undefined">
                {{shanghaiClock(response.funds[code].source.receivedAt)}}
              </time>
              <span v-else>未知</span>。
              持仓合计 {{amount(response.funds[code].directEquityFairValueCny)}} 元，
              与中报第 {{response.funds[code].source.marketPage}} 页香港市场合计核对相符。
            </p>
            <details class="hk-details">
              <summary>展开 {{response.funds[code].directEquityCount}} 条直持股</summary>
              <div class="table-scroll" role="region" tabindex="0" :aria-label="fundLabel(code)+'全部直持股'">
                <table class="hk-table hk-holdings">
                  <thead><tr><th scope="col">证券代码</th><th scope="col">公允价值（元）</th>
                    <th scope="col">占基金净值</th><th scope="col">占组合净值</th></tr></thead>
                  <tbody>
                    <tr v-for="row in response.funds[code].rows" :key="row.code">
                      <th scope="row">{{row.code}}</th><td>{{amount(row.fairValueCny)}}</td>
                      <td>{{percent(row.navFraction)}}</td><td>{{percent(row.portfolioContribution)}}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </details>
          </article>
        </div>
      </template>
    </template>
  </section>
</template>

<style scoped>
.hk-links,.hk-context,.hk-weights { display:flex; flex-wrap:wrap; column-gap:14px; row-gap:4px; }
.hk-links,.hk-context { font-size:.86rem; }
.hk-context { color:var(--workbench-muted); }
.hk-weights { margin:8px 0; }
.hk-stats,.hk-fund-stats { display:grid; gap:8px; margin:8px 0; font-variant-numeric:tabular-nums; }
.hk-stats { grid-template-columns:repeat(4,minmax(0,1fr)); }
.hk-stats > div,.hk-funds article { padding:9px 10px; border:1px solid var(--workbench-border); border-radius:6px; min-width:0; }
.hk-stats dt,.hk-fund-stats dt,.hk-table small { color:var(--workbench-muted); font-size:.82rem; }
.hk-stats dd,.hk-fund-stats dd { margin:3px 0 0; font-weight:650; overflow-wrap:anywhere; }
.hk-stats dd { font-size:1.12rem; }
.hk-funds { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px; margin-top:12px; }
.hk-funds .section-head { gap:6px 10px; margin-bottom:5px; }
.hk-funds h3 { font-size:1rem; margin:0; }
.hk-funds a { font-size:.85rem; white-space:nowrap; }
.hk-fund-stats { grid-template-columns:minmax(0,1.15fr) minmax(0,1fr); }
.hk-source { margin:6px 0; overflow-wrap:anywhere; }
.hk-details { margin:8px 0 0; }
.hk-details summary { cursor:pointer; }
.hk-details[open] summary { margin-bottom:6px; }
.hk-table { table-layout:fixed; white-space:normal; }
.hk-table th,.hk-table td { padding:6px; overflow-wrap:anywhere; vertical-align:top; }
.hk-table small { display:block; }
.hk-shared th:first-child { width:26%; }
.hk-shared th:last-child { width:30%; }
.hk-holdings th:first-child { width:19%; }
.hk-holdings th:nth-child(2) { width:37%; }
@media (max-width:760px) {
  .hk-stats { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .hk-funds { grid-template-columns:1fr; }
}
@media (max-width:450px) {
  .hk-table { font-size:11px; }
  .hk-table th,.hk-table td { padding:5px 3px; }
  .hk-table thead th,.hk-table small { font-size:10px; }
  .hk-holdings th:first-child { width:16%; }
  .hk-holdings th:nth-child(2) { width:40%; }
}
</style>
