<script setup lang="ts">
import {computed, onBeforeUnmount, ref, shallowRef, watch} from 'vue';
import {amount, evidenceUrl, expansionAPI, shanghaiClock} from '../etfExpansion';
import {getJson} from '../state';
import ExpansionHongKongSeptember from './ExpansionHongKongSeptember.vue';

type Numeric = number | string;
type Snapshot = {asOf:string; observedAt:string; periodEnd:string; checkedAt:string};
type NestedStock = {
  code:string; issuer:string; fairValueHkd:Numeric; fundNavFraction:Numeric;
  byFund:{'159920':Numeric; '513180Direct':Numeric; '513180Via03088':Numeric};
  totalKnownPortfolioFraction:Numeric;
};
type SharedStock = {
  code:string; directPortfolioFraction:Numeric; through03088:Numeric; portfolioFraction:Numeric; matchedLower:Numeric;
};
type Verified = Snapshot & {
  status:'verified';
  source:{url:string; exchangePublishedAt:string; requestedAt:string; receivedAt:string};
  fund:{code:string; netAssetsHkd:Numeric; listedEquityCount:number; listedEquityNavFraction:Numeric; rows:NestedStock[]};
  portfolio:{
    parentFundHoldingFairValueCny:Numeric; holdingPortfolioFraction:Numeric; portfolioFractionThroughListedEquities:Numeric;
    residualParentFundPortfolioFraction:Numeric; directEquityPortfolioFraction:Numeric; knownEquityPortfolioFraction:Numeric;
    repeatedSecuritiesCount:number; allContributionsOfRepeatedSecurities:Numeric;
    matchedLowerContributions:Numeric; repeatedSecurities:SharedStock[];
  };
  september:{periodEnd:string; verifiedNestedPositions:null; status:'awaiting_same_date_fund_source'};
};
type Response = Verified | (Snapshot & {status:'not_yet_available'});

const props = defineProps<{asOf:string}>();
const endpoint = computed(() => expansionAPI + '/holdings-nested-hk?' + new URLSearchParams({asOf:props.asOf}));
const reportUrl = 'https://github.com/weiaijie/blog/tree/redesign-pc/docs/quantitative-investment/etf-research/reports/2026-12-12-hk-03088-interim-lookthrough';
const fundRate = new Intl.NumberFormat('zh-CN',{style:'percent', minimumFractionDigits:4, maximumFractionDigits:4});
const totalRate = new Intl.NumberFormat('zh-CN',{style:'percent', minimumFractionDigits:5, maximumFractionDigits:5});
const partRate = new Intl.NumberFormat('zh-CN',{style:'percent', minimumFractionDigits:6, maximumFractionDigits:6});
const fundPercent = (x:Numeric) => fundRate.format(Number(x));
const totalPercent = (x:Numeric) => totalRate.format(Number(x));
const partPercent = (x:Numeric) => partRate.format(Number(x));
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
        (data.status !== 'not_yet_available' && (data.status !== 'verified' || data.fund?.code !== '03088' ||
          !Array.isArray(data.fund.rows) || !Array.isArray(data.portfolio?.repeatedSecurities) ||
          !data.source?.url || !data.september?.periodEnd))) {
      throw Error('服务返回的 03088 穿透数据不完整。');
    }
    if (!controller.signal.aborted) response.value = data;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '03088 穿透查询失败。';
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

watch(endpoint, (url) => load(url), {immediate:true});
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <section class="hk-nested" aria-labelledby="hk-nested-title">
    <div class="section-head">
      <h3 id="hk-nested-title">03088 转投穿透</h3>
      <div class="nested-links">
        <a :href="endpoint" target="_blank" rel="noopener">Agent 转投 JSON ↗</a>
        <a :href="reportUrl" target="_blank" rel="noopener">复算报告 ↗</a>
      </div>
    </div>
    <p v-if="loading" class="muted" role="status">正在载入 03088 转投证据…</p>
    <div v-else-if="error" class="actions">
      <p role="alert">{{error}}</p>
      <el-button @click="load()">重试转投查询</el-button>
    </div>
    <template v-else-if="response">
      <p v-if="response.status === 'not_yet_available'" class="muted" role="status">
        查询日 {{response.asOf}} 的 03088 证据尚未就绪。目标报告期末 {{response.periodEnd}}。
      </p>
      <template v-else>
        <p class="muted">
          报告期末 {{response.periodEnd}}。513180 持有的 03088 公允价值为
          {{amount(response.portfolio.parentFundHoldingFairValueCny)}} 元，折合固定组合净值的
          {{partPercent(response.portfolio.holdingPortfolioFraction)}}。
        </p>
        <dl class="nested-stats">
          <div><dt>03088 底层股票 · {{response.fund.listedEquityCount}} 只</dt>
            <dd>{{fundPercent(response.fund.listedEquityNavFraction)}}</dd><small>占 03088 净值</small></div>
          <div><dt>组合直接持股</dt><dd>{{totalPercent(response.portfolio.directEquityPortfolioFraction)}}</dd></div>
          <div><dt>经 03088 转投的股票</dt><dd>{{partPercent(response.portfolio.portfolioFractionThroughListedEquities)}}</dd></div>
          <div><dt>合计已确认港股</dt><dd>{{totalPercent(response.portfolio.knownEquityPortfolioFraction)}}</dd></div>
        </dl>
        <p class="muted">
          03088 余下净资产占组合净值 <strong>{{partPercent(response.portfolio.residualParentFundPortfolioFraction)}}</strong>。
          计入已核转投后，双方共同持有 <strong>{{response.portfolio.repeatedSecuritiesCount}} 只</strong>，
          贡献合计 <strong>{{totalPercent(response.portfolio.allContributionsOfRepeatedSecurities)}}</strong>，
          逐只较小贡献加总 {{totalPercent(response.portfolio.matchedLowerContributions)}}。
          {{response.september.periodEnd}} 的完整底层持仓仍待核，已核披露见下方。
        </p>
        <details class="nested-details">
          <summary>展开 {{response.fund.listedEquityCount}} 只底层股票</summary>
          <div class="table-scroll" role="region" tabindex="0" aria-label="03088 逐只股票的直接与转投敞口">
            <table class="nested-table">
              <thead><tr><th scope="col">证券</th><th scope="col">两只 ETF 直持</th>
                <th scope="col">经 03088</th><th scope="col">合计</th></tr></thead>
              <tbody>
                <tr v-for="row in response.fund.rows" :key="row.code">
                  <th scope="row">{{row.code}}<small>{{row.issuer}}</small>
                    <small>{{amount(row.fairValueHkd)}} 港元 · 占 03088 {{fundPercent(row.fundNavFraction)}}</small></th>
                  <td><small>159920</small>{{partPercent(row.byFund['159920'])}}
                    <small>513180</small>{{partPercent(row.byFund['513180Direct'])}}</td>
                  <td>{{partPercent(row.byFund['513180Via03088'])}}</td>
                  <td>{{partPercent(row.totalKnownPortfolioFraction)}}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
        <details class="nested-details">
          <summary>展开 {{response.portfolio.repeatedSecuritiesCount}} 只共同证券的合计</summary>
          <div class="table-scroll" role="region" tabindex="0" aria-label="计入 03088 的共同证券">
            <table class="nested-table nested-overlap">
              <thead><tr><th scope="col">证券</th><th scope="col">直接</th><th scope="col">转投</th>
                <th scope="col">合计及较小贡献</th></tr></thead>
              <tbody>
                <tr v-for="row in response.portfolio.repeatedSecurities" :key="row.code">
                  <th scope="row">{{row.code}}</th><td>{{partPercent(row.directPortfolioFraction)}}</td>
                  <td>{{partPercent(row.through03088)}}</td>
                  <td>{{partPercent(row.portfolioFraction)}}<small>较小 {{partPercent(row.matchedLower)}}</small></td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
        <details class="nested-details">
          <summary>官方中报与取证时点</summary>
          <p class="muted">
            03088 净资产 {{amount(response.fund.netAssetsHkd)}} 港元。
            <a v-if="evidenceUrl(response.source.url)" :href="evidenceUrl(response.source.url)" target="_blank" rel="noopener">港交所中报 ↗</a>
            <span>。以下均为北京时间。</span>
          </p>
          <dl class="nested-times">
            <div><dt>交易所公告刊载</dt><dd><time :datetime="response.source.exchangePublishedAt">{{shanghaiClock(response.source.exchangePublishedAt)}}</time></dd></div>
            <div><dt>开始请求</dt><dd><time :datetime="response.source.requestedAt">{{shanghaiClock(response.source.requestedAt)}}</time></dd></div>
            <div><dt>实际收报</dt><dd><time :datetime="response.source.receivedAt">{{shanghaiClock(response.source.receivedAt)}}</time></dd></div>
            <div><dt>证据复核完成</dt><dd><time :datetime="response.checkedAt">{{shanghaiClock(response.checkedAt)}}</time></dd></div>
          </dl>
        </details>
      </template>
    </template>
  </section>
  <ExpansionHongKongSeptember :as-of="asOf" />
</template>

<style scoped>
.hk-nested { border-top:1px solid var(--workbench-border); margin-top:16px; padding-top:12px; min-width:0; }
.hk-nested h3 { font-size:1rem; margin:0; }
.nested-links { display:flex; flex-wrap:wrap; gap:4px 14px; font-size:.86rem; }
.nested-stats,.nested-times { display:grid; gap:8px; margin:8px 0; font-variant-numeric:tabular-nums; }
.nested-stats,.nested-times { grid-template-columns:repeat(4,minmax(0,1fr)); }
.nested-stats > div { padding:8px 9px; border:1px solid var(--workbench-border); border-radius:6px; min-width:0; }
.nested-stats dt,.nested-times dt,.nested-table small { color:var(--workbench-muted); font-size:.82rem; }
.nested-stats dd,.nested-times dd { margin:3px 0 0; overflow-wrap:anywhere; }
.nested-stats dd { font-weight:650; font-size:1.09rem; }
.nested-details { margin:8px 0 0; }
.nested-details summary { cursor:pointer; }
.nested-details[open] summary { margin-bottom:6px; }
.nested-table { table-layout:fixed; white-space:normal; }
.nested-table th,.nested-table td { padding:6px; overflow-wrap:anywhere; vertical-align:top; }
.nested-table small { display:block; }
.nested-table th:first-child { width:35%; }
.nested-overlap th:first-child { width:16%; }
.nested-overlap th:last-child { width:36%; }
@media (max-width:760px) {
  .nested-stats,.nested-times { grid-template-columns:repeat(2,minmax(0,1fr)); }
}
@media (max-width:450px) {
  .nested-table { font-size:11px; }
  .nested-table th,.nested-table td { padding:5px 3px; }
  .nested-table small,.nested-table thead th { font-size:10px; }
}
</style>
