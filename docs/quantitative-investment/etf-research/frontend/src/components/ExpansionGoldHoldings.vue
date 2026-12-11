<script setup lang="ts">
import {computed, onBeforeUnmount, ref, shallowRef, watch} from 'vue';
import {evidenceUrl, expansionAPI, shanghaiClock} from '../etfExpansion';
import {getJson} from '../state';

type Period = {
  netAssetsCny:string;
  source:{url:string; publishedDate:string};
  spot:{code:string; reportedQuantity:string; fairValueCny:string; fundNavFraction:string};
  deferredContract:null|{code:string; reportedPositionQuantity:string; positionSide:'long';
    marketValueCny:string; fairValueChangeCny:string; offsettableFuturesReceiptsCny:string};
  derivativeAccounting:{scope:string; carryingNetCny:string; printedAmount?:string};
  goldLeasing:{periodRegistrationFeeCny:string|null; periodEndLeasedOutAmountCny:string|null};
};
type Clock = {asOf:string; observedAt:string; checkedAt:string};
type Response = Clock & (
  {status:'not_yet_available'} | {status:'verified'; code:'518880'; periods:Record<string,Period>}
);

const props = defineProps<{asOf:string; observedAt?:string}>();
const endpoint = computed(() => {
  const query = new URLSearchParams({asOf:props.asOf});
  if (props.observedAt) query.set('observedAt', props.observedAt);
  return expansionAPI + '/holdings-gold?' + query;
});
const reportUrl = 'https://github.com/weiaijie/blog/tree/redesign-pc/docs/quantitative-investment/etf-research/reports/2026-12-12-518880-gold-asset-exposure';
const response = shallowRef<Response>();
const dateEntries = computed(() => response.value?.status === 'verified' ? Object.entries(response.value.periods) : []);
const agentUrl = computed(() => {
  if (!response.value) return endpoint.value;
  const query = new URLSearchParams({asOf:response.value.asOf, observedAt:response.value.observedAt});
  return expansionAPI + '/holdings-gold?' + query;
});
const cnyFormat = new Intl.NumberFormat('zh-CN', {minimumFractionDigits:2, maximumFractionDigits:2});
const quantityFormat = new Intl.NumberFormat('zh-CN', {maximumFractionDigits:2});
const rateFormat = new Intl.NumberFormat('zh-CN', {style:'percent', minimumFractionDigits:6, maximumFractionDigits:6});
const cny = (value?:string|null) => value == null ? '未知' : cnyFormat.format(Number(value));

const rows: [string, (period:Period) => string][] = [
  ['基金净资产（元）', p => cny(p.netAssetsCny)],
  ['Au9999 现货公允价值（元）', p => cny(p.spot.fairValueCny)],
  ['现货公允价值占基金净值', p => rateFormat.format(Number(p.spot.fundNavFraction))],
  ['Au(T+D) 持仓量', p => p.deferredContract ? '+' + quantityFormat.format(Number(p.deferredContract.reportedPositionQuantity)) : '未知'],
  ['Au(T+D) 市值（元）', p => cny(p.deferredContract?.marketValueCny)],
  ['Au(T+D) 公允价值变动（元）', p => cny(p.deferredContract?.fairValueChangeCny)],
  ['可抵销期货暂收款（元）', p => cny(p.deferredContract?.offsettableFuturesReceiptsCny)],
  ['衍生品账面列（元）', p => p.derivativeAccounting.printedAmount === '-' ?
    '横线，账面按 0.00 列示' : '净额 ' + cny(p.derivativeAccounting.carryingNetCny)],
  ['报告期贵金属租借登记费（元）', p => cny(p.goldLeasing.periodRegistrationFeeCny)],
  ['期末贵金属租出余额（元）', p => cny(p.goldLeasing.periodEndLeasedOutAmountCny)],
];

const loading = ref(false);
const error = ref('');
let request:AbortController|undefined;

async function load() {
  request?.abort();
  const controller = new AbortController();
  request = controller;
  response.value = undefined;
  loading.value = true;
  error.value = '';
  try {
    const data = await getJson<Response>(endpoint.value, controller.signal);
    if (data.status === 'verified' && (!data.periods['2026-06-30'] || !data.periods['2026-09-30'])) {
      throw Error('黄金持仓披露缺少报告期。');
    }
    if (!controller.signal.aborted) response.value = data;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '黄金持仓查询失败。';
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

watch(endpoint, load, {immediate:true});
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <section class="panel gold-holdings" aria-labelledby="gold-holdings-heading">
    <div class="gold-head">
      <h3 id="gold-holdings-heading">黄金现货与延期交收</h3>
      <div class="gold-links">
        <a :href="agentUrl" target="_blank" rel="noopener">Agent 黄金持仓 JSON ↗</a>
        <a :href="reportUrl" target="_blank" rel="noopener">复算报告 ↗</a>
      </div>
    </div>
    <p v-if="loading" class="muted" role="status">正在查询黄金持仓披露…</p>
    <div v-else-if="error" class="gold-links">
      <p role="alert">{{error}}</p>
      <el-button @click="load">重试</el-button>
    </div>
    <p v-else-if="response?.status === 'not_yet_available'" class="muted" role="status">
      查询日 {{response.asOf}} 的两期黄金对照尚未就绪。核对完成时间为北京时间 {{shanghaiClock(response.checkedAt)}}。
    </p>
    <template v-else-if="dateEntries.length && response">
      <p class="muted">六月有 Au(T+D) 多头市值。由于公允价值变动与可抵销期货暂收款相等，账面净额为零。九月只披露衍生品资产组合账面列，合约市值仍未知。</p>
      <div class="gold-scroll" role="region" tabindex="0" aria-label="黄金持仓两期对照">
        <table>
          <thead><tr><th scope="col">披露项</th><th v-for="[day] in dateEntries" :key="day" scope="col">{{day}}</th></tr></thead>
          <tbody>
            <tr v-for="[label, show] in rows" :key="label">
              <th scope="row">{{label}}</th><td v-for="[day, period] in dateEntries" :key="day">{{show(period)}}</td>
            </tr>
            <tr>
              <th scope="row">报告来源</th>
              <td v-for="[day, period] in dateEntries" :key="day">
                <a v-if="evidenceUrl(period.source.url)" :href="evidenceUrl(period.source.url)" target="_blank" rel="noopener">官方报告 ↗</a>
                <small>{{period.source.publishedDate}}</small>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="muted">租借登记费属于报告期费用。期末租出余额仍待披露。证据核对于北京时间 {{shanghaiClock(response.checkedAt)}} 完成。</p>
    </template>
  </section>
</template>

<style scoped>
.gold-holdings { min-width:0; }
.gold-head, .gold-links { display:flex; align-items:center; gap:6px 14px; flex-wrap:wrap; }
.gold-head { justify-content:space-between; }
.gold-head h3 { margin:0; }
.gold-scroll { overflow-x:auto; }
table { width:100%; min-width:280px; table-layout:fixed; border-collapse:collapse; }
th, td { padding:8px; border-bottom:1px solid var(--el-border-color-lighter); text-align:left; overflow-wrap:anywhere; }
thead th:first-child { width:38%; }
tbody th { font-weight:500; }
td { font-variant-numeric:tabular-nums; }
td small { display:block; }
@media (max-width:520px) {
  th, td { padding:6px 3px; font-size:12px; }
}
</style>
