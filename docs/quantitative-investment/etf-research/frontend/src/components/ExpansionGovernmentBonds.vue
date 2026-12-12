<script setup lang="ts">
import {computed,ref,shallowRef,watch} from 'vue';
import {type Decimal as Numeric} from '../domain';
import {expansionAPI,fraction,fundLabel,shanghaiClock} from '../etfExpansion';
import {getJson} from '../state';

type BondSource = {label:string; path:string};
type IssueContribution = {
  portfolioFraction:Numeric;
  positions:{code:string; portfolioFraction:Numeric}[];
};
type BondIssue = {
  id:string;
  name:string;
  maturity:string;
  residualDays:number;
  isin:string|null;
  exchangeCode:string;
  interbankCode:string;
  portfolioFraction:Numeric;
  byFund:Record<string,IssueContribution>;
  interbankValuation?:{yieldPct:Numeric; modifiedDurationYears:Numeric}|null;
};
type FundBonds = {
  governmentFundNavFraction:Numeric;
  namedFundNavFraction:Numeric;
  namedGovernmentCoverage:Numeric|null;
  weightedRemainingYears:Numeric|null;
  coveredModifiedDurationYears?:Numeric|null;
  durationCoveredFundNavFraction?:Numeric|null;
};
type PortfolioBonds = {
  weights:Record<string,Numeric>;
  governmentPortfolioFraction:Numeric;
  namedPortfolioFraction:Numeric;
  unknownGovernmentPortfolioFraction:Numeric;
  namedGovernmentCoverage:Numeric|null;
  weightedRemainingYears:Numeric|null;
  actualDurationYears:Numeric|null;
  durationCoveredPortfolioFraction?:Numeric|null;
  coveredModifiedDurationYears?:Numeric|null;
  parallel1bpLossCnyPer100k?:Numeric|null;
  issues:BondIssue[];
  funds:Record<string,FundBonds>;
  sources:BondSource[];
};
type BondReport = {
  status:'verified'|'not_yet_available';
  periodEnd:string;
  asOf:string;
  observedAt:string|null;
  readyAt:string|null;
  portfolios:Record<string,PortfolioBonds>;
};


type PeriodIssue = Pick<BondIssue,'id'|'name'|'exchangeCode'|'interbankCode'|'portfolioFraction'> & {
  byMarket:Record<string,Numeric>;
  byFund:Record<string,{
    portfolioFraction:Numeric;
    positions:{code:string; market:string; portfolioFraction:Numeric; fairValueCny:Numeric; fundNavFraction:Numeric}[];
  }>;
};
type BondPeriod = {
  periodEnd:string;
  governmentPortfolioFraction:Numeric;
  namedPortfolioFraction:Numeric;
  unnamedGovernmentPortfolioFraction:Numeric;
  namedGovernmentCoverage:Numeric;
  namedIssueCount:number;
  securityRows:number;
  repeatedAcrossFundCount:number;
  funds:Record<string,Pick<FundBonds,'governmentFundNavFraction'|'namedFundNavFraction'|'namedGovernmentCoverage'> & {
    fundNavCny:Numeric; governmentFairValueCny:Numeric;
    source:{url:string; publishedDate?:string; published_date?:string; categoryPdfPage:number};
  }>;
  issues:PeriodIssue[];
};
type PeriodReport = {
  asOf:string; observedAt:string; checkedAt:string;
} & ({status:'verified'; weights:Record<string,Numeric>; periods:BondPeriod[]} | {status:'not_yet_available'});

const props=defineProps<{
  asOf:string;
  periodEnd:string;
  portfolio:string;
  weights:Record<string,Numeric>;
}>();
const report=shallowRef<BondReport>();
const loading=ref(false);
const error=ref('');

const weightsText=computed(()=>Object.entries(props.weights).map(([code,weight])=>code+':'+weight).join(','));
const requestUrl=computed(()=>endpoint(props.portfolio==='requested'?weightsText.value:''));
const agentUrl=computed(()=>endpoint(weightsText.value,report.value?.observedAt));
const selected=computed(()=>{
  const result=report.value;
  if(result?.status!=='verified'||result.periodEnd!==props.periodEnd||result.asOf!==props.asOf) return;
  const value=result.portfolios[props.portfolio];
  const expected=Object.entries(props.weights);
  if(!value||Object.keys(value.weights).length!==expected.length) return;
  if(expected.every(([code,weight])=>Number(value.weights[code])===Number(weight))) return value;
});
const maturityFormat=new Intl.NumberFormat('zh-CN',{maximumFractionDigits:2,minimumFractionDigits:2});
const years=(value:Numeric|null)=>value===null?'未知':maturityFormat.format(Number(value))+' 年';
const periodsReport=shallowRef<PeriodReport>();
const periodsLoading=ref(false);
const periodsError=ref('');
const periodsUrl=computed(()=>{
  const query=new URLSearchParams({asOf:props.asOf});
  if(periodsReport.value) query.set('observedAt',periodsReport.value.observedAt);
  return expansionAPI+'/government-bonds-periods?'+query;
});
const marketNames:Record<string,string>={SSE:'上交所',CIBM:'银行间'};
const money=(value:Numeric)=>maturityFormat.format(Number(value))+' 元';

function endpoint(weights:string,observedAt?:string|null){
  const query=new URLSearchParams({asOf:props.asOf});
  if(weights) query.set('weights',weights);
  if(observedAt) query.set('observedAt',observedAt);
  return expansionAPI+'/government-bonds?'+query;
}

function sourceUrl(path:string){
  const parts=path.split('/');
  if(/[\\:\x00-\x1f]/.test(path)||parts.some(part=>!part||part==='.'||part==='..')) return '';
  return 'https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/'
    +parts.map(encodeURIComponent).join('/');
}

watch(requestUrl,async (url,_,onCleanup)=>{
  report.value=undefined;
  error.value='';
  loading.value=true;
  const controller=new AbortController();
  onCleanup(()=>controller.abort());
  try{
    const result=await getJson<BondReport>(url,controller.signal);
    if(!controller.signal.aborted) report.value=result;
  }catch(reason){
    if(!controller.signal.aborted) error.value=(reason as Error).message;
  }finally{
    if(!controller.signal.aborted) loading.value=false;
  }
},{immediate:true});

watch(()=>props.asOf,async (asOf,_,onCleanup)=>{
  periodsReport.value=undefined;
  periodsError.value='';
  periodsLoading.value=true;
  const controller=new AbortController();
  onCleanup(()=>controller.abort());
  try{
    const query=new URLSearchParams({asOf});
    const result=await getJson<PeriodReport>(expansionAPI+'/government-bonds-periods?'+query,controller.signal);
    if(!controller.signal.aborted) periodsReport.value=result;
  }catch(reason){
    if(!controller.signal.aborted) periodsError.value=(reason as Error).message;
  }finally{
    if(!controller.signal.aborted) periodsLoading.value=false;
  }
},{immediate:true});
</script>

<template>
  <section class="bond-exposure" aria-labelledby="expansion-government-bonds-title">
    <div class="section-head">
      <h3 id="expansion-government-bonds-title">国债期限与披露覆盖</h3>
      <a v-if="selected" :href="agentUrl" target="_blank" rel="noopener">Agent 国债期限 JSON ↗</a>
    </div>
    <p v-if="loading" class="muted" role="status">正在核对国债期限…</p>
    <p v-else-if="error" class="muted" role="status">国债期限查询失败。{{error}}</p>
    <p v-else-if="!selected" class="muted" role="status">当前组合与查询时点暂无匹配的国债证据。</p>
    <p v-else-if="Number(selected.governmentPortfolioFraction)===0" class="muted">当前组合未配置三只国债 ETF。</p>
    <template v-else>
      <p class="muted">
        报告期末 {{report?.periodEnd}}。期限按具名国债公允价值加权，从期末起按实际天数除以 365.25。
        统计范围为 511010、511160 和 511130 在季报中的国债分类。
      </p>
      <dl class="stats bond-metrics">
        <div><dt>具名国债加权剩余期限</dt><dd>{{years(selected.weightedRemainingYears)}}</dd></div>
        <div><dt>实际久期</dt><dd>{{years(selected.actualDurationYears)}}</dd></div>
        <div><dt>国债占组合净值</dt><dd>{{fraction(selected.governmentPortfolioFraction)}}</dd></div>
        <div><dt>具名国债占组合净值</dt><dd>{{fraction(selected.namedPortfolioFraction)}}</dd></div>
        <div><dt>未逐只披露国债占组合净值</dt><dd>{{fraction(selected.unknownGovernmentPortfolioFraction)}}</dd></div>
        <div><dt>具名持仓占国债市值</dt><dd>{{fraction(selected.namedGovernmentCoverage)}}</dd></div>
      </dl>
      <div v-if="selected.coveredModifiedDurationYears!=null" class="bond-valuation">
        <h4>同日银行间估值口径</h4>
        <dl class="stats bond-metrics">
          <div><dt>估值覆盖占组合净值</dt><dd>{{fraction(selected.durationCoveredPortfolioFraction??null)}}</dd></div>
          <div><dt>已核部分加权修正久期</dt><dd>{{years(selected.coveredModifiedDurationYears)}}</dd></div>
          <div v-if="selected.parallel1bpLossCnyPer100k!=null"><dt>每 10 万元组合，利率上行 1 基点的一阶估计损失</dt><dd>{{maturityFormat.format(Number(selected.parallel1bpLossCnyPer100k))}} 元</dd></div>
        </dl>
        <p class="muted">同一期跨市场持仓使用同一银行间收盘估值。修正久期衡量价格对收益率变化的敏感度。</p>
      </div>
      <details class="bond-details">
        <summary>按基金查看国债期限</summary>
        <ul class="bond-funds">
          <li v-for="(fund,code) in selected.funds" :key="code">
            <strong>{{fundLabel(code)}} · 具名 {{years(fund.weightedRemainingYears)}}</strong>
            <small>国债占基金净值 {{fraction(fund.governmentFundNavFraction)}} · 具名占基金净值 {{fraction(fund.namedFundNavFraction)}}</small>
            <small>具名持仓占该基金国债市值 {{fraction(fund.namedGovernmentCoverage)}}</small>
            <small v-if="fund.coveredModifiedDurationYears!=null">已核部分修正久期 {{years(fund.coveredModifiedDurationYears)}} · 估值覆盖占基金净值 {{fraction(fund.durationCoveredFundNavFraction??null)}}</small>
          </li>
        </ul>
      </details>
      <details v-if="selected.issues.length" class="bond-details">
        <summary>同一期国债明细（{{selected.issues.length}} 期）</summary>
        <ul class="bond-issues">
          <li v-for="issue in selected.issues" :key="issue.id">
            <details>
              <summary><strong>{{issue.name}}</strong> · 占组合 {{fraction(issue.portfolioFraction)}}</summary>
              <p>到期 {{issue.maturity}}，期末剩余 {{issue.residualDays}} 天。</p>
              <dl class="bond-identities">
                <div><dt>上交所</dt><dd>{{issue.exchangeCode}}</dd></div>
                <div><dt>银行间</dt><dd>{{issue.interbankCode}}</dd></div>
                <div><dt>ISIN</dt><dd>{{issue.isin??'未知'}}</dd></div>
              </dl>
              <p v-if="issue.interbankValuation" class="muted">银行间估值收益率 {{issue.interbankValuation.yieldPct}}%，修正久期 {{years(issue.interbankValuation.modifiedDurationYears)}}。</p>
              <p v-else class="muted">同日银行间估值未知。</p>
              <ul class="bond-fund-contributions">
                <li v-for="(fund,code) in issue.byFund" :key="code">
                  <strong>{{fundLabel(code)}} · 占组合 {{fraction(fund.portfolioFraction)}}</strong>
                  <small v-for="position in fund.positions" :key="position.code">代码 {{position.code}} · 占组合 {{fraction(position.portfolioFraction)}}</small>
                </li>
              </ul>
            </details>
          </li>
        </ul>
      </details>
      <ul v-if="selected.sources.length" class="bond-sources" aria-label="国债核验来源">
        <template v-for="source in selected.sources" :key="source.path">
          <li v-if="sourceUrl(source.path)">
            <a :href="sourceUrl(source.path)" target="_blank" rel="noopener">{{source.label}} ↗</a>
          </li>
        </template>
      </ul>
      <p v-if="report?.observedAt" class="muted">
        证据查询时点 <time :datetime="report.observedAt">{{shanghaiClock(report.observedAt)}}（北京时间）</time>。
      </p>
    </template>
    <section class="bond-periods" aria-labelledby="expansion-bond-periods-title">
      <div class="section-head">
        <h4 id="expansion-bond-periods-title">国债两期覆盖对照</h4>
        <a v-if="periodsReport" :href="periodsUrl" target="_blank" rel="noopener">Agent 两期国债 JSON ↗</a>
      </div>
      <p v-if="periodsLoading" class="muted" role="status">正在读取两期国债证据…</p>
      <p v-else-if="periodsError" class="muted" role="status">两期国债查询失败。{{periodsError}}</p>
      <p v-else-if="periodsReport?.status==='not_yet_available'" class="muted">该查询时点尚无已复核的两期证据。<time :datetime="periodsReport.checkedAt">{{shanghaiClock(periodsReport.checkedAt)}}</time>（北京时间）后可查。</p>
      <template v-else-if="periodsReport?.status==='verified'">
        <p class="muted">此对照采用固定配比。<span v-for="(weight,code) in periodsReport.weights" :key="code" class="bond-weight">{{fundLabel(code)}} {{fraction(weight)}}</span></p>
        <div class="table-scroll" tabindex="0" role="region" aria-label="国债两期覆盖及分母">
          <table>
            <thead><tr><th scope="col">报告期末</th><th scope="col">国债／组合净值</th><th scope="col">具名／组合净值</th><th scope="col">未逐券披露／组合净值</th><th scope="col">具名／国债公允价值</th></tr></thead>
            <tbody><tr v-for="period in periodsReport.periods" :key="period.periodEnd">
              <th scope="row">{{period.periodEnd}}</th><td>{{fraction(period.governmentPortfolioFraction)}}</td>
              <td>{{fraction(period.namedPortfolioFraction)}}</td><td>{{fraction(period.unnamedGovernmentPortfolioFraction)}}</td>
              <td>{{fraction(period.namedGovernmentCoverage)}}</td>
            </tr></tbody>
          </table>
        </div>
        <details v-for="period in periodsReport.periods" :key="period.periodEnd" class="bond-details">
          <summary>{{period.periodEnd}} 基金分母与逐期国债（{{period.namedIssueCount}} 期）</summary>
          <p class="muted">前五明细共 {{period.securityRows}} 行。具名国债中跨 ETF 重复 {{period.repeatedAcrossFundCount}} 期。</p>
          <ul class="bond-funds">
            <li v-for="(fund,code) in period.funds" :key="code">
              <strong>{{fundLabel(code)}} · 具名占国债公允价值 {{fraction(fund.namedGovernmentCoverage)}}</strong>
              <small>基金净值 {{money(fund.fundNavCny)}} · 国债公允价值 {{money(fund.governmentFairValueCny)}}</small>
              <small>国债占基金净值 {{fraction(fund.governmentFundNavFraction)}} · 具名占基金净值 {{fraction(fund.namedFundNavFraction)}}</small>
              <small>披露日 {{fund.source.publishedDate??fund.source.published_date}} · <a :href="fund.source.url+'#page='+fund.source.categoryPdfPage" target="_blank" rel="noopener">分类原件第 {{fund.source.categoryPdfPage}} 页 ↗</a></small>
            </li>
          </ul>
          <ul class="bond-issues">
            <li v-for="issue in period.issues" :key="issue.id">
              <details>
                <summary><strong>{{issue.name}}</strong> · 占组合 {{fraction(issue.portfolioFraction)}}</summary>
                <dl class="bond-identities">
                  <div><dt>上交所代码</dt><dd>{{issue.exchangeCode}}</dd></div>
                  <div><dt>银行间代码</dt><dd>{{issue.interbankCode}}</dd></div>
                  <div v-for="(value,market) in issue.byMarket" :key="market"><dt>{{marketNames[market]??market}}占组合</dt><dd>{{fraction(value)}}</dd></div>
                </dl>
                <ul class="bond-fund-contributions">
                  <li v-for="(fund,code) in issue.byFund" :key="code">
                    <strong>{{fundLabel(code)}} · 占组合 {{fraction(fund.portfolioFraction)}}</strong>
                    <small v-for="position in fund.positions" :key="position.code">{{marketNames[position.market]??position.market}} {{position.code}} · 公允价值 {{money(position.fairValueCny)}} · 占基金净值 {{fraction(position.fundNavFraction)}} · 占组合 {{fraction(position.portfolioFraction)}}</small>
                  </li>
                </ul>
              </details>
            </li>
          </ul>
        </details>
        <p class="muted">未逐券披露国债的发行期和跨基金重复情况仍未知。6 月同日独立逐券估值与整仓实际久期也保持未知。<a :href="sourceUrl('reports/2026-12-12-government-bonds-h1-scope/README.md')" target="_blank" rel="noopener">原报告和离线复算 ↗</a></p>
      </template>
    </section>
  </section>
</template>

<style scoped>
.bond-exposure { margin-top:16px; padding:12px; border:1px solid var(--workbench-border); border-radius:8px; }
.bond-exposure h3 { margin:0; }
.bond-metrics { grid-template-columns:repeat(auto-fit,minmax(min(100%,10rem),1fr)); margin-bottom:10px; }
.bond-metrics dd { font-variant-numeric:tabular-nums; }
.bond-valuation { margin:10px 0; padding-top:8px; border-top:1px solid var(--workbench-border); }
.bond-valuation h4 { margin:0 0 8px; }
.bond-details { margin-top:8px; padding:8px; border:1px solid var(--workbench-border); border-radius:6px; }
.bond-details summary { cursor:pointer; min-height:32px; }
.bond-funds, .bond-issues, .bond-fund-contributions, .bond-sources { margin:0; padding:0; list-style:none; }
.bond-funds li, .bond-issues li { border-top:1px solid var(--workbench-border); padding:6px 0; }
.bond-fund-contributions li { padding:4px 0; }
.bond-funds small, .bond-fund-contributions small { display:block; margin-top:2px; color:var(--workbench-muted); }
.bond-identities { display:flex; flex-wrap:wrap; gap:6px 16px; margin:0 0 8px; }
.bond-identities dd { margin:0; overflow-wrap:anywhere; font-variant-numeric:tabular-nums; }
.bond-sources { display:flex; flex-wrap:wrap; gap:6px 12px; margin-top:10px; overflow-wrap:anywhere; }
.bond-periods { border-top:1px solid var(--workbench-border); margin-top:14px; padding-top:12px; }
.bond-periods h4 { margin:0; }
.bond-weight { display:inline-block; margin-inline:0 10px; }
</style>
