<script setup lang="ts">
import {computed, onBeforeUnmount, ref, shallowRef, watch} from 'vue';
import {evidenceUrl, expansionAPI, shanghaiClock} from '../etfExpansion';
import {getJson} from '../state';

type Numeric = number | string;
type Snapshot = {asOf:string; observedAt:string; checkedAt:string; periodEnd:string};
type Filing = {url:string; receivedAt:string};
type Company = {
  codeIn513180:string; company:string; fundPercent:Numeric; directPortfolioPercent:Numeric;
  nestedPortfolioPercent:Numeric; sumPortfolioPercent:Numeric;
};
type Verified = Snapshot & {
  status:'verified';
  sampleWeights:Record<string,Numeric>;
  wrapperPortfolioPercent:Numeric;
  reportedTopTenFundPercent:Numeric;
  reportedTopTenPortfolioPercent:Numeric;
  unallocatedWrapperPortfolioPercent:Numeric;
  parentDirectTopTenPortfolioPercent:Numeric;
  parentCombinedTopTenPortfolioPercent:Numeric;
  commonCompanyCountWith513180DirectTopTen:number;
  printedSectorSumPercent:Numeric;
  companies:Company[];
  sectorPercentAsPrinted:Record<string,Numeric>;
  source:{
    holdingsPage:number; issuerCatalogPublicationTime:string|null;
    filings:{english:Filing; traditionalChinese:Filing};
  };
};
type Response = Verified | (Snapshot & {status:'not_yet_available'});

const props = defineProps<{asOf:string}>();
const endpoint = computed(() => expansionAPI + '/holdings-nested-hk-september?' + new URLSearchParams({asOf:props.asOf}));
const reportUrl = 'https://github.com/weiaijie/blog/tree/redesign-pc/docs/quantitative-investment/etf-research/reports/2026-12-12-hk-03088-september-top10';
const sectorNames:Record<string,string> = {
  'Consumer Discretionary':'可选消费',
  'Information Technology':'信息技术',
  'Communication Services':'通信服务',
  'Consumer Staples':'必需消费',
  'Cash and Cash Equivalent':'现金及等价物',
};
const fundRate = new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2, maximumFractionDigits:2});
const partRate = new Intl.NumberFormat('zh-CN',{minimumFractionDigits:6, maximumFractionDigits:6});
const fundPercent = (value:Numeric) => fundRate.format(Number(value)) + '%';
const partPercent = (value:Numeric) => partRate.format(Number(value)) + '%';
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
          !Array.isArray(data.companies) || !data.sectorPercentAsPrinted || !data.sampleWeights ||
          !data.source?.filings?.english?.url || !data.source.filings.traditionalChinese?.url))) {
      throw Error('服务返回的 03088 九月披露数据不完整。');
    }
    if (!controller.signal.aborted) response.value = data;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '03088 九月披露查询失败。';
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

watch(endpoint, (url) => load(url), {immediate:true});
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <section class="hk-september" aria-labelledby="hk-september-title">
    <div class="section-head">
      <h3 id="hk-september-title">03088 九月前十大持仓与行业</h3>
      <div class="september-links">
        <a :href="endpoint" target="_blank" rel="noopener">Agent 九月 JSON ↗</a>
        <a :href="reportUrl" target="_blank" rel="noopener">九月复算报告 ↗</a>
      </div>
    </div>
    <p v-if="loading" class="muted" role="status">正在载入 03088 九月披露…</p>
    <div v-else-if="error" class="actions">
      <p role="alert">{{error}}</p>
      <el-button @click="load()">重试九月查询</el-button>
    </div>
    <template v-else-if="response">
      <p v-if="response.status === 'not_yet_available'" class="muted" role="status">
        查询日 {{response.asOf}} 的 03088 九月披露尚未就绪。目标报告期末 {{response.periodEnd}}。
      </p>
      <template v-else>
        <p class="muted">
          报告期末 {{response.periodEnd}}。沿用固定组合，
          <span v-for="[code, weight] in Object.entries(response.sampleWeights)" :key="code" class="september-weight">
            {{code}} {{Number(weight) * 100}}%
          </span>。
          513180 持有的 03088 占组合净值 {{partPercent(response.wrapperPortfolioPercent)}}。
        </p>
        <dl class="september-stats">
          <div><dt>前十大占 03088 净值</dt><dd>{{fundPercent(response.reportedTopTenFundPercent)}}</dd></div>
          <div><dt>前十大经转投占组合净值</dt><dd>{{partPercent(response.reportedTopTenPortfolioPercent)}}</dd></div>
          <div><dt>转投尚未分配到公司的部分</dt><dd>{{partPercent(response.unallocatedWrapperPortfolioPercent)}}</dd></div>
        </dl>
        <p class="muted">
          与 513180 同日直持前十共有 <strong>{{response.commonCompanyCountWith513180DirectTopTen}} 家公司</strong>。
          这些公司由 513180 贡献的组合净值权重，直持为 <strong>{{partPercent(response.parentDirectTopTenPortfolioPercent)}}</strong>，
          计入经 03088 的已核转投后为 <strong>{{partPercent(response.parentCombinedTopTenPortfolioPercent)}}</strong>。
          转投余下持仓的逐券分配和恒生科技指数同日前十权重仍未知。
        </p>
        <details class="september-details">
          <summary>展开 {{response.companies.length}} 家公司的直接与转投权重</summary>
          <div class="table-scroll" role="region" tabindex="0" aria-label="03088 九月公司权重">
            <table class="september-table">
              <thead><tr><th scope="col">公司</th><th scope="col">占 03088</th>
                <th scope="col">513180 直持</th><th scope="col">经 03088</th><th scope="col">合计</th></tr></thead>
              <tbody>
                <tr v-for="row in response.companies" :key="row.codeIn513180">
                  <th scope="row">{{row.company}}<small>{{row.codeIn513180}}</small></th>
                  <td>{{fundPercent(row.fundPercent)}}</td><td>{{partPercent(row.directPortfolioPercent)}}</td>
                  <td>{{partPercent(row.nestedPortfolioPercent)}}</td><td>{{partPercent(row.sumPortfolioPercent)}}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p class="muted">后三列均为占固定组合净值的权重。</p>
        </details>
        <details class="september-details">
          <summary>展开行业和现金分布</summary>
          <dl class="september-sectors">
            <div v-for="[sector, weight] in Object.entries(response.sectorPercentAsPrinted)" :key="sector">
              <dt>{{sectorNames[sector] ?? sector}}</dt><dd>{{fundPercent(weight)}}</dd>
            </div>
          </dl>
          <p class="muted">按发行人原图显示精度保留，合计 {{fundPercent(response.printedSectorSumPercent)}}。</p>
        </details>
        <details class="september-details">
          <summary>官方九月月报与取证时点</summary>
          <p class="muted">
            <a v-if="evidenceUrl(response.source.filings.english.url)"
              :href="evidenceUrl(response.source.filings.english.url) + '#page=' + response.source.holdingsPage"
              target="_blank" rel="noopener">英文月报第 {{response.source.holdingsPage}} 页 ↗</a>
            ·
            <a v-if="evidenceUrl(response.source.filings.traditionalChinese.url)"
              :href="evidenceUrl(response.source.filings.traditionalChinese.url)"
              target="_blank" rel="noopener">繁中月报 ↗</a>
            。以下均为北京时间。
          </p>
          <dl class="september-times">
            <div><dt>发行人公开时间</dt><dd>
              {{response.source.issuerCatalogPublicationTime ? shanghaiClock(response.source.issuerCatalogPublicationTime) : '未知'}}
            </dd></div>
            <div><dt>英文实收</dt><dd><time :datetime="response.source.filings.english.receivedAt">{{shanghaiClock(response.source.filings.english.receivedAt)}}</time></dd></div>
            <div><dt>繁中实收</dt><dd><time :datetime="response.source.filings.traditionalChinese.receivedAt">{{shanghaiClock(response.source.filings.traditionalChinese.receivedAt)}}</time></dd></div>
            <div><dt>证据复核完成</dt><dd><time :datetime="response.checkedAt">{{shanghaiClock(response.checkedAt)}}</time></dd></div>
          </dl>
        </details>
      </template>
    </template>
  </section>
</template>

<style scoped>
.hk-september { border-top:1px solid var(--workbench-border); margin-top:16px; padding-top:12px; min-width:0; }
.hk-september h3 { font-size:1rem; margin:0; }
.september-links { display:flex; flex-wrap:wrap; gap:4px 14px; font-size:.86rem; }
.september-weight { display:inline-block; margin-right:8px; white-space:nowrap; }
.september-stats,.september-times,.september-sectors { display:grid; gap:8px; margin:8px 0; font-variant-numeric:tabular-nums; }
.september-stats { grid-template-columns:repeat(3,minmax(0,1fr)); }
.september-times { grid-template-columns:repeat(4,minmax(0,1fr)); }
.september-sectors { grid-template-columns:repeat(5,minmax(0,1fr)); }
.september-stats > div { padding:8px 9px; border:1px solid var(--workbench-border); border-radius:6px; min-width:0; }
.september-stats dt,.september-times dt,.september-sectors dt,.september-table small { color:var(--workbench-muted); font-size:.82rem; }
.september-stats dd,.september-times dd,.september-sectors dd { margin:3px 0 0; overflow-wrap:anywhere; }
.september-stats dd { font-weight:650; font-size:1.09rem; }
.september-details { margin:8px 0 0; }
.september-details summary { cursor:pointer; }
.september-details[open] summary { margin-bottom:6px; }
.september-table { table-layout:fixed; white-space:normal; }
.september-table th,.september-table td { padding:6px; overflow-wrap:anywhere; vertical-align:top; }
.september-table small { display:block; }
.september-table th:first-child { width:24%; }
@media (max-width:760px) {
  .september-stats,.september-times,.september-sectors { grid-template-columns:repeat(2,minmax(0,1fr)); }
}
@media (max-width:450px) {
  .september-table { font-size:11px; }
  .september-table th,.september-table td { padding:5px 3px; }
  .september-table small,.september-table thead th { font-size:10px; }
}
</style>
