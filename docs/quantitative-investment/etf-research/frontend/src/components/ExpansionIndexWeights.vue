<script setup lang="ts">
import {computed, onBeforeUnmount, ref, shallowRef, watch} from 'vue';
import {evidenceUrl, expansionAPI, fundLabel, shanghaiClock, type Holdings} from '../etfExpansion';
import {getJson} from '../state';

type Weights = {
  indexWeightPct:string; fundNavWeightPct:string; normalizedStockWeightPct:string;
  gapPp:string; stockAllocationEffectPp:string; stockMixEffectPp:string;
};
type QuarterFund = {
  directStocksToNavPct:string; total:Weights;
  rows:(Weights & {ticker:string; name:string})[];
  source:{url:string};
  activeInvestmentDisclosure?:{maxUnlistedActiveAcrossMatchedTenPp:string};
};
type DailyIndex = {dates:Record<string,{sourceUrl:string; constituents:number; topTenPct:string}>};
type Contribution = {hsiContributionPct:string; hstechContributionPct:string; combinedContributionPct:string};
type Overlap = Contribution & {
  commonHongKongSecurityCodes:number; sumOfPerSecuritySmallerContributionsPct:string;
  topThreeByCombinedContribution:(Contribution & {code:string})[];
};
type Study<T> = {sourcePath:string; sourceCommit:string; report:T};
type Evidence = {
  schemaVersion:number; asOf:string; observedAt:string; publishedAt:string|null;
  status:'verified'|'not_yet_available';
  studies:{
    quarterFunds?:Study<{periodEnd:string; funds:Record<string,QuarterFund>}>;
    hkDaily?:Study<{
      indexes:{hsi:DailyIndex; hstech:DailyIndex};
      portfolioOverlap:{allocationPct:{hsi:string; hstech:string; other_unanalysed:string}; dates:Record<string,Overlap>};
    }>;
    spxAmd?:Study<{
      sourceTables:{natixis:{AMD:{portfolio:string; benchmark:string}}; gsam:{AMD:{activeBeta:string; benchmark:string}}};
      conclusions:{date:string; amdReportedBenchmarkPercent:string; tenHighestSecuritiesWeightSumPercent:string;
        nineIssuersPlusAmdDisplayedWeightSumPercent:string; clearbridgeReportedTopTenCompaniesPercent:string;
        amdSeptemberCloseIssuerRank:number|null; full513500SeptemberHoldingWeightOfAmd:string|null};
    }>;
  };
};

const props = defineProps<{holdings:Holdings; serverObservedAt?:string}>();
const hindsight = ref(false);
const endpoint = computed(() => {
  const params = new URLSearchParams({asOf:props.holdings.as_of});
  if (hindsight.value && props.serverObservedAt) params.set('observedAt',props.serverObservedAt);
  return expansionAPI + '/index-weight-evidence?' + params;
});
const result = shallowRef<Evidence>();
const agentLink = computed(() => result.value
  ? expansionAPI+'/index-weight-evidence?'+new URLSearchParams({asOf:result.value.asOf, observedAt:result.value.observedAt})
  : endpoint.value);
const error = ref('');
const sections = [
  {key:'hkDaily',label:'港股指数重叠'}, {key:'quarterFunds',label:'ETF 与指数权重'}, {key:'spxAmd',label:'AMD 指数权重'},
] as const;
const selected = ref<keyof Evidence['studies']>('hkDaily');
const fundCode = ref('');
const day = ref('');
const studies = computed(() => result.value?.studies);
const available = computed(() => sections.filter(({key}) => studies.value?.[key]));
const quarter = computed(() => studies.value?.quarterFunds?.report);
const fund = computed(() => quarter.value?.funds[fundCode.value]);
const hk = computed(() => studies.value?.hkDaily?.report);
const overlap = computed(() => hk.value?.portfolioOverlap.dates[day.value]);
const amd = computed(() => studies.value?.spxAmd?.report);
const indexKeys = ['hsi','hstech'] as const;
const indexNames = {hsi:'恒生指数',hstech:'恒生科技'};
const hkNames = computed(() => new Map(
  Object.values(props.holdings.funds).flatMap(f => f.positions.filter(p => p.market === 'HK').map(p => [p.code,p.name] as const)),
));
const percent = (value:string) => Number(value).toLocaleString('zh-CN',{maximumFractionDigits:8}) + '%';
const pp = (value:string) => Number(value).toLocaleString('zh-CN',{maximumFractionDigits:8,signDisplay:'exceptZero'});
const reportLink = computed(() => {
  const source = studies.value?.[selected.value];
  if (!source || !/^[0-9a-f]{40}$/.test(source.sourceCommit) || !/^reports\/[\w-]+\/results\.json$/.test(source.sourcePath)) return;
  return 'https://github.com/weiaijie/blog/blob/'+source.sourceCommit+'/docs/quantitative-investment/etf-research/'+source.sourcePath.replace(/results\.json$/, 'README.md');
});
let request:AbortController|undefined;
async function load() {
  request?.abort();
  const controller = new AbortController();
  request = controller;
  result.value = undefined;
  error.value = '';
  try {
    const data = await getJson<Evidence>(endpoint.value, controller.signal);
    if (controller.signal.aborted) return;
    if (data.schemaVersion !== 1 || data.asOf !== props.holdings.as_of || !data.observedAt || !data.studies ||
        !['verified','not_yet_available'].includes(data.status)) throw Error('指数证据与本次查询不一致。');
    result.value = data;
    if (!data.studies[selected.value] && available.value.length) selected.value = available.value[0].key;
    const dates = Object.keys(data.studies.hkDaily?.report.portfolioOverlap.dates ?? {}).sort();
    day.value = dates.at(-1) ?? '';
    const funds = Object.keys(data.studies.quarterFunds?.report.funds ?? {}).sort();
    if (!funds.includes(fundCode.value)) fundCode.value = funds[0] ?? '';
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '指数证据加载失败。';
  }
}
watch(endpoint,load,{immediate:true});
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <section class="panel weight-evidence" aria-labelledby="expansion-index-weights-title">
    <div class="section-head">
      <h2 id="expansion-index-weights-title" tabindex="-1">指数权重与重复持仓</h2>
      <a :href="agentLink" target="_blank" rel="noopener">Agent 同期证据 JSON ↗</a>
    </div>
    <fieldset class="knowledge-clock">
      <legend>截至 {{holdings.as_of}} 的权重</legend>
      <label><input v-model="hindsight" type="radio" :value="false">仅看当时已知</label>
      <label><input v-model="hindsight" type="radio" :value="true" :disabled="!serverObservedAt">按现在已核资料回看</label>
    </fieldset>
    <p v-if="hindsight" class="muted">回看包括当日之后才核实的材料，仅供事后研究。</p>
    <p v-if="result" class="muted">资料可见时点 {{shanghaiClock(result.observedAt)}}（北京时间）。</p>
    <p v-if="error" role="alert">{{error}} <el-button @click="load">重试指数证据</el-button></p>
    <p v-else-if="!result" class="muted" role="status">正在核对所选日期的指数证据…</p>
    <p v-else-if="result.status==='not_yet_available' || !available.length" class="muted" role="status">
      截至本次查询时点，{{result.asOf}} 可用的权重对照尚未发布。
    </p>
    <template v-else>
      <div class="actions evidence-controls" role="group" aria-label="选择指数权重研究">
        <el-button v-for="item in available" :key="item.key" :type="selected===item.key?'primary':'default'"
          :aria-pressed="selected===item.key" @click="selected=item.key">{{item.label}}</el-button>
      </div>
      <template v-if="selected==='hkDaily' && hk && overlap">
        <div class="section-head">
          <h3>两个港股指数同时持有哪些股票？</h3>
          <label>指数收盘日
            <select v-model="day"><option v-for="date in Object.keys(hk.portfolioOverlap.dates).sort()" :key="date">{{date}}</option></select>
          </label>
        </div>
        <p>按恒生指数 {{percent(hk.portfolioOverlap.allocationPct.hsi)}}、恒生科技 {{percent(hk.portfolioOverlap.allocationPct.hstech)}} 模拟配比，
          两个指数共同持有 <strong>{{overlap.commonHongKongSecurityCodes}} 只</strong>证券，共占整个组合 <strong>{{percent(overlap.combinedContributionPct)}}</strong>。
          其余 {{percent(hk.portfolioOverlap.allocationPct.other_unanalysed)}} 的配置未分析。</p>
        <p class="muted">恒指贡献 {{percent(overlap.hsiContributionPct)}}，恒生科技贡献 {{percent(overlap.hstechContributionPct)}}。
          对每只共同证券取两个指数贡献中的较小值，合计 {{percent(overlap.sumOfPerSecuritySmallerContributionsPct)}}。同日 ETF 实际重叠待基金披露。</p>
        <div class="table-scroll" tabindex="0" role="region" aria-label="三个贡献最大的共同证券">
          <table><caption>对整个模拟组合贡献最大的三只共同证券</caption>
            <thead><tr><th scope="col">港股证券</th><th scope="col">恒指贡献</th><th scope="col">恒生科技贡献</th><th scope="col">合计</th></tr></thead>
            <tbody><tr v-for="stock in overlap.topThreeByCombinedContribution" :key="stock.code">
              <th scope="row">{{hkNames.get(stock.code.split('.')[0].padStart(5,'0'))}} <small>{{stock.code}}</small></th>
              <td>{{percent(stock.hsiContributionPct)}}</td><td>{{percent(stock.hstechContributionPct)}}</td><td>{{percent(stock.combinedContributionPct)}}</td>
            </tr></tbody>
          </table>
        </div>
        <ul class="sources">
          <li v-for="id in indexKeys" :key="id"><a :href="evidenceUrl(hk.indexes[id].dates[day].sourceUrl)" target="_blank" rel="noopener">
            {{indexNames[id]}}收盘原件 ↗</a> · 共 {{hk.indexes[id].dates[day].constituents}} 只，前十占指数 {{percent(hk.indexes[id].dates[day].topTenPct)}}</li>
        </ul>
      </template>
      <template v-if="selected==='quarterFunds' && quarter && fund">
        <div class="section-head">
          <h3>同一批前十证券按不同分母占多少？</h3>
          <label>对照基金 <select v-model="fundCode"><option v-for="code in Object.keys(quarter.funds).sort()" :key="code" :value="code">{{fundLabel(code)}}</option></select></label>
        </div>
        <p>{{quarter.periodEnd}} 指数前十只证券占指数 <strong>{{percent(fund.total.indexWeightPct)}}</strong>。
          基金可逐只确认的相同证券占基金净资产 <strong>{{percent(fund.total.fundNavWeightPct)}}</strong>，
          占基金直接持有的股票市值 <strong>{{percent(fund.total.normalizedStockWeightPct)}}</strong>。</p>
        <p class="muted">基金直接股票市值占净资产 {{percent(fund.directStocksToNavPct)}}。
          以前十证券的基金净值权重减指数权重，差 {{pp(fund.total.gapPp)}} 个百分点，其中股票仓位贡献 {{pp(fund.total.stockAllocationEffectPp)}}，
          股票内部配比贡献 {{pp(fund.total.stockMixEffectPp)}} 个百分点。</p>
        <p v-if="fund.activeInvestmentDisclosure" class="muted">未逐只披露的积极投资可能额外计入这十只证券，合计最多 {{fund.activeInvestmentDisclosure.maxUnlistedActiveAcrossMatchedTenPp}} 个百分点。</p>
        <details :key="fundCode"><summary>逐只核对 {{fund.rows.length}} 只证券</summary>
          <div class="table-scroll" tabindex="0" role="region" aria-label="同一证券按三种权重口径比较">
            <table><thead><tr><th scope="col">证券</th><th scope="col">指数</th><th scope="col">基金净值</th><th scope="col">直接股票</th></tr></thead>
              <tbody><tr v-for="row in fund.rows" :key="row.ticker"><th scope="row">{{row.name}} <small>{{row.ticker}}</small></th>
                <td>{{percent(row.indexWeightPct)}}</td><td>{{percent(row.fundNavWeightPct)}}</td><td>{{percent(row.normalizedStockWeightPct)}}</td>
              </tr></tbody>
            </table>
          </div>
        </details>
        <a :href="evidenceUrl(fund.source.url)" target="_blank" rel="noopener">基金季报原件 ↗</a>
      </template>
      <template v-if="selected==='spxAmd' && amd">
        <h3>AMD 在标普 500 中占多少？</h3>
        <p>{{amd.conclusions.date}} 的指数权重为 <strong>{{percent(amd.conclusions.amdReportedBenchmarkPercent)}}</strong>。
          两家机构季末报表的基准列一致。</p>
        <div class="table-scroll" tabindex="0" role="region" aria-label="AMD 的策略权重和指数权重">
          <table><thead><tr><th scope="col">披露机构</th><th scope="col">机构策略</th><th scope="col">标普 500</th></tr></thead>
            <tbody><tr><th scope="row">Natixis</th><td>{{percent(amd.sourceTables.natixis.AMD.portfolio)}}</td><td>{{percent(amd.sourceTables.natixis.AMD.benchmark)}}</td></tr>
              <tr><th scope="row">高盛资产管理</th><td>{{percent(amd.sourceTables.gsam.AMD.activeBeta)}}</td><td>{{percent(amd.sourceTables.gsam.AMD.benchmark)}}</td></tr></tbody>
          </table>
        </div>
        <p>前十只证券合计 {{percent(amd.conclusions.tenHighestSecuritiesWeightSumPercent)}}，其中 Alphabet 有两类股。合并为九家公司再加 AMD，
          已知权重合计 {{percent(amd.conclusions.nineIssuersPlusAmdDisplayedWeightSumPercent)}}。ClearBridge 披露的前十家公司合计 {{percent(amd.conclusions.clearbridgeReportedTopTenCompaniesPercent)}}。</p>
        <p class="muted">AMD 在季末的发行人排名为{{amd.conclusions.amdSeptemberCloseIssuerRank ?? '未知'}}。
          513500 季末实际持有 AMD 的权重为{{amd.conclusions.full513500SeptemberHoldingWeightOfAmd===null?'未知':percent(amd.conclusions.full513500SeptemberHoldingWeightOfAmd)}}。</p>
      </template>
      <p class="evidence-note"><a v-if="reportLink" :href="reportLink" target="_blank" rel="noopener">本项研究报告与来源 ↗</a>
        <span v-if="result.publishedAt">证据公开读回于 {{shanghaiClock(result.publishedAt)}}（北京时间）</span></p>
    </template>
  </section>
</template>

<style scoped>
.evidence-controls,.evidence-note { display:flex; align-items:center; flex-wrap:wrap; gap:8px 15px; }
.evidence-controls { margin:6px 0 18px; }
.evidence-controls .el-button { margin:0; }
.weight-evidence label { display:grid; gap:3px; font-size:.84rem; }
.knowledge-clock { display:flex; align-items:center; flex-wrap:wrap; gap:4px 16px; margin:8px 0; padding:0; border:0; }
.knowledge-clock legend { font-weight:600; margin-bottom:4px; }
.knowledge-clock label { display:flex; align-items:center; gap:6px; min-height:36px; cursor:pointer; }
.knowledge-clock input { width:auto; min-height:0; margin:0; }
.weight-evidence h3 { margin:12px 0 6px; }
.weight-evidence table { font-variant-numeric:tabular-nums; }
.weight-evidence caption { text-align:left; padding:8px 0; }
.weight-evidence small { display:block; white-space:nowrap; color:var(--workbench-muted); }
.weight-evidence details { margin:12px 0; }
.weight-evidence summary { cursor:pointer; }
.sources { padding-left:1.2rem; }
.evidence-note { margin:14px 0 0; font-size:.86rem; color:var(--workbench-muted); }
@media(max-width:650px) {
  .weight-evidence .table-scroll { max-width:100%; }
  .weight-evidence table { min-width:min-content; }
  .weight-evidence td,.weight-evidence th { padding:8px 6px; }
  .weight-evidence th { white-space:normal; overflow-wrap:anywhere; }
}
</style>
