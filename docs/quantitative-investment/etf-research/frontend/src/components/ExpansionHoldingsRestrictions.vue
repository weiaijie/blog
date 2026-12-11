<script setup lang="ts">
import {computed, onBeforeUnmount, ref, shallowRef, watch} from 'vue';
import {evidenceUrl, expansionAPI, shanghaiClock} from '../etfExpansion';
import {getJson} from '../state';

type Position = {code:string; name:string; reason:string; restrictedFairValueCny:string; navFraction:string};
type Disclosure = {
  equityApplicable:boolean; indexTopTenRestrictedCount:number|null; restrictedActivePositions:Position[];
  activeRestrictedFairValueCny:string|null; activeRestrictedNavFraction:string|null; netAssetsCny:string;
  source:{url:string; page:number; sha256:string};
};
type Response = {status:'verified'|'not_yet_available'; periodEnd:string; asOf:string; observedAt:string;
  readyAt:string; funds:Record<string,Disclosure>; reportPath?:string};

const props = defineProps<{code:string; asOf:string; periodEnd:string; observedAt?:string}>();
const endpoint = expansionAPI + '/holdings-restrictions';
const reportRoot = 'https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/';

function queryUrl(asOf:string, observedAt?:string) {
  const params = new URLSearchParams({asOf});
  if (observedAt) params.set('observedAt', observedAt);
  return endpoint + '?' + params;
}

const requestUrl = computed(() => queryUrl(props.asOf, props.observedAt));
const response = shallowRef<Response>();
const result = computed(() => response.value?.status === 'verified' && response.value.periodEnd === props.periodEnd
  ? response.value.funds[props.code] : undefined);
const agentUrl = computed(() => response.value
  ? queryUrl(response.value.asOf, response.value.observedAt) : requestUrl.value);
const reportUrl = computed(() => {
  const path = result.value && response.value?.reportPath;
  if (!path || !/^reports\/[a-z0-9][a-z0-9._-]*\/[a-z0-9][a-z0-9._-]*$/.test(path)) return undefined;
  return reportRoot + path;
});
const sourceUrl = computed(() => {
  const source = result.value?.source;
  const url = source && evidenceUrl(source.url);
  if (!url) return undefined;
  const pageLink = new URL(url);
  if (!pageLink.hash) pageLink.hash = 'page=' + source.page;
  return pageLink.href;
});
const cnyFormat = new Intl.NumberFormat('zh-CN', {minimumFractionDigits:2, maximumFractionDigits:2});
const navFormat = new Intl.NumberFormat('zh-CN', {style:'percent', minimumFractionDigits:4, maximumFractionDigits:6});
const cny = (value:string|null) => value === null ? '未知' : cnyFormat.format(Number(value));
const nav = (value:string|null) => value === null ? '未知' : navFormat.format(Number(value));
const loading = ref(false);
const error = ref('');
let request:AbortController|undefined;

async function load() {
  request?.abort();
  const controller = new AbortController();
  request = controller;
  response.value = undefined;
  error.value = '';
  loading.value = true;
  try {
    const data = await getJson<Response>(requestUrl.value, controller.signal);
    if (!data?.readyAt || data.asOf !== props.asOf || !data.observedAt || !data.periodEnd ||
        (data.status !== 'not_yet_available' && (data.status !== 'verified' || !data.funds?.[props.code]))) {
      throw Error('季报流通限制证据格式不完整。');
    }
    if (!controller.signal.aborted) response.value = data;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '季报流通限制证据读取失败。';
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

watch(requestUrl, load, {immediate:true});
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <section class="stock-restrictions" aria-labelledby="stock-restrictions-title">
    <div class="restrictions-head">
      <h3 id="stock-restrictions-title">底层股票流通限制</h3>
      <div class="restrictions-links">
        <a :href="agentUrl" target="_blank" rel="noopener">Agent 流通限制 JSON ↗</a>
        <a v-if="reportUrl" :href="reportUrl" target="_blank" rel="noopener">封存证据 ↗</a>
      </div>
    </div>
    <p v-if="loading" role="status" class="muted">正在查询季报流通限制…</p>
    <div v-else-if="error" class="actions">
      <p role="alert">{{error}}</p><el-button @click="load">重试流通限制查询</el-button>
    </div>
    <p v-else-if="response && !result" role="status" class="muted">该查询时点的本期流通限制证据尚未就绪。</p>
    <template v-else-if="result && response">
      <p class="muted">报告期末 <time :datetime="response.periodEnd">{{response.periodEnd}}</time>。
        季报证据核对完成于 <time :datetime="response.readyAt">{{shanghaiClock(response.readyAt)}}（北京时间）</time>。</p>
      <template v-if="result.equityApplicable">
        <dl class="restriction-stats">
          <div><dt>指数投资前十</dt><dd v-if="result.indexTopTenRestrictedCount === 0">季报列示无流通受限股票</dd>
            <dd v-else>{{result.indexTopTenRestrictedCount === null ? '未知' : result.indexTopTenRestrictedCount + ' 只流通受限'}}</dd></div>
          <div><dt>积极投资流通受限</dt><dd>{{result.restrictedActivePositions.length}} 条披露</dd></div>
          <div><dt>受限部分公允价值合计</dt><dd>{{cny(result.activeRestrictedFairValueCny)}} 元</dd></div>
          <div><dt>受限部分占基金净值</dt><dd>{{nav(result.activeRestrictedNavFraction)}}</dd></div>
        </dl>
        <p class="muted">比例以基金净资产 {{cny(result.netAssetsCny)}} 元为分母。披露列出流通受限部分的公允价值，实际受限股数未知。</p>
        <div v-if="result.restrictedActivePositions.length" class="table-scroll" role="region" tabindex="0" aria-label="积极投资流通受限证券明细">
          <table>
            <thead><tr><th scope="col">证券</th><th scope="col">流通受限原因</th><th scope="col">受限部分公允价值（元）</th><th scope="col">占基金净值</th></tr></thead>
            <tbody>
              <tr v-for="position in result.restrictedActivePositions" :key="position.code">
                <th scope="row">{{position.name}}<small>{{position.code}}</small></th>
                <td>{{position.reason}}</td><td>{{cny(position.restrictedFairValueCny)}}</td><td>{{nav(position.navFraction)}}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <p v-else>本期季报无股票持仓，股票流通限制不适用。</p>
      <p class="muted">ETF 自身在二级市场的停复牌、盘口和订单成交需查对应的执行证据。</p>
      <p v-if="sourceUrl"><a :href="sourceUrl" target="_blank" rel="noopener">官方季报第 {{result.source.page}} 页 ↗</a></p>
    </template>
  </section>
</template>

<style scoped>
.stock-restrictions { margin-top:18px; border-top:1px solid var(--workbench-border); padding-top:15px; min-width:0; }
.restrictions-head { display:flex; flex-wrap:wrap; align-items:baseline; justify-content:space-between; gap:6px 14px; }
.restrictions-head h3 { margin:0; }
.restrictions-links { display:flex; flex-wrap:wrap; gap:4px 12px; }
.restriction-stats { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:10px; margin-block:12px; }
.restriction-stats dt, td small, th small { color:var(--workbench-muted); font-size:.85rem; }
.restriction-stats dd { margin:3px 0 0; font-variant-numeric:tabular-nums; font-weight:600; overflow-wrap:anywhere; }
.stock-restrictions th small { display:block; }
@media (max-width:760px) { .restriction-stats { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media (max-width:480px) {
  .stock-restrictions table { white-space:normal; }
  .stock-restrictions th, .stock-restrictions td { padding:8px 4px; }
  .stock-restrictions tbody td:nth-child(n+3) { white-space:nowrap; }
}
</style>
