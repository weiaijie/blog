<script setup lang="ts">
import {computed, onBeforeUnmount, ref, shallowRef, watch} from 'vue';
import {amount, evidenceUrl, expansionAPI, fundLabel, shanghaiClock} from '../etfExpansion';
import {getJson} from '../state';

type Numeric = number | string;
type EquityRole = 'index' | 'active';
type Statement = {rows:number; fairValueCny:Numeric; industryFairValueCny:Numeric; fundNavFraction:Numeric};
type Fund = {
  netAssetsCny:Numeric;
  equitySections:Record<EquityRole,Statement>;
  allDisclosedStockFairValueCny:Numeric;
  assetTableStockFairValueCny:Numeric;
  assetTableMinusSecurityRowsCny:Numeric;
  assetTableIncludesRefundableSubstitutionValuation:boolean;
  source:{url:string; publishedDate:string; requestedAt:string; receivedAt:string|null; firstPublishedAt:string|null};
};
type Ownership = {
  fairValueByRole:Partial<Record<EquityRole,Numeric>>;
  portfolioFraction:Numeric;
};
type SharedStock = {
  code:string; name:string; byFund:Record<string,Ownership>;
  portfolioFraction:Numeric; matchedLowerFraction:Numeric;
};
type Overlap = {
  count:number; bothActiveCount:number; repeatedKnownExposure:Numeric;
  matchedLowerExposure:Numeric; rows:SharedStock[];
};
type Snapshot = {asOf:string; observedAt:string; periodEnd:string; checkedAt:string};
type Verified = Snapshot & {
  status:'verified';
  funds:Record<string,Fund>;
  portfolio:{weights:Record<string,Numeric>; indexOnly:Overlap; allNamedEquity:Overlap};
};
type Response = Verified | (Snapshot & {status:'not_yet_available'});

const props = defineProps<{asOf:string}>();
const endpoint = computed(() => expansionAPI + '/holdings-direct-domestic?' + new URLSearchParams({asOf:props.asOf}));
const reportUrl = 'https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/reports/2026-12-12-cn-h1-full-direct-equity/README.md';
const fundCodes = ['510300','510500','512100','510880'];
const comparisonCodes = ['510300','510500'];
const allocationCodes = [...comparisonCodes,'511010'];
const roles = ['index','active'] as const;
const roleNames:Record<EquityRole,string> = {index:'指数投资',active:'积极投资'};
const overlapLabels = {indexOnly:'仅指数投资',allNamedEquity:'指数投资及积极投资'} as const;
const overlapScopes = ['indexOnly','allNamedEquity'] as const;
const nFormat = new Intl.NumberFormat('zh-CN');
const summaryPercent = new Intl.NumberFormat('zh-CN',{style:'percent',maximumFractionDigits:8});
const detailPercent = new Intl.NumberFormat('zh-CN',{style:'percent',maximumFractionDigits:12});
const allocationPercent = new Intl.NumberFormat('zh-CN',{style:'percent',maximumFractionDigits:2});
const percent = (value:Numeric) => summaryPercent.format(Number(value));
const contribution = (value:Numeric) => detailPercent.format(Number(value));
const signedAmount = (value:Numeric) => Number(value) > 0 ? '+' + amount(value) : amount(value);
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
        (data.status !== 'not_yet_available' && (data.status !== 'verified' ||
          !Array.isArray(data.portfolio?.allNamedEquity?.rows) || !data.portfolio?.indexOnly ||
          !fundCodes.every(code => data.funds?.[code]?.source &&
            roles.every(role => Number.isInteger(data.funds[code].equitySections?.[role]?.rows)))))) {
      throw Error('服务返回的境内直持数据不完整。');
    }
    if (!controller.signal.aborted) response.value = data;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '境内直持查询失败。';
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

watch(endpoint, (url) => load(url), {immediate:true});
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <section class="panel domestic-direct" aria-labelledby="domestic-direct-title">
    <div class="section-head">
      <h2 id="domestic-direct-title">中报全部境内直持股票</h2>
      <div class="domestic-links">
        <a :href="endpoint" target="_blank" rel="noopener">Agent 境内直持 JSON ↗</a>
        <a :href="reportUrl" target="_blank" rel="noopener">复算报告 ↗</a>
      </div>
    </div>
    <p v-if="loading" class="muted" role="status">正在载入四份中报的持仓对账…</p>
    <div v-else-if="error" class="actions">
      <p role="alert">{{error}}</p>
      <el-button @click="load()">重试境内持仓查询</el-button>
    </div>
    <template v-else-if="response">
      <p v-if="response.status === 'not_yet_available'" class="muted" role="status">
        查询日 {{response.asOf}} 的中报证据尚未就绪。目标报告期末 {{response.periodEnd}}。
      </p>
      <template v-else>
        <div class="domestic-context">
          <span>报告期末 {{response.periodEnd}}</span>
          <span>查询日 {{response.asOf}}</span>
          <span>复核完成 <time :datetime="response.checkedAt" :title="response.checkedAt">{{shanghaiClock(response.checkedAt)}}</time>（北京时间）</span>
          <span>查询时点 <time :datetime="response.observedAt" :title="response.observedAt">{{shanghaiClock(response.observedAt)}}</time>（北京时间）</span>
        </div>
        <p class="muted domestic-weights">
          固定组合配比
          <span v-for="code in allocationCodes" :key="code">{{fundLabel(code)}} {{allocationPercent.format(Number(response.portfolio.weights[code]))}}</span>
        </p>
        <div class="domestic-overlap">
          <article v-for="scope in overlapScopes" :key="scope">
            <h3>{{overlapLabels[scope]}} · 共同持有 {{response.portfolio[scope].count}} 只</h3>
            <dl>
              <div><dt>双方贡献合计</dt><dd>{{percent(response.portfolio[scope].repeatedKnownExposure)}}</dd></div>
              <div><dt>逐券较小贡献之和</dt><dd>{{percent(response.portfolio[scope].matchedLowerExposure)}}</dd></div>
            </dl>
          </article>
        </div>
        <p class="muted">
          逐券用公允价值除以基金净资产，再乘以组合权重。较小贡献取两只股票 ETF 当中较小的一份。
          两列的分母都是整个组合净值，含 50% 国债份额。
          {{response.portfolio.allNamedEquity.bothActiveCount}} 只共同证券在两只 ETF 都属于积极投资。
        </p>
        <details v-if="response.portfolio.allNamedEquity.rows.length" class="domestic-details">
          <summary>展开 {{response.portfolio.allNamedEquity.count}} 只共同证券</summary>
          <div class="table-scroll" role="region" tabindex="0" aria-label="境内共同持有股票逐券贡献">
            <table class="domestic-table">
              <thead>
                <tr><th scope="col">证券</th><th scope="col">510300</th><th scope="col">510500</th>
                  <th scope="col">合计与较小贡献</th></tr>
              </thead>
              <tbody>
                <tr v-for="row in response.portfolio.allNamedEquity.rows" :key="row.code">
                  <th scope="row">{{row.name}}<small>{{row.code}}</small></th>
                  <td v-for="code in comparisonCodes" :key="code">
                    {{contribution(row.byFund[code].portfolioFraction)}}
                    <template v-for="role in roles" :key="role">
                      <small v-if="row.byFund[code].fairValueByRole[role] !== undefined">
                        {{roleNames[role]}} {{amount(row.byFund[code].fairValueByRole[role]!)}} 元
                      </small>
                    </template>
                  </td>
                  <td>{{contribution(row.portfolioFraction)}}<small>较小 {{contribution(row.matchedLowerFraction)}}</small></td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
        <div class="domestic-funds">
          <article v-for="code in fundCodes" :key="code">
            <div class="section-head">
              <h3>{{fundLabel(code)}}</h3>
              <a v-if="evidenceUrl(response.funds[code].source.url)" :href="evidenceUrl(response.funds[code].source.url)"
                 target="_blank" rel="noopener">官方中报 ↗</a>
            </div>
            <dl>
              <div><dt>期末净资产</dt><dd>{{amount(response.funds[code].netAssetsCny)}} 元</dd></div>
              <div><dt>两类直持合计</dt><dd>{{amount(response.funds[code].allDisclosedStockFairValueCny)}} 元</dd></div>
              <div v-for="role in roles" :key="role">
                <dt>{{roleNames[role]}} · {{nFormat.format(response.funds[code].equitySections[role].rows)}} 行</dt>
                <dd>{{amount(response.funds[code].equitySections[role].fairValueCny)}} 元</dd>
                <dd class="muted">占基金净资产 {{percent(response.funds[code].equitySections[role].fundNavFraction)}}</dd>
              </div>
            </dl>
            <p class="muted domestic-source">
              两类逐券金额均与中报行业合计核对相符。资产组合表股票金额 {{amount(response.funds[code].assetTableStockFairValueCny)}} 元，
              与逐券合计相差 {{signedAmount(response.funds[code].assetTableMinusSecurityRowsCny)}} 元。
              资产组合表{{response.funds[code].assetTableIncludesRefundableSubstitutionValuation ? '计入' : '已排除'}}可退替代款估值增值。
            </p>
            <details class="domestic-details">
              <summary>披露和取证时间</summary>
              <dl class="domestic-source">
                <div><dt>报告送出日</dt><dd>{{response.funds[code].source.publishedDate}}</dd></div>
                <div><dt>开始请求（北京时间）</dt><dd>
                  <time :datetime="response.funds[code].source.requestedAt" :title="response.funds[code].source.requestedAt">
                    {{shanghaiClock(response.funds[code].source.requestedAt)}}
                  </time>
                </dd></div>
                <div><dt>首次披露时刻</dt><dd>{{response.funds[code].source.firstPublishedAt ?
                  shanghaiClock(response.funds[code].source.firstPublishedAt!) + '（北京时间）' : '未知'}}</dd></div>
                <div><dt>实际收报时刻</dt><dd>{{response.funds[code].source.receivedAt ?
                  shanghaiClock(response.funds[code].source.receivedAt!) + '（北京时间）' : '未知'}}</dd></div>
              </dl>
            </details>
          </article>
        </div>
      </template>
    </template>
  </section>
</template>

<style scoped>
.domestic-links,.domestic-context,.domestic-weights { display:flex; flex-wrap:wrap; column-gap:14px; row-gap:4px; }
.domestic-links,.domestic-context { font-size:.86rem; }
.domestic-context { color:var(--workbench-muted); }
.domestic-weights { margin:8px 0; }
.domestic-overlap,.domestic-funds { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px; margin-top:12px; }
.domestic-overlap article,.domestic-funds article { padding:9px 10px; border:1px solid var(--workbench-border); border-radius:6px; min-width:0; }
.domestic-direct h3 { font-size:1rem; margin:0; }
.domestic-funds .section-head { gap:6px 10px; margin-bottom:5px; }
.domestic-funds a { font-size:.85rem; white-space:nowrap; }
.domestic-direct dl { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; margin:8px 0; font-variant-numeric:tabular-nums; }
.domestic-direct dt,.domestic-table small { color:var(--workbench-muted); font-size:.82rem; }
.domestic-direct dd { margin:3px 0 0; font-weight:650; overflow-wrap:anywhere; }
.domestic-direct dd.muted { font-size:.8rem; font-weight:400; }
.domestic-source { margin:6px 0; overflow-wrap:anywhere; }
.domestic-details { margin-top:8px; }
.domestic-details summary { cursor:pointer; }
.domestic-details[open] summary { margin-bottom:6px; }
.domestic-table { table-layout:fixed; white-space:normal; }
.domestic-table td,.domestic-table th { padding:6px; overflow-wrap:anywhere; vertical-align:top; }
.domestic-table th:first-child { width:19%; }
.domestic-table th:last-child { width:29%; }
.domestic-table small { display:block; }
@media (max-width:760px) {
  .domestic-overlap,.domestic-funds { grid-template-columns:1fr; }
}
@media (max-width:450px) {
  .domestic-table { font-size:11px; }
  .domestic-table td,.domestic-table th { padding:5px 3px; }
  .domestic-table small { font-size:10px; }
}
</style>
