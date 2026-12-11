<script setup lang="ts">
import {computed, ref, shallowRef, watch} from 'vue';
import {getJson} from '../state';
import {
  encodeWeights, expansionUrl, fraction, fundLabel, matchPortfolioLookthrough, sampleNames, shanghaiClock,
  type Holdings, type LookthroughReport, type WeightInput,
} from '../etfExpansion';
import ExpansionPortfolioCoverage from './ExpansionPortfolioCoverage.vue';
import ExpansionGovernmentBonds from './ExpansionGovernmentBonds.vue';

type Draft = WeightInput & {id:number};
const props = defineProps<{report:Holdings; requested?:Holdings; requestError:string; busy:boolean}>();
const emit = defineEmits<{request:[weights:string]}>();
const sample = ref('us_equity');
const filter = ref('all');
const selection = ref('');
const formError = ref('');
const lookthrough = shallowRef<LookthroughReport>();
const lookthroughError = ref('');
const lookthroughLoading = ref(false);
let draftId = 0;

function freshDraft(weights: Record<string,string|number>) {
  return Object.entries(weights).map(([code,value]) => ({
    id:++draftId, code, percent:String(Math.round(Number(value)*1_000_000)/10_000),
  }));
}
const draft = ref<Draft[]>(freshDraft(props.report.portfolios.us_equity?.weights ?? {}));
const samples = computed(() => Object.keys(props.report.portfolios));
const activeSnapshot = computed(() => sample.value === 'requested' ? props.requested : props.report);
const active = computed(() => activeSnapshot.value?.portfolios[sample.value]);
const displayed = computed(() => {
  const value = active.value;
  if (!value) return [];
  const keys = filter.value === 'overlapping' ? value.repeated_across_funds : Object.keys(value.direct_positions);
  return keys.map(key => ({key, ...value.direct_positions[key]!}));
});
const details = computed(() => displayed.value.find(item => item.key === selection.value) ?? displayed.value[0]);
const activeWeights = computed(() => Object.entries(active.value?.weights ?? {})
  .map(([code,weight]) => `${code}:${weight}`).join(','));
const agentLink = computed(() => active.value
  ? expansionUrl('holdings',activeSnapshot.value?.as_of,activeWeights.value) : '');
const lookthroughUrl = computed(() => active.value
  ? expansionUrl('lookthrough',activeSnapshot.value?.as_of,sample.value==='requested' ? activeWeights.value : '') : '');
const lookthroughAgentLink = computed(() => active.value
  ? expansionUrl('lookthrough',activeSnapshot.value?.as_of,activeWeights.value,lookthrough.value?.observedAt) : '');
const coverage = computed(() => matchPortfolioLookthrough(lookthrough.value,activeSnapshot.value,sample.value));
const repeatedDetail = computed(() => coverage.value?.repeatedEntities.items?.find(item=>item.id===details.value?.key));
const marketNames:Record<string,string> = {CN:'境内', HK:'港股', US:'美国', SGE:'上海黄金交易所'};
const sectorTotal = (values:Record<string,string|number>) => Object.values(values).reduce<number>((sum,value)=>sum+Number(value),0);

watch(() => props.requested, value => {
  if (value?.portfolios.requested) sample.value = 'requested';
});
watch(active, value => {
  selection.value = '';
  filter.value = value?.repeated_across_funds.length ? 'overlapping' : 'all';
}, {immediate:true});

watch(lookthroughUrl, async (url,_,onCleanup) => {
  lookthrough.value = undefined;
  lookthroughError.value = '';
  lookthroughLoading.value = Boolean(url);
  if (!url) return;
  const request = new AbortController();
  onCleanup(()=>request.abort());
  try {
    const data = await getJson<LookthroughReport>(url,request.signal);
    if (!request.signal.aborted) lookthrough.value = data;
  } catch (error) {
    if (!request.signal.aborted) lookthroughError.value = (error as Error).message;
  } finally {
    if (!request.signal.aborted) lookthroughLoading.value = false;
  }
},{immediate:true});

function addDraft() {
  draft.value.push({id:++draftId,code:'',percent:''});
}
function useSample() {
  if (active.value) draft.value = freshDraft(active.value.weights);
  formError.value = '';
}
function computePortfolio() {
  formError.value = '';
  try { emit('request', encodeWeights(draft.value,Object.keys(props.report.funds))); }
  catch (error) { formError.value = (error as Error).message; }
}
</script>

<template>
  <section class="panel" aria-labelledby="expansion-portfolio-title">
    <div class="section-head">
      <h2 id="expansion-portfolio-title">组合穿透</h2>
      <a v-if="agentLink" :href="agentLink" target="_blank" rel="noopener">Agent 当前组合 JSON ↗</a>
    </div>
    <label class="portfolio-picker">选择组合
      <select v-model="sample">
        <option v-for="key in samples" :key="key" :value="key">{{sampleNames[key] ?? key}}</option>
        <option v-if="requested?.portfolios.requested" value="requested">自定义配比</option>
      </select>
    </label>
    <template v-if="active">
      <p class="muted">按各只基金的目标权重乘以已披露持仓的净值权重。合计显示组合中已查到的部分。</p>
      <dl class="stats coverage">
        <div><dt>已披露部分占组合</dt><dd>{{fraction(active.known_portfolio_fraction)}}</dd></div>
        <div><dt>未覆盖组合比例</dt><dd>{{fraction(active.remaining_portfolio_fraction)}}</dd></div>
        <div><dt>跨基金重复</dt><dd>{{active.repeated_across_funds.length}} 项</dd></div>
      </dl>
      <details>
        <summary>各只 ETF 的权重与披露覆盖</summary>
        <ul class="contribution-list">
          <li v-for="(row,code) in active.coverage_by_fund" :key="code">{{fundLabel(code)}} · 组合权重 {{fraction(row.weight)}}
            · 已核明细占组合 {{fraction(row.disclosed_portfolio_fraction)}} · 未覆盖 {{fraction(row.remaining_portfolio_fraction)}}</li>
        </ul>
      </details>
      <details>
        <summary>市场与行业敞口</summary>
        <template v-if="coverage">
          <p class="muted">报告期末 {{lookthrough?.periodEnd}}。
            <template v-if="lookthrough?.readyAt">复算就绪
              <time :datetime="lookthrough.readyAt">{{shanghaiClock(lookthrough.readyAt)}}（北京时间）</time>。
            </template>
            <a :href="lookthroughAgentLink" target="_blank" rel="noopener">Agent 当前覆盖 JSON ↗</a>
          </p>
          <ExpansionPortfolioCoverage :coverage="coverage" />
        </template>
        <template v-else>
          <p v-if="lookthroughLoading" class="muted" role="status">正在读取组合净值覆盖…</p>
          <p v-else-if="lookthroughError" class="muted" role="status">组合净值覆盖读取失败。{{lookthroughError}}</p>
          <p v-else-if="lookthrough?.status==='verified'" class="muted">净值覆盖与当前查询日、报告期或配比未对上。</p>
          <p v-else class="muted">截至查询日，尚无已核验的组合净值覆盖。</p>
        <ul class="contribution-list">
          <li v-for="(value,market) in active.disclosed_markets" :key="market">{{marketNames[market] ?? market}} · 已核持仓占组合 {{fraction(value)}}</li>
        </ul>
        <p class="muted">基金披露的行业权重按各自分类体系列示。</p>
        <div class="table-scroll" tabindex="0" role="region" aria-label="组合行业的逐基金贡献">
          <table>
            <thead><tr><th scope="col">分类与行业</th><th scope="col">已披露敞口</th><th scope="col">组成</th></tr></thead>
            <tbody><tr v-for="(contributions,sector) in active.sector_contributions" :key="sector">
              <th scope="row">{{sector}}</th>
              <td>{{fraction(sectorTotal(contributions))}}</td>
              <td><span v-for="(value,code) in contributions" :key="code" class="fund-weight">{{fundLabel(code)}} {{fraction(value)}}</span></td>
            </tr></tbody>
          </table>
        </div>
        </template>
      </details>
      <ExpansionGovernmentBonds v-if="activeSnapshot" :as-of="activeSnapshot.as_of"
        :period-end="activeSnapshot.period_end" :portfolio="sample" :weights="active.weights" />
      <div class="position-block">
        <div class="section-head">
          <h3>按公司或同一期国债查看</h3>
          <div class="actions" role="group" aria-label="筛选持仓敞口">
            <el-button :plain="filter!=='overlapping'" :type="filter==='overlapping'?'primary':'default'"
              :aria-pressed="filter==='overlapping'" @click="filter='overlapping'">重复项</el-button>
            <el-button :plain="filter!=='all'" :type="filter==='all'?'primary':'default'"
              :aria-pressed="filter==='all'" @click="filter='all'">全部已披露项</el-button>
          </div>
        </div>
        <p v-if="!displayed.length" class="muted">在已披露范围内没有跨基金重复项。</p>
        <div v-else class="position-browser">
          <div class="position-choices" tabindex="0" role="region" aria-label="公司与国债敞口列表">
            <button v-for="row in displayed" :key="row.key" type="button" :aria-pressed="details?.key===row.key"
              @click="selection=row.key"><span>{{row.name}}</span><strong>{{fraction(row.portfolio_fraction)}}</strong></button>
          </div>
          <div v-if="details" class="detail-card">
            <h4>{{details.name}}</h4>
            <p>合计占组合 <strong>{{fraction(details.portfolio_fraction)}}</strong></p>
            <p v-if="repeatedDetail">参与基金中较小贡献 <strong>{{fraction(repeatedDetail.matchedLowerFraction)}}</strong></p>
            <ul class="contribution-list" aria-label="逐基金贡献">
              <li v-for="(row,code) in details.funds" :key="code">
                <strong>{{fundLabel(code)}} · {{fraction(row.portfolio_fraction)}}</strong>
                <small>证券代码 {{row.securities.join('、')}}</small>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </template>
  </section>

  <section class="panel" aria-labelledby="expansion-custom-title">
    <div class="section-head">
      <h2 id="expansion-custom-title">自定义配比</h2>
      <el-button @click="useSample">载入当前组合权重</el-button>
    </div>
    <form @submit.prevent="computePortfolio">
      <p class="muted">填入各只 ETF 的百分比，合计为 100%。</p>
      <fieldset v-for="(row,i) in draft" :key="row.id" class="draft-row">
        <legend>基金 {{i+1}}</legend>
        <label>ETF
          <select v-model="row.code">
            <option value="" disabled>请选择</option>
            <option v-for="(_,code) in report.funds" :key="code" :value="code">{{fundLabel(code)}}</option>
          </select>
        </label>
        <label>权重（%）<input v-model.trim="row.percent" type="text" inputmode="decimal" maxlength="8"></label>
        <el-button :aria-label="'移除基金 '+(i+1)" :disabled="draft.length<=1" @click="draft.splice(i,1)">移除</el-button>
      </fieldset>
      <div class="actions">
        <el-button :disabled="draft.length>=Object.keys(report.funds).length" @click="addDraft">添加基金</el-button>
        <el-button :loading="busy" type="primary" native-type="submit">计算组合敞口</el-button>
      </div>
      <p v-if="formError || requestError" role="alert" class="notice">{{formError || requestError}}</p>
      <p v-else-if="requested" class="muted" role="status">已更新上方的自定义组合。</p>
    </form>
  </section>
</template>

<style scoped>
.portfolio-picker { max-width:360px; }
.coverage { grid-template-columns:repeat(3,minmax(0,1fr)); }
.position-block { margin-top:16px; }
.position-block h3 { margin:0; }
.position-browser { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:16px; }
.position-choices { max-height:380px; overflow:auto; padding:4px; border:1px solid var(--workbench-border); border-radius:6px; }
.position-choices button { display:flex; gap:12px; align-items:center; justify-content:space-between; min-height:44px; width:100%; background:white; border:0; border-radius:4px; padding:5px 10px; text-align:left; color:inherit; }
.position-choices button[aria-pressed="true"] { background:#e6eff4; color:#17445b; }
.position-choices strong { white-space:nowrap; font-variant-numeric:tabular-nums; }
.detail-card { border:1px solid var(--workbench-border); border-radius:6px; background:var(--workbench-background); padding:14px; }
.detail-card h4, .detail-card p { margin:0 0 8px; }
.detail-card small { display:block; margin-top:3px; color:var(--workbench-muted); }
.contribution-list { list-style:none; padding:0; margin:8px 0; line-height:1.65; }
.contribution-list li, .fund-weight { display:block; padding:4px 0; }
details { margin-block:10px; }
.draft-row { display:grid; grid-template-columns:minmax(0,2fr) minmax(0,1fr) auto; gap:12px; align-items:end; border:1px solid var(--workbench-border); border-radius:6px; margin:0 0 10px; padding:9px 12px 12px; max-width:620px; min-inline-size:0; }
.draft-row>button { min-height:40px; }
@media(max-width:570px) {
  .coverage { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .position-browser { grid-template-columns:minmax(0,1fr); }
  .position-choices { max-height:225px; }
  .draft-row { gap:6px; padding-inline:7px; }
  .draft-row>button { padding-inline:7px; }
}
</style>
