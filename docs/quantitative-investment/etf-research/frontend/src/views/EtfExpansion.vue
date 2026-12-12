<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, ref, shallowRef} from 'vue';
import {getJson} from '../state';
import {expansionPhaseLabel, expansionUrl, fundLabel, shanghaiClock, type ExpansionStatus, type Holdings, type IndexCoverage} from '../etfExpansion';
import ExpansionFundSnapshot from '../components/ExpansionFundSnapshot.vue';
import ExpansionIndexWeights from '../components/ExpansionIndexWeights.vue';
import ExpansionHoldingsChanges from '../components/ExpansionHoldingsChanges.vue';
import ExpansionGoldHoldings from '../components/ExpansionGoldHoldings.vue';
import ExpansionDomesticDirect from '../components/ExpansionDomesticDirect.vue';
import ExpansionHongKongDirect from '../components/ExpansionHongKongDirect.vue';
import ExpansionAhDirect from '../components/ExpansionAhDirect.vue';
import ExpansionPortfolio from '../components/ExpansionPortfolio.vue';
import ExpansionComparisons from '../components/ExpansionComparisons.vue';
import ExpansionQualifications from '../components/ExpansionQualifications.vue';
import ExpansionNasdaqScope from '../components/ExpansionNasdaqScope.vue';
import ExpansionCrossBorderTiming from '../components/ExpansionCrossBorderTiming.vue';
import ExpansionCalendarPlan from '../components/ExpansionCalendarPlan.vue';
import ExpansionDayEvidence from '../components/ExpansionDayEvidence.vue';
import ExpansionWeeklyReview from '../components/ExpansionWeeklyReview.vue';
import ExpansionRuntime from '../components/ExpansionRuntime.vue';

const holdings = shallowRef<Holdings>();
const indexCoverage = shallowRef<IndexCoverage>();
const status = shallowRef<ExpansionStatus>();
const custom = shallowRef<Holdings>();
const comparisons = ref<InstanceType<typeof ExpansionComparisons>>();
const section = ref<'fund'|'portfolio'>('fund');
const fundCode = ref('510300');
const chosenDate = ref('');
const activeDate = ref('');
const holdingsError = ref('');
const indexError = ref('');
const statusError = ref('');
const customError = ref('');
const pending = ref(true);
const customPending = ref(false);
const statusRequest = new AbortController();
const refreshingStatus = ref(false);
let evidenceRequest:AbortController|undefined;
let customRequest:AbortController|undefined;

const fund = computed(() => holdings.value?.funds[fundCode.value]);
const fundCount = computed(() => Object.keys(holdings.value?.funds ?? {}).length);
const index = computed(() => Object.values(indexCoverage.value?.indexes ?? {}).find(row => row.etf === fundCode.value));
const latestAttempts = computed(() => Object.entries(status.value?.attemptsByDay ?? {}).reverse().slice(0,3));
const latestSession = computed(() => status.value?.latestScheduledSession);
const closeChecks = computed(() => Object.entries(latestSession.value?.closeChecks ?? {}));
const sourceCounts = computed(() => ({
  ohlc:closeChecks.value.filter(([,row])=>row.threeSourceOhlc).length,
  volume:closeChecks.value.filter(([,row])=>row.volume?.status==='confirmed').length,
  catalog:closeChecks.value.filter(([,row])=>row.catalog?.status==='complete').length,
}));
const priceFollowup = computed(() => latestSession.value?.priceFollowup);
const registerChecks = computed(() => latestSession.value?.registerChecks);
const followupStates:Record<string,string> = {
  matched:'三源一致', missing_sohu:'搜狐缺证', blocked_conflict:'价格冲突，待核',
};
const registerStates:Record<string,string> = {
  rows_agree:'沪市全表与定向结果一致', empty_agreement:'两项查询均无记录', conflict:'全表与定向结果冲突',
};
const attemptStates:Record<string,string> = {
  evidence_collected:'已收证据', failed:'失败', unsealed:'待封存', unsealed_as_of:'此时点待封存', invalid_receipt:'回执完整性异常',
};

function focusHeading(id:string) {
  const heading = document.getElementById(id);
  heading?.focus({preventScroll:true});
  heading?.scrollIntoView({block:'start'});
}

function openComparison(pairId:string) {
  comparisons.value?.selectCase(pairId);
  focusHeading('expansion-comparison-title');
}

async function loadEvidence(asOf = '') {
  evidenceRequest?.abort();
  customRequest?.abort();
  const request = new AbortController();
  evidenceRequest = request;
  pending.value = true;
  customPending.value = false;
  custom.value = undefined;
  customError.value = '';
  holdingsError.value = '';
  indexError.value = '';
  indexCoverage.value = undefined;
  activeDate.value = asOf;
  const [holdingsResult, indexResult] = await Promise.allSettled([
    getJson<Holdings>(expansionUrl('holdings',asOf),request.signal),
    getJson<IndexCoverage>(expansionUrl('index',asOf),request.signal),
  ]);
  if (request.signal.aborted) return;
  if (holdingsResult.status === 'fulfilled') {
    holdings.value = holdingsResult.value;
    chosenDate.value = holdings.value.as_of;
  } else {
    holdings.value = undefined;
    holdingsError.value = (holdingsResult.reason as Error).message;
  }
  if (indexResult.status === 'fulfilled') indexCoverage.value = indexResult.value;
  else indexError.value = (indexResult.reason as Error).message;
  pending.value = false;
}

async function loadStatus() {
  if (refreshingStatus.value) return;
  refreshingStatus.value = true;
  statusError.value = '';
  try {
    status.value = await getJson<ExpansionStatus>(expansionUrl('status'),statusRequest.signal);
  } catch (error) {
    if (!statusRequest.signal.aborted) statusError.value = (error as Error).message;
  } finally {
    if (!statusRequest.signal.aborted) refreshingStatus.value = false;
  }
}

async function loadPortfolio(weights:string) {
  const report = holdings.value;
  if (!report) return;
  customRequest?.abort();
  const request = new AbortController();
  customRequest = request;
  customPending.value = true;
  customError.value = '';
  try {
    const result = await getJson<Holdings>(expansionUrl('holdings',report.as_of,weights),request.signal);
    if (request.signal.aborted) return;
    if (!result.portfolios.requested || result.as_of !== report.as_of) throw Error('组合结果的证据日期不一致。');
    custom.value = result;
  } catch (error) {
    if (!request.signal.aborted) customError.value = (error as Error).message;
  } finally {
    if (!request.signal.aborted) customPending.value = false;
  }
}

onMounted(() => {
  void loadEvidence();
  void loadStatus();
});
onBeforeUnmount(() => {
  evidenceRequest?.abort();
  customRequest?.abort();
  statusRequest.abort();
});
</script>

<template>
  <div class="page-title">
    <div>
      <h1>ETF 扩容与持仓穿透</h1>
      <p>查看每只基金公开披露的持仓，核对同期指数成分，计算多只 ETF 的重复敞口。</p>
    </div>
    <div class="actions">
      <el-button @click="focusHeading('expansion-comparison-title')">看候选回测对照</el-button>
      <el-button @click="focusHeading('expansion-pilot-pairs-title')">看首批候选续接</el-button>
      <el-button @click="focusHeading('expansion-next-pairs-title')">看次批候选续接</el-button>
      <el-button :disabled="!holdings || pending" @click="focusHeading('expansion-index-weights-title')">查指数权重与重叠</el-button>
    </div>
  </div>

  <ExpansionQualifications @compare="openComparison" />

  <ExpansionNasdaqScope />

  <ExpansionCrossBorderTiming />

  <section class="panel" aria-labelledby="expansion-review-title">
    <div class="section-head">
      <h2 id="expansion-review-title">交易日运行验收</h2>
      <div class="agent-links">
        <el-button :loading="refreshingStatus" @click="loadStatus">刷新回执</el-button>
        <a :href="expansionUrl('status',status?.observedAt)" target="_blank" rel="noopener">Agent 运行回执 JSON ↗</a>
      </div>
    </div>
    <ExpansionRuntime v-if="!activeDate" />
    <p v-if="statusError" role="alert">{{statusError}} <el-button @click="loadStatus">重试</el-button></p>
    <p v-else-if="!status" role="status" class="muted">正在核对定时采集回执…</p>
    <template v-else>
      <p>已纳入 <strong>{{status.tradingDaysInWindow}} / {{status.targetTradingDays}}</strong> 个应采交易日 ·
        定时双回执 <strong>{{status.scheduledPairs}}</strong> 日。</p>
      <p class="muted">{{status.firstScheduledDay ? '首个确认的定时交易日为 '+status.firstScheduledDay+'。' : '等待首个交易日的收盘和跨日登记回执齐备。'}}
        交易日历已核验至 {{status.calendarVerifiedThrough}}。</p>
      <ExpansionCalendarPlan v-if="status.calendarPlan" :plan="status.calendarPlan" />
      <section v-if="latestSession" class="latest-session" aria-labelledby="expansion-latest-title">
        <h3 id="expansion-latest-title">{{latestSession.day}} 定时取证</h3>
        <p>收盘 {{expansionPhaseLabel(latestSession.phases.close)}} ·
          跨日登记 {{expansionPhaseLabel(latestSession.phases.register)}}。</p>
        <dl class="phase-clocks" aria-label="定时取证时点">
          <div v-for="phase in ['close','register'] as const" :key="phase" class="phase-clock">
            <dt>{{phase==='close'?'收盘采集':'跨日登记'}}</dt>
            <dd v-if="latestSession.phases[phase].dueAt">
              <span>计划</span>
              <time :datetime="latestSession.phases[phase].dueAt">{{shanghaiClock(latestSession.phases[phase].dueAt)}}（北京时间）</time>
            </dd>
            <dd v-if="latestSession.phases[phase].readyAt">
              <span>实际收报</span>
              <time :datetime="latestSession.phases[phase].readyAt!">{{shanghaiClock(latestSession.phases[phase].readyAt!)}}（北京时间）</time>
            </dd>
            <dd v-if="latestSession.phases[phase].receipt">
              <span>原回执 ID</span><code>{{latestSession.phases[phase].receipt}}</code>
            </dd>
          </div>
        </dl>
        <ExpansionDayEvidence v-if="latestSession.evidence"
          :day="latestSession.day" :observed-at="status.observedAt" :evidence="latestSession.evidence" />
        <template v-if="closeChecks.length">
          <p class="muted">
            定时三源价格 {{sourceCounts.ohlc}} / {{closeChecks.length}} ·
            成交量额 {{sourceCounts.volume}} / {{closeChecks.length}} ·
            公告目录 {{sourceCounts.catalog}} / {{closeChecks.length}}。
          </p>
          <details>
            <summary>逐基金收盘证据</summary>
            <div class="table-scroll" tabindex="0" role="region" aria-label="逐基金收盘证据表">
              <table>
                <thead><tr><th scope="col">基金</th><th scope="col">三源价格</th>
                  <th scope="col">成交量额</th><th scope="col">公告目录</th></tr></thead>
                <tbody><tr v-for="[code,row] in closeChecks" :key="code">
                  <th scope="row">{{fundLabel(code)}}</th>
                  <td>{{row.threeSourceOhlc ? '一致' : '待核 ('+row.receivedSources.length+' / 3)'}}</td>
                  <td>{{row.volume?.status==='confirmed' ? '已核验' : '待核验'}}</td>
                  <td>{{row.catalog?.status==='complete' ? '已核验 · '+row.catalog.count+' 条' : '待核验'}}</td>
                </tr></tbody>
              </table>
            </div>
          </details>
        </template>
        <details v-if="priceFollowup">
          <summary>补证后，三源价格 {{priceFollowup.reconciledAgreement}} / {{priceFollowup.funds}}</summary>
          <p class="muted">复算时间 {{shanghaiClock(priceFollowup.verifiedAt)}}。定时采集时核验 {{priceFollowup.scheduledAgreement}} 只，
            回测准入另需核对公告和停复牌。</p>
          <ul class="attempts">
            <li v-for="(check, code) in priceFollowup.fundChecks" :key="code">
              {{fundLabel(code)}} · {{followupStates[check.state] ?? '待核验'}}
            </li>
          </ul>
          <a :href="priceFollowup.reportUrl" target="_blank" rel="noopener">补证原件与复算报告 ↗</a>
        </details>
        <details v-if="registerChecks">
          <summary>跨日停复牌登记明细</summary>
          <ul class="attempts">
            <li v-for="(check, code) in registerChecks.targetedFundChecks" :key="code">
              {{fundLabel(code)}} · {{registerStates[check.state] ?? '待核验'}}
              <span v-if="check.targetedRowsOnDay !== undefined"> · 当日定向查询 {{check.targetedRowsOnDay}} 条</span>
            </li>
          </ul>
          <p v-if="registerChecks.szseRegisterState === 'unknown'" class="muted">深市基金逐日登记覆盖仍未知。</p>
        </details>
      </section>
      <section class="weekly-reviews" aria-labelledby="expansion-weekly-title">
        <h3 id="expansion-weekly-title">每 5 个交易日复盘</h3>
        <p v-if="!status.weeklyPeriods.length" class="muted">预告 · 首个验收交易日确认后开始第 1 期。</p>
        <ExpansionWeeklyReview v-for="period in status.weeklyPeriods"
          :key="period.review+':'+(period.reviewStatus?.reportSha256 ?? '')"
          :period="period" :observed-at="status.observedAt" :session-ledger="status.sessionLedger ?? []" />
      </section>
      <details v-if="status.sessionLedger?.length">
        <summary>查看应运行交易日</summary>
        <div class="table-scroll" tabindex="0" role="region" aria-label="应运行交易日的收盘与登记">
          <table>
            <thead><tr><th scope="col">交易日</th><th scope="col">收盘采集</th><th scope="col">跨日登记</th></tr></thead>
            <tbody><tr v-for="row in status.sessionLedger" :key="row.day">
              <th scope="row">{{row.day}}</th>
              <td v-for="phase in ['close','register'] as const" :key="phase">{{expansionPhaseLabel(row.phases[phase])}}</td>
            </tr></tbody>
          </table>
        </div>
      </details>
      <details v-if="latestAttempts.length">
        <summary>最近三天的取证记录</summary>
        <ul class="attempts">
          <li v-for="[day, attempts] in latestAttempts" :key="day">
            <strong>{{day}}</strong>
            <p v-for="attempt in attempts" :key="attempt.id">
              {{attempt.phase==='register'?'跨日登记':'收盘采集'}} · {{attempt.scheduled?'已核定时':'未证明定时'}}
              · {{attemptStates[attempt.state] ?? '待核验'}} · {{shanghaiClock(attempt.finishedAt ?? attempt.startedAt)}}
            </p>
          </li>
        </ul>
      </details>
    </template>
  </section>

  <section class="panel evidence-filter" aria-labelledby="expansion-evidence-title">
    <div class="section-head">
      <h2 id="expansion-evidence-title">持仓证据</h2>
      <div class="agent-links">
        <a :href="expansionUrl('holdings',activeDate)" target="_blank" rel="noopener">Agent 持仓 JSON ↗</a>
        <a :href="expansionUrl('index',activeDate)" target="_blank" rel="noopener">Agent 指数 JSON ↗</a>
      </div>
    </div>
    <p>三季度 12 只 ETF 的净值已对账。查阅前列持仓、未逐只披露证券、现金、转投和负债。
      <a href="https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/reports/2026-12-11-etf-holdings-nav-coverage/README.md" target="_blank" rel="noopener">持仓覆盖报告 ↗</a>
      · <a :href="expansionUrl('holdings-coverage')" target="_blank" rel="noopener">Agent 覆盖 JSON ↗</a>
    </p>
    <form class="controls" @submit.prevent="loadEvidence(chosenDate)">
      <label>历史查询日 <input v-model="chosenDate" type="date" required></label>
      <el-button native-type="submit" :loading="pending">查询当天可见证据</el-button>
      <el-button v-if="activeDate" native-type="button" @click="loadEvidence()">返回当前证据</el-button>
    </form>
    <p v-if="holdings && !pending" class="muted">查询日 {{holdings.as_of}}。本期基金持仓从 {{holdings.earliest_as_of}} 起可用于日期级查询。
      <span v-if="indexCoverage">同期股票指数前十已核 {{indexCoverage.verifiedIndexes}} / {{indexCoverage.requestedIndexes}} 个。</span>
    </p>
  </section>
  <ExpansionIndexWeights v-if="holdings && !pending" :holdings="holdings" :server-observed-at="status?.observedAt" />
  <p v-if="pending" role="status" class="muted">正在载入持仓及指数证据…</p>
  <div v-else-if="holdingsError" role="alert">
    <p>{{holdingsError}}</p><el-button @click="loadEvidence(activeDate)">重新加载</el-button>
  </div>
  <p v-else-if="holdings && !fundCount" role="status" class="notice">选定日期尚无可用季度持仓证据。</p>
  <template v-else-if="holdings">
    <div class="selector">
      <div class="actions" role="group" aria-label="选择持仓研究视图">
        <el-button :type="section==='fund'?'primary':'default'" :aria-pressed="section==='fund'" @click="section='fund'">基金持仓</el-button>
        <el-button :type="section==='portfolio'?'primary':'default'" :aria-pressed="section==='portfolio'" @click="section='portfolio'">组合穿透</el-button>
      </div>
      <label v-if="section==='fund'" class="pick-fund">选择 ETF（{{fundCount}} 只）
        <select v-model="fundCode" aria-label="选择 ETF">
          <option v-for="(_,code) in holdings.funds" :key="code" :value="code">{{fundLabel(code)}}</option>
        </select>
      </label>
    </div>
    <div v-show="section==='fund'">
      <ExpansionFundSnapshot v-if="fund" :code="fundCode" :fund="fund"
        :period-end="holdings.period_end" :index="index" :index-error="indexError"
        :as-of="holdings.as_of" :observed-at="holdings.observedAt" />
      <ExpansionGoldHoldings v-if="section==='fund' && fund && fundCode==='518880'"
        :as-of="holdings.as_of" :observed-at="holdings.observedAt" />
      <ExpansionHoldingsChanges v-if="fund" :code="fundCode" />
    </div>
    <div v-show="section==='portfolio'">
      <ExpansionPortfolio :key="holdings.as_of" :report="holdings" :requested="custom"
        :request-error="customError" :busy="customPending" @request="loadPortfolio" />
      <ExpansionHongKongDirect v-if="section==='portfolio'" :as-of="holdings.as_of" />
      <ExpansionDomesticDirect v-if="section==='portfolio'" :as-of="holdings.as_of" />
      <ExpansionAhDirect v-if="section==='portfolio'" :as-of="holdings.as_of" :observed-at="holdings.observedAt" />
      <ExpansionHongKongDirect v-if="section==='portfolio'" :as-of="holdings.as_of" market="us" />
    </div>
  </template>
  <ExpansionComparisons ref="comparisons" />
  <section class="panel" aria-labelledby="expansion-common-windows-title">
    <h2 id="expansion-common-windows-title">各候选在同一起止日的比较</h2>
    <p>一年有 7 组共用 226 个窗口，两年有 6 组共用 171 个窗口。可对照盈利、年化达 4%、最差盈亏、回撤恢复及开盘拦单。</p>
    <a href="https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/reports/2026-12-11-expansion-pair-scope/README.md" target="_blank" rel="noopener">同窗比较报告 ↗</a>
    · <a :href="expansionUrl('common-windows')" target="_blank" rel="noopener">Agent 同窗 JSON ↗</a>
  </section>
</template>

<style scoped>
.selector, .controls, .agent-links { display:flex; align-items:end; flex-wrap:wrap; gap:10px 14px; }
.selector { justify-content:space-between; margin-bottom:14px; }
.selector .actions { margin:0; }
.pick-fund { min-width:220px; }
.controls .el-button { min-height:40px; }
.agent-links { margin-left:auto; }
.attempts { list-style:none; padding:0; }
.attempts li p { margin:0; }
.weekly-reviews { margin-bottom:14px; }
.latest-session h3, .weekly-reviews h3 { margin:14px 0 6px; }
.phase-clocks { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,21rem),1fr)); gap:8px; margin:10px 0 14px; }
.phase-clock { min-width:0; padding:8px 10px; border:1px solid var(--workbench-border); border-radius:6px; }
.phase-clock dt { font-weight:600; }
.phase-clock dd { display:flex; flex-wrap:wrap; gap:3px 8px; margin:4px 0 0; font-size:.84rem; }
.phase-clock dd span { color:var(--workbench-muted); }
.phase-clock code { overflow-wrap:anywhere; }
details { margin-top:10px; }
@media (max-width:570px) {
  .selector { align-items:start; flex-direction:column; }
  .pick-fund { width:100%; }
  .agent-links { margin-left:0; }
}
</style>
