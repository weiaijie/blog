<script setup lang="ts">
import {computed} from 'vue';
import {fraction, fundLabel, type PortfolioLookthrough} from '../etfExpansion';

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
    <p class="muted">行业权重同时按组合净值与同分类下已核对的直接股票列示。</p>
    <div class="table-scroll" tabindex="0" role="region" aria-label="组合行业的逐基金贡献">
      <table class="coverage-table">
        <caption>直接股票行业</caption>
        <thead><tr><th scope="col">分类与行业</th><th scope="col">占组合净值</th>
          <th scope="col">占同分类直接股票</th><th scope="col">逐基金贡献</th></tr></thead>
        <tbody><tr v-for="row in industries" :key="row.classification+' '+row.name">
          <th scope="row">{{row.classification}} · {{row.name}}</th>
          <td>{{fraction(row.portfolioFraction)}}</td><td>{{fraction(row.directStockFraction)}}</td>
          <td><span v-for="(value,code) in row.byFund" :key="code" class="fund-part">{{fundLabel(code)}} {{fraction(value)}}</span></td>
        </tr></tbody>
      </table>
    </div>
  </template>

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
</style>
