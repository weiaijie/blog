<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, ref, shallowRef} from 'vue';
import {evidenceUrl, expansionAPI, fraction, fundLabel, sampleNames} from '../etfExpansion';
import {getJson} from '../state';

type Numeric = number|string;
type FundPeriod = {codes:string[]; navFraction:Numeric};
type PortfolioPeriod = {byFund:Record<string,Numeric>; navFraction:Numeric};
type ChangeRow<Period> = {
  id:string; name:string; june:Period|null; september:Period|null; change:Numeric|null;
};
type FundSnapshot = {
  kind:string;
  juneSource:{url:string}; septemberSource:{url:string};
  juneCoverage:Numeric; septemberCoverage:Numeric;
  rows:ChangeRow<FundPeriod>[];
};
type PortfolioSnapshot = {
  juneCoverage:Numeric; septemberCoverage:Numeric;
  juneRepeated:number; septemberRepeated:number;
  repeated:ChangeRow<PortfolioPeriod>[];
};
type HoldingsChanges = {
  scope:'disclosed_primary_position_snapshots';
  junePeriodEnd:string; septemberPeriodEnd:string;
  funds:Record<string,FundSnapshot>;
  portfolios:Record<string,PortfolioSnapshot>;
};

const props = defineProps<{code:string}>();
const endpoint = expansionAPI + '/holdings-change';
const periodKeys = ['june','september'] as const;
const portfolioNames:Record<string,string> = {...sampleNames, mainland_hong_kong:'中证500＋恒生科技'};
const changeFormat = new Intl.NumberFormat('zh-CN', {
  minimumFractionDigits:2, maximumFractionDigits:4, signDisplay:'exceptZero',
});
const snapshot = shallowRef<HoldingsChanges>();
const loading = ref(true);
const error = ref('');
const selectedFund = computed(() => snapshot.value?.funds[props.code]);
let request:AbortController|undefined;

function changeText(row:ChangeRow<FundPeriod|PortfolioPeriod>) {
  return row.june && row.september && row.change !== null
    ? changeFormat.format(Number(row.change)*100)
    : '—';
}

async function load() {
  request?.abort();
  const controller = new AbortController();
  request = controller;
  loading.value = true;
  error.value = '';
  try {
    const result = await getJson<HoldingsChanges>(endpoint,controller.signal);
    if (result?.scope !== 'disclosed_primary_position_snapshots' || !result.junePeriodEnd ||
        !result.septemberPeriodEnd || !result.funds || !result.portfolios) {
      throw Error('服务返回的两期持仓数据不完整。');
    }
    if (!controller.signal.aborted) snapshot.value = result;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '两期持仓查询失败。';
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

onMounted(load);
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <section class="panel holdings-changes" aria-labelledby="holdings-changes-title">
    <div class="section-head">
      <h2 id="holdings-changes-title">持仓变化 · 中报与三季报</h2>
      <a :href="endpoint" target="_blank" rel="noopener">Agent 持仓变化 JSON ↗</a>
    </div>
    <p v-if="loading" class="muted" role="status">正在载入两期披露持仓…</p>
    <div v-else-if="error" class="actions">
      <p role="alert">{{error}}</p>
      <el-button @click="load">重试持仓查询</el-button>
    </div>
    <template v-else-if="snapshot">
      <p class="muted">
        对照 {{snapshot.junePeriodEnd}} 与 {{snapshot.septemberPeriodEnd}} 的主要持仓披露。
        仅在两期均列出时计算权重变化。「未列」表示该期披露表里没有这项，实际持仓未知。
      </p>
      <template v-if="selectedFund">
        <h3 class="holdings-subtitle">{{fundLabel(code)}}</h3>
        <dl class="coverage-pair">
          <div>
            <dt>中报明细占基金净值</dt>
            <dd>{{fraction(selectedFund.juneCoverage)}}</dd>
            <a v-if="evidenceUrl(selectedFund.juneSource.url)" :href="evidenceUrl(selectedFund.juneSource.url)"
               target="_blank" rel="noopener">中报原件 ↗</a>
          </div>
          <div>
            <dt>三季报明细占基金净值</dt>
            <dd>{{fraction(selectedFund.septemberCoverage)}}</dd>
            <a v-if="evidenceUrl(selectedFund.septemberSource.url)" :href="evidenceUrl(selectedFund.septemberSource.url)"
               target="_blank" rel="noopener">三季报原件 ↗</a>
          </div>
        </dl>
        <p v-if="!selectedFund.rows.length" class="muted">该基金暂无可对照的主要持仓明细。</p>
        <div v-else class="table-scroll" tabindex="0" role="region" :aria-label="fundLabel(code)+'的两期披露持仓'">
          <table class="change-table">
            <thead><tr><th scope="col">持仓</th><th scope="col">中报</th><th scope="col">三季报</th>
              <th scope="col">变动<small>百分点</small></th></tr></thead>
            <tbody>
              <tr v-for="row in selectedFund.rows" :key="row.id">
                <th scope="row">{{row.name}}</th>
                <td v-for="key in periodKeys" :key="key">
                  <template v-if="row[key]">
                    {{fraction(row[key].navFraction)}}
                    <small v-if="row[key].codes.length">{{row[key].codes.join('、')}}</small>
                  </template>
                  <span v-else class="muted">未列</span>
                </td>
                <td>{{changeText(row)}}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <p v-else class="muted" role="status">{{fundLabel(code)}}暂无两期持仓记录。</p>
      <details v-if="Object.keys(snapshot.portfolios).length" class="portfolio-changes">
        <summary>示例组合的重复实体</summary>
        <p class="muted">按组合净值列示已披露的重复公司及同一期国债。每期仅统计在至少两只基金中列出的实体。</p>
        <details v-for="(portfolio,slug) in snapshot.portfolios" :key="slug" class="sample-change">
          <summary>{{portfolioNames[slug] ?? slug}}</summary>
          <dl class="coverage-pair">
            <div><dt>中报组合明细覆盖</dt><dd>{{fraction(portfolio.juneCoverage)}}</dd>
              <small>已确认重复 {{portfolio.juneRepeated}} 项</small></div>
            <div><dt>三季报组合明细覆盖</dt><dd>{{fraction(portfolio.septemberCoverage)}}</dd>
              <small>已确认重复 {{portfolio.septemberRepeated}} 项</small></div>
          </dl>
          <p v-if="!portfolio.repeated.length" class="muted">两期均未确认有重复披露的实体。</p>
          <div v-else class="table-scroll" tabindex="0" role="region"
               :aria-label="(portfolioNames[slug] ?? slug)+'的两期重复实体'">
            <table class="change-table">
              <thead><tr><th scope="col">重复实体</th><th scope="col">中报</th><th scope="col">三季报</th>
                <th scope="col">变动<small>百分点</small></th></tr></thead>
              <tbody>
                <tr v-for="row in portfolio.repeated" :key="row.id">
                  <th scope="row">{{row.name}}</th>
                  <td v-for="key in periodKeys" :key="key">
                    <template v-if="row[key]">
                      {{fraction(row[key].navFraction)}}
                      <small v-for="(value,fundCode) in row[key].byFund" :key="fundCode">
                        {{fundCode}} {{fraction(value)}}
                      </small>
                    </template>
                    <span v-else class="muted">未确认重复</span>
                  </td>
                  <td>{{changeText(row)}}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
      </details>
    </template>
  </section>
</template>

<style scoped>
.holdings-subtitle { margin:14px 0 6px; }
.coverage-pair { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px; margin:0 0 10px; }
.coverage-pair > div { padding:8px 10px; border:1px solid var(--workbench-border); border-radius:5px; }
.coverage-pair dt, .holdings-changes small { color:var(--workbench-muted); font-size:.82rem; }
.coverage-pair dd { margin:2px 0; font-size:1.1rem; font-weight:650; font-variant-numeric:tabular-nums; }
.coverage-pair a { font-size:.82rem; }
.change-table { table-layout:fixed; white-space:normal; }
.change-table th:first-child { width:37%; }
.change-table th, .change-table td { padding:7px 9px; vertical-align:top; overflow-wrap:anywhere; }
.holdings-changes small { display:block; font-weight:400; }
.portfolio-changes { margin-top:14px; }
.sample-change { padding:7px 0 0; margin-top:7px; border-top:1px solid var(--workbench-border); }
.holdings-changes summary { cursor:pointer; }
.sample-change[open] > summary { margin-bottom:7px; }
@media (max-width:650px) {
  .change-table th:first-child { width:33%; }
  .change-table th, .change-table td { padding:6px 4px; font-size:12px; }
  .change-table small { font-size:10px; }
}
</style>
