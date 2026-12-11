<script setup lang="ts">
import {computed, onBeforeUnmount, ref, shallowRef, watch} from 'vue';
import {amount, evidenceUrl, expansionAPI, fundLabel, fundNames, shanghaiClock} from '../etfExpansion';
import {getJson} from '../state';

type Numeric = string | number;
type Exposure = {issuerCount:number; contribution:Numeric; matchedLowerContribution:Numeric};
type Holding = {security:string; fairValueCny:Numeric; portfolioFraction:Numeric};
type Issuer = {
  issuerId:string; company:string; byFund:Record<string,Holding>;
  portfolioFraction:Numeric; matchedLowerFraction:Numeric;
};
type Identity = {aCode:string; hkCode:string; domesticClass:string; hongKongClass:string;
  sourceUrl:string; page:number; sourceReceivedAt:string|null};
type Comparison = {weights:Record<string,Numeric>; verifiedDirect:Exposure; priorBothLeading:Exposure; issuers:Issuer[]};
type Snapshot = {asOf:string; observedAt:string; periodEnd:string; checkedAt:string};

const allocations = [
  {id:'mainland_300_hang_seng',codes:['510300','159920']},
  {id:'mainland_300_hang_seng_tech',codes:['510300','513180']},
  {id:'mainland_500_hang_seng',codes:['510500','159920']},
  {id:'mainland_hong_kong',codes:['510500','513180']},
] as const;
type Allocation = typeof allocations[number];
type Verified = Snapshot & {
  status:'verified'; comparisons:Record<Allocation['id'],Comparison>;
  funds:Record<string,{source:{url:string}}>; issuerIdentities:Record<string,Identity>;
  issuerUniverseCoverage:null; indirectExposure:null;
  excludedRelations:{aCode:string; hkCode:string; reason:string}[];
};
type Response = Verified | (Snapshot & {status:'not_yet_available'});

const props = defineProps<{asOf:string; observedAt?:string}>();
const route = expansionAPI + '/holdings-direct-ah';
const reportRoot = 'https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/reports/2026-12-12-ah-interim-full-holdings/';
const endpoint = computed(() => {
  const query = new URLSearchParams({asOf:props.asOf});
  if (props.observedAt) query.set('observedAt',props.observedAt);
  return route + '?' + query;
});
const response = shallowRef<Response>();
const agentUrl = computed(() => response.value
  ? route + '?' + new URLSearchParams({asOf:response.value.asOf,observedAt:response.value.observedAt}) : endpoint.value);
const verified = computed(() => response.value?.status === 'verified' ? response.value : null);
const selected = ref<Allocation>(allocations[0]);
const comparison = computed(() => verified.value?.comparisons[selected.value.id]);
const percentFormat = new Intl.NumberFormat('zh-CN',{style:'percent',minimumFractionDigits:5,maximumFractionDigits:5});
const percent = (value:Numeric) => percentFormat.format(Number(value));
const groupLabel = (group:Allocation) => group.codes.map(code=>fundNames[code]).join(' ＋ ');
const loading = ref(true);
const error = ref('');
let request:AbortController|undefined;

function sourceLink(identity:Identity) {
  const link = evidenceUrl(identity.sourceUrl);
  return link ? link.split('#')[0] + '#page=' + identity.page : undefined;
}

async function load() {
  request?.abort();
  const controller = new AbortController();
  request = controller;
  loading.value = true;
  error.value = '';
  response.value = undefined;
  try {
    const data = await getJson<Response>(endpoint.value,controller.signal);
    if (!data?.periodEnd || !data.checkedAt || !data.observedAt || data.asOf !== props.asOf ||
        (data.status !== 'not_yet_available' && (data.status !== 'verified' ||
          !allocations.every(group=>Array.isArray(data.comparisons?.[group.id]?.issuers) &&
            data.comparisons[group.id].issuers.every(row=>data.issuerIdentities?.[row.issuerId] &&
              group.codes.every(code=>row.byFund?.[code])))))) {
      throw Error('同发行人持仓、股类或取证时点不完整。');
    }
    if (!controller.signal.aborted) response.value = data;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '同发行人持仓查询失败。';
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

watch(endpoint,load,{immediate:true});
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <section class="panel ah-direct" aria-labelledby="ah-direct-title">
    <div class="section-head">
      <h2 id="ah-direct-title">A/H 市场同发行人敞口</h2>
      <div class="ah-links">
        <a :href="agentUrl" target="_blank" rel="noopener">Agent 同发行人 JSON ↗</a>
        <a :href="reportRoot+'README.md'" target="_blank" rel="noopener">复算报告 ↗</a>
        <a :href="reportRoot+'identities.json'" target="_blank" rel="noopener">发行人身份清单 ↗</a>
      </div>
    </div>
    <p v-if="loading" role="status" class="muted">正在载入境内和香港同发行人持仓…</p>
    <div v-else-if="error" class="actions">
      <p role="alert">{{error}}</p><el-button @click="load()">重试同发行人查询</el-button>
    </div>
    <p v-else-if="response?.status === 'not_yet_available'" role="status" class="muted">
      查询日 {{response.asOf}} 的同发行人证据尚未就绪。目标报告期末 {{response.periodEnd}}。
    </p>
    <template v-else-if="verified && comparison">
      <div class="ah-context">
        <span>报告期末 {{verified.periodEnd}}</span><span>查询日 {{verified.asOf}}</span>
        <span>证据核对完成 <time :datetime="verified.checkedAt">{{shanghaiClock(verified.checkedAt)}}</time>（北京时间）</span>
        <span>查询时点 <time :datetime="verified.observedAt">{{shanghaiClock(verified.observedAt)}}</time>（北京时间）</span>
      </div>
      <p class="muted">每组境内股票 ETF 和港股 ETF 各占 25%，五年国债 ETF 占 50%。分母为整个组合净值。</p>
      <div class="table-scroll" role="region" tabindex="0" aria-label="四组组合的同发行人敞口">
        <table class="ah-summary">
          <thead><tr><th scope="col">组合</th><th scope="col">同日前列共同发行人</th><th scope="col">直持共同发行人</th>
            <th scope="col">两只 ETF 贡献合计</th><th scope="col">逐公司较小贡献之和</th></tr></thead>
          <tbody>
            <tr v-for="group in allocations" :key="group.id">
              <th scope="row"><button class="text-button" :aria-pressed="selected.id===group.id" @click="selected=group">{{groupLabel(group)}}</button></th>
              <td>{{verified.comparisons[group.id].priorBothLeading.issuerCount}} 家</td>
              <td>{{verified.comparisons[group.id].verifiedDirect.issuerCount}} 家</td>
              <td>{{percent(verified.comparisons[group.id].verifiedDirect.contribution)}}</td>
              <td>{{percent(verified.comparisons[group.id].verifiedDirect.matchedLowerContribution)}}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="muted">两地证券按已核发行人归并，股类采用官方原文。直接披露范围以外的发行人覆盖和间接持仓敞口仍未知。</p>
      <details class="ah-issuers">
        <summary>{{groupLabel(selected)}} · 展开 {{comparison.verifiedDirect.issuerCount}} 家发行人</summary>
        <div class="table-scroll" role="region" tabindex="0" aria-label="同发行人逐券贡献">
          <table class="ah-holdings">
            <thead><tr><th scope="col">发行人</th><th v-for="code in selected.codes" :key="code" scope="col">{{fundLabel(code)}}</th>
              <th scope="col">合计与较小贡献</th></tr></thead>
            <tbody>
              <tr v-for="row in comparison.issuers" :key="row.issuerId">
                <th scope="row">
                  {{row.company}}
                  <small><a v-if="sourceLink(verified.issuerIdentities[row.issuerId]!)" :href="sourceLink(verified.issuerIdentities[row.issuerId]!)"
                    target="_blank" rel="noopener">身份原件第 {{verified.issuerIdentities[row.issuerId]!.page}} 页 ↗</a></small>
                </th>
                <td v-for="(code,index) in selected.codes" :key="code">
                  {{percent(row.byFund[code]!.portfolioFraction)}}
                  <small>{{row.byFund[code]!.security}} · {{index===0 ? verified.issuerIdentities[row.issuerId]!.domesticClass : verified.issuerIdentities[row.issuerId]!.hongKongClass}}</small>
                  <small>{{amount(row.byFund[code]!.fairValueCny)}} 元</small>
                </td>
                <td>{{percent(row.portfolioFraction)}}<small>较小 {{percent(row.matchedLowerFraction)}}</small></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="ah-links ah-fund-links">
          <a v-for="code in selected.codes" :key="code" :href="evidenceUrl(verified.funds[code]!.source.url)"
            target="_blank" rel="noopener">{{fundLabel(code)}}官方中报 ↗</a>
        </div>
      </details>
      <p v-for="item in verified.excludedRelations" :key="item.aCode+'-'+item.hkCode" class="muted">
        {{item.aCode}} 与 {{item.hkCode}} 保留为不同发行人。{{item.reason}}
      </p>
    </template>
  </section>
</template>

<style scoped>
.ah-links,.ah-context { display:flex; flex-wrap:wrap; gap:4px 14px; font-size:.86rem; }
.ah-context,.ah-holdings small { color:var(--workbench-muted); }
.ah-summary .text-button { padding:4px 0; }
.ah-summary [aria-pressed='true'] { font-weight:700; }
.ah-holdings td,.ah-holdings th { vertical-align:top; }
.ah-holdings small { display:block; }
.ah-issuers summary { cursor:pointer; }
.ah-issuers[open] summary,.ah-fund-links { margin:8px 0; }
</style>
