<script setup lang="ts">
import {computed} from 'vue';
import {fraction, fundLabel, hongKongDisclosureSectors, shanghaiClock, type PortfolioLookthrough} from '../etfExpansion';

const props = defineProps<{coverage:PortfolioLookthrough}>();
const marketNames:Record<string,string> = {CN:'境内', HK:'中国香港', US:'美国'};
const assetNames:Record<string,string> = {
  disclosedDirectSecurities:'已逐只列出的直接证券',
  otherSecuritiesInMainSleeve:'主要资产中未逐只列出的证券',
  otherDirectSecurities:'其他直接证券',
  assetAndDetailValuationDifference:'资产与持仓明细估值差额',
  fundInvestment:'基金转投',
  derivativeFairValue:'衍生品公允价值',
  reverseRepo:'买入返售金融资产',
  moneyMarket:'货币市场工具',
  bankAndSettlement:'银行存款与结算备付金',
  otherAssets:'其他资产',
  lessLiabilities:'负债扣减',
};
const markets = computed(()=>Object.entries(props.coverage.stockMarkets));
const industries = computed(()=>Object.values(props.coverage.industries).sort((a,b)=>
  a.classification.localeCompare(b.classification,'zh-CN') || Number(b.portfolioFraction) - Number(a.portfolioFraction)));
const originalIndustryClassifications = computed(()=>Object.fromEntries(
  industries.value.flatMap(row=>Object.entries(row.fundClassifications ?? {}))
));
const nested = computed(()=>props.coverage.nestedFundDisclosure);
const finePercent = new Intl.NumberFormat('zh-CN',{style:'percent',minimumFractionDigits:6,maximumFractionDigits:6});
const nestedPercent = (value:string|number) => finePercent.format(Number(value));
</script>

<template>
  <div v-if="markets.length" class="table-scroll" tabindex="0" role="region" aria-label="直接股票上市市场">
    <table class="coverage-table">
      <caption>直接股票上市市场</caption>
      <thead><tr><th scope="col">上市地</th><th scope="col">占组合净值</th>
        <th scope="col">其中已逐只列证券</th><th scope="col">其中未逐只列证券</th><th scope="col">逐基金贡献</th>
      </tr></thead>
      <tbody><tr v-for="[market,row] in markets" :key="market">
        <th scope="row">{{marketNames[market] ?? market}}</th>
        <td>{{fraction(row.directFraction)}}</td><td>{{fraction(row.namedFraction)}}</td><td>{{fraction(row.unnamedFraction)}}</td>
        <td><span v-for="(part,code) in row.byFund" :key="code" class="fund-part">{{fundLabel(code)}} {{fraction(part.directFraction)}}</span></td>
      </tr></tbody>
    </table>
  </div>
  <p v-if="markets.length" class="muted">上市地按报告证券市场核对。发行人注册地和收入地域需另行核验。</p>

  <p class="muted">
    已确认重复 {{coverage.repeatedEntities.companies}} 家公司、{{coverage.repeatedEntities.governmentIssues}} 期国债，
    合计占组合净值 {{fraction(coverage.repeatedEntities.knownExposure)}}。
    各项取参与基金的较小贡献，合计 {{fraction(coverage.repeatedEntities.matchedLowerExposure)}}。
    全量重复敞口 {{coverage.repeatedEntities.fullOverlap===null?'未知':fraction(coverage.repeatedEntities.fullOverlap)}}。
  </p>

  <template v-if="industries.length">
    <p class="muted">行业权重按组合净值及该行业组对应的直接股票金额列示。</p>
    <div v-if="Object.keys(originalIndustryClassifications).length" class="muted">
      <p>各基金原披露分类</p>
      <span v-for="(category,code) in originalIndustryClassifications" :key="code" class="fund-part">
        {{fundLabel(code)}} {{category}}
      </span>
    </div>
    <div class="table-scroll" tabindex="0" role="region" aria-label="组合行业的逐基金贡献">
      <table class="coverage-table">
        <caption>直接股票行业</caption>
        <thead><tr><th scope="col">分类与行业</th><th scope="col">占组合净值</th>
          <th scope="col">占对应直接股票</th><th scope="col">逐基金贡献</th></tr></thead>
        <tbody><tr v-for="row in industries" :key="row.classification+' '+row.name">
          <th scope="row">{{row.classification}} · {{row.name}}</th>
          <td>{{fraction(row.portfolioFraction)}}</td><td>{{fraction(row.directStockFraction)}}</td>
          <td><span v-for="(value,code) in row.byFund" :key="code" class="fund-part">{{fundLabel(code)}} {{fraction(value)}}</span></td>
        </tr></tbody>
      </table>
    </div>
  </template>

  <details v-if="nested" class="coverage-assets">
    <summary>当前配比的 03088 转投穿透</summary>
    <p class="muted">
      报告期末 {{nested.periodEnd}}，
      <time :datetime="nested.checkedAt">{{shanghaiClock(nested.checkedAt)}}（北京时间）核验就绪</time>。
      {{fundLabel(nested.parentFund)}} 转投占组合净值 {{nestedPercent(nested.wrapperPortfolioFraction)}}，
      前十家公司贡献 {{nestedPercent(nested.knownCompaniesPortfolioFraction)}}，
      其余 {{nestedPercent(nested.unallocatedCompaniesPortfolioFraction)}} 未分配到公司。
      其中 {{nested.knownCompaniesInMultipleFunds}} 家在组合内至少两只 ETF 的直接持仓中均有披露。
    </p>
    <div class="table-scroll" tabindex="0" role="region" aria-label="当前配比的03088前十家公司">
      <table class="coverage-table">
        <thead><tr><th scope="col">公司</th><th scope="col">各 ETF 直接贡献</th>
          <th scope="col">经 03088 转投</th><th scope="col">已核合计</th></tr></thead>
        <tbody><tr v-for="row in nested.companies" :key="row.id">
          <th scope="row">{{row.name}} {{row.stockCode}}</th>
          <td><span v-for="(value,code) in row.directByFund" :key="code" class="fund-part">{{fundLabel(code)}} {{fraction(value)}}</span></td>
          <td>{{nestedPercent(row.nestedPortfolioFraction)}}</td><td>{{nestedPercent(row.knownCombinedFraction)}}</td>
        </tr></tbody>
      </table>
    </div>
    <ul class="nested-sectors" aria-label="转投行业及现金占组合净值">
      <li v-for="(value,sector) in nested.industriesByPortfolioFraction" :key="sector">
        {{hongKongDisclosureSectors[sector] ?? sector}} {{nestedPercent(value)}}
      </li>
      <li>披露舍入余量 {{nestedPercent(nested.industryUnallocatedPortfolioFraction)}}</li>
    </ul>
    <p class="muted">行业按基金原分类，占组合净值。转投已计入下方净值覆盖，完整持仓未知。</p>
  </details>

  <details class="coverage-assets">
    <summary>组合净值覆盖明细</summary>
    <div class="table-scroll" tabindex="0" role="region" aria-label="组合净值的资产与负债">
      <table class="coverage-table">
        <thead><tr><th scope="col">资产或负债</th><th scope="col">占组合净值</th><th scope="col">逐基金贡献</th></tr></thead>
        <tbody><tr v-for="(row,key) in coverage.assetCoverage" :key="key">
          <th scope="row">{{assetNames[key] ?? key}}</th><td>{{fraction(row.portfolioFraction)}}</td>
          <td><span v-for="(value,code) in row.byFund" :key="code" class="fund-part">{{fundLabel(code)}} {{fraction(value)}}</span></td>
        </tr></tbody>
      </table>
    </div>
  </details>
</template>

<style scoped>
.coverage-table { margin-top:6px; }
.coverage-table caption { padding:0 0 6px; text-align:left; font-weight:650; }
.coverage-table td, .coverage-table th { vertical-align:top; }
.fund-part { display:block; }
.coverage-assets { margin:12px 0; }
.nested-sectors { padding-inline-start:1.25rem; }
</style>
