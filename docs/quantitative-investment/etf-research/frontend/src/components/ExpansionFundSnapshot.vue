<script setup lang="ts">
import {computed} from 'vue';
import {amount, comparableTopTen, evidenceUrl, fraction, fundLabel, shanghaiClock, type Fund, type IndexEvidence} from '../etfExpansion';
import ExpansionHoldingsRestrictions from './ExpansionHoldingsRestrictions.vue';

const props = defineProps<{code:string;fund:Fund;periodEnd:string;index?:IndexEvidence;indexError:string;asOf:string;observedAt?:string}>();
const restrictionFunds = new Set(['510500','512100','510880','511160']);
const knownIndex = computed(() => comparableTopTen(props.fund, props.index, props.periodEnd));
const mainPositions = computed(() => props.fund.positions.filter(row => row.role === 'primary'));
const otherPositions = computed(() => props.fund.positions.filter(row => row.role !== 'primary'));
const requestedAt = computed(() => props.fund.source.requested_at ?? props.fund.source.captured_at_utc);
const industryEntries = computed(() =>
  Object.entries(props.fund.industry_nav_fractions).sort((a,b) => Number(b[1]) - Number(a[1])));
const markets:Record<string,string> = {CN:'境内', HK:'港股', US:'美国', SGE:'上海黄金交易所'};
</script>

<template>
  <section class="panel fund-record" aria-labelledby="fund-record-title">
    <div class="section-head">
      <h2 id="fund-record-title">{{fundLabel(code)}}的实际持仓</h2>
      <a v-if="evidenceUrl(fund.source.url)" :href="evidenceUrl(fund.source.url)" target="_blank" rel="noopener">官方季度报告 ↗</a>
    </div>
    <dl class="stats record-stats">
      <div><dt>报告期末</dt><dd>{{periodEnd}}</dd></div>
      <div><dt>报告披露日</dt><dd>{{fund.source.published_date}}</dd></div>
      <div><dt>已核明细占净值</dt><dd>{{fraction(fund.disclosed_nav_fraction)}}</dd></div>
      <div><dt>未覆盖净值比例</dt><dd>{{fraction(fund.remaining_nav_fraction)}}</dd></div>
    </dl>
    <p class="muted">权重分母为基金资产净值 {{amount(fund.net_assets_cny)}} 元。报告请求发起于
      <time v-if="requestedAt" :datetime="requestedAt">{{shanghaiClock(requestedAt)}}（北京时间）</time>
      <span v-else>时间未知</span>。
      实际收报时间
      <time v-if="fund.source.received_at" :datetime="fund.source.received_at">{{shanghaiClock(fund.source.received_at)}}（北京时间）</time>
      <span v-else>未知</span>。
    </p>
    <div class="table-scroll" tabindex="0" role="region" aria-label="官方披露持仓明细">
      <table>
        <thead><tr><th scope="col">证券名称</th><th scope="col">净值权重</th><th scope="col">证券代码</th>
          <th scope="col">市场</th><th scope="col">公允价值（元）</th><th v-if="fund.kind === 'government_bonds'" scope="col">到期日</th>
        </tr></thead>
        <tbody>
          <tr v-for="row in mainPositions" :key="row.code">
            <th scope="row" class="record-name">{{row.name}}<small v-if="row.government_issue">{{row.government_issue.BOND_FULL}}</small></th>
            <td>{{fraction(row.nav_fraction)}}</td><td>{{row.code}}</td><td>{{markets[row.market] ?? row.market}}</td>
            <td>{{amount(row.fair_value_cny)}}</td>
            <td v-if="fund.kind === 'government_bonds'">{{row.government_issue?.END_DATE ?? '未知'}}
              <small v-if="row.government_issue">期末剩余 {{row.government_issue.residual_days}} 天</small></td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="fund.kind === 'government_bonds'" class="muted">债券报告列出前五行；同一期国债可能以多个交易市场代码披露，组合穿透按发行期归并。</p>
    <p v-if="fund.kind === 'gold'" class="muted">按实际披露的现货合约显示。</p>
    <details v-if="otherPositions.length">
      <summary>另列的积极投资 {{otherPositions.length}} 行 · 占基金净值 {{fraction(fund.disclosure_nav_fraction_by_role.active ?? null)}}</summary>
      <ul class="data-list">
        <li v-for="row in otherPositions" :key="row.code"><span>{{row.name}} · {{row.code}}</span><strong>{{fraction(row.nav_fraction)}}</strong></li>
      </ul>
    </details>
    <ExpansionHoldingsRestrictions v-if="restrictionFunds.has(code)" :code="code" :period-end="periodEnd"
      :as-of="asOf" :observed-at="observedAt" />
    <p v-if="fund.complementary_disclosure.nested_fund" class="muted">
      另披露持有 {{fund.complementary_disclosure.nested_fund.name}}，占净值
      {{fraction(fund.complementary_disclosure.nested_fund.nav_fraction)}}，下层持仓尚未核验。
    </p>
    <details class="evidence-hash">
      <summary>报告文件哈希</summary>
      <p><code>{{fund.source.sha256}}</code></p>
    </details>
  </section>
  <div class="fund-evidence">
    <section class="panel" aria-labelledby="fund-index-title">
      <h2 id="fund-index-title">同期指数前十成分</h2>
      <p v-if="fund.kind !== 'equity'" class="muted">债券和黄金按实际资产披露研究，股票指数前十对照不适用。</p>
      <p v-else-if="indexError" role="alert">{{indexError}}</p>
      <p v-else-if="index?.status === 'wrong_weight_date'" class="muted">
        已取得 {{index.weightDate}} 的官方指数权重。{{periodEnd}} 同期权重待核验。
      </p>
      <p v-else-if="!knownIndex.length" class="muted">本查询日的同期指数前十权重尚无可用核验证据。</p>
      <template v-else>
        <p class="muted">{{index?.index}} · 权重日期 {{index?.weightDate}}。以证券代码逐行对照，指数权重分母为指数总权重。</p>
        <p v-if="index?.sourceScope === 'licensed_index_tables_from_fund_issuers'" class="muted">
          两家基金发行方披露的授权指数表逐项一致。Alphabet 两类股票分别列示。
        </p>
        <div class="table-scroll" tabindex="0" role="region" aria-label="指数成分和基金权重对照">
          <table>
            <thead><tr><th scope="col">指数成分</th><th scope="col">指数权重</th><th scope="col">基金净值权重</th></tr></thead>
            <tbody><tr v-for="row in knownIndex" :key="row.ticker">
              <th scope="row">{{row.ticker}}<small>{{row.name}}</small></th>
              <td>{{fraction(Number(row.weightPercent)/100)}}</td><td>{{fraction(row.fundFraction)}}</td>
            </tr></tbody>
          </table>
        </div>
      </template>
      <ul v-if="index?.sources.length" class="source-links">
        <li v-for="(item,i) in index.sources" :key="item.url">
          <a v-if="evidenceUrl(item.url)" :href="evidenceUrl(item.url)" target="_blank" rel="noopener">指数原始来源 {{i+1}} ↗</a>
          <span class="muted"> · HTTP {{item.status}} · {{shanghaiClock(item.requested_at_utc)}}</span>
        </li>
      </ul>
    </section>
    <section class="panel" aria-labelledby="fund-industry-title">
      <h2 id="fund-industry-title">行业披露</h2>
      <p v-if="!industryEntries.length" class="muted">这份持仓报告没有可展示的股票行业权重。</p>
      <template v-else>
        <p class="muted">{{fund.industry_classification}} · 按各行业公允价值占基金净值列示。</p>
        <ul class="data-list">
          <li v-for="[sector,weight] in industryEntries" :key="sector"><span>{{sector}}</span><strong>{{fraction(weight)}}</strong></li>
        </ul>
      </template>
    </section>
  </div>
</template>

<style scoped>
.record-stats { margin-bottom:12px; }
.record-stats dd { font-size:clamp(1.1rem,2vw,1.4rem); }
small { display:block; font-size:.83rem; color:var(--workbench-muted); }
.fund-record details { margin-top:14px; }
.fund-evidence { display:grid; grid-template-columns:minmax(0,1.2fr) minmax(0,1fr); gap:20px; }
.data-list, .source-links { list-style:none; margin:0; padding:0; }
.data-list li { display:flex; justify-content:space-between; gap:10px; padding:8px 0; border-bottom:1px solid var(--workbench-border); }
.data-list strong { font-variant-numeric:tabular-nums; }
.source-links { margin-top:12px; overflow-wrap:anywhere; }
.source-links li { margin-bottom:8px; }
.evidence-hash code { overflow-wrap:anywhere; }
@media (max-width:760px) {
  .fund-evidence { grid-template-columns:minmax(0,1fr); gap:0; }
  .fund-record table { min-width:520px; }
  .record-name { max-width:120px; white-space:normal; overflow-wrap:anywhere; }
  .fund-evidence td { padding-inline:6px; }
}
</style>
