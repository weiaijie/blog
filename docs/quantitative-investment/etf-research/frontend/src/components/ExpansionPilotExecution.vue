<script setup lang="ts">
import {computed, onBeforeUnmount, ref, shallowRef, watch} from 'vue';
import {evidenceUrl, expansionAPI, shanghaiClock} from '../etfExpansion';
import {getJson} from '../state';

type Quote = {price:string; shares:number};
type MarketMaker = {maker:string; effectiveDate:string; url:string; availabilityAtSpecificTimesVerified:boolean};
type QuoteSample = {exchangeStamp:string; phase:string; bestBid:Quote; bestAsk:Quote;
  fiveLevelBidShares:number; fiveLevelAskShares:number; sourceUrl?:string; outsideResearchPeriod?:boolean};
type Candidate = {code:string; name:string; pairId:string; historicalStatus:'admitted'|'blocked'|'unreviewed'; windowCounts:Record<'1'|'2',number>;
  dailyTrackingVerified:boolean; independentIntradayVerified:boolean; actualExecutionVerified:boolean;
  barriers:string[]; marketMaker:MarketMaker|null; quoteSample:QuoteSample|null;
  from:string; through:string; dailyVerified:number; officialRegisterRows:number};
type Scope = {observedAt:string; evidenceReadyAt:string; researchThrough:string; pilotSize:number};
type Response = Scope & ({status:'not_yet_available'} | {status:'verified'; strictFullVerified:number; candidates:Candidate[]; reportPath:string});

const props = defineProps<{observedAt?:string}>();
const emit = defineEmits<{compare:[pairId:string]}>();
const endpoint = expansionAPI + '/pilot-execution';
const queryAt = (observedAt:string) => endpoint + '?' + new URLSearchParams({observedAt});
const requestUrl = computed(() => props.observedAt ? queryAt(props.observedAt) : endpoint);
const reportRoot = 'https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/';
const response = shallowRef<Response>();
const agentUrl = computed(() => response.value ? queryAt(response.value.observedAt) : requestUrl.value);
const reportUrl = computed(() => {
  if (response.value?.status !== 'verified') return '';
  const path = response.value.reportPath;
  const parts = path.split('/');
  if (parts[0] !== 'reports' || /[\\:\x00-\x1f]/.test(path) || parts.some(part => !part || part === '.' || part === '..')) return '';
  return reportRoot + parts.map(encodeURIComponent).join('/');
});
const historicalLabels = {admitted:'历史对照已准入',blocked:'历史对照受阻',unreviewed:'历史对照待核验'};
const quantity = new Intl.NumberFormat('zh-CN');
const loading = ref(true);
const error = ref('');
let request:AbortController|undefined;

async function load() {
  request?.abort();
  const controller = new AbortController();
  request = controller;
  loading.value = true;
  error.value = '';
  response.value = undefined;
  try {
    const data = await getJson<Response>(requestUrl.value,controller.signal);
    if (!data?.observedAt || !data.evidenceReadyAt || !data.researchThrough || !Number.isInteger(data.pilotSize) ||
        (data.status !== 'not_yet_available' && (data.status !== 'verified' ||
          !Array.isArray(data.candidates) || data.candidates.length !== data.pilotSize ||
          data.candidates.some(row=>!row.from || !row.through) ||
          !data.reportPath || !Number.isInteger(data.strictFullVerified) || data.strictFullVerified < 0 || data.strictFullVerified > data.pilotSize))) {
      throw Error('首批候选的执行证据格式不完整。');
    }
    if (!controller.signal.aborted) response.value = data;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '首批候选执行证据读取失败。';
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

watch(requestUrl,load,{immediate:true});
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <section class="panel pilot-execution" aria-labelledby="pilot-execution-title">
    <div class="section-head">
      <h2 id="pilot-execution-title">首批候选的盘口与执行证据</h2>
      <div class="pilot-links">
        <a :href="agentUrl" target="_blank" rel="noopener">Agent 首批执行证据 JSON ↗</a>
        <a v-if="reportUrl" :href="reportUrl" target="_blank" rel="noopener">封存证据 JSON ↗</a>
      </div>
    </div>
    <p v-if="loading" role="status" class="muted">正在读取首批候选执行证据…</p>
    <div v-else-if="error" class="actions">
      <p role="alert">{{error}}</p><el-button @click="load()">重试执行证据</el-button>
    </div>
    <template v-else-if="response">
      <p class="muted">首批 {{response.pilotSize}} 只，历史研究截至 {{response.researchThrough}}。</p>
      <p v-if="response.status==='not_yet_available'" role="status">该时点的执行证据尚未就绪。</p>
      <template v-else>
        <p>严格执行证据齐全 <strong>{{response.strictFullVerified}}/{{response.pilotSize}} 只</strong>。</p>
        <p class="muted">盘口样本量为显示挂单份额。委托是否成交还取决于到达时点、撤单与队列。</p>
        <p class="muted">本轮证据核对完成 <time :datetime="response.evidenceReadyAt">{{shanghaiClock(response.evidenceReadyAt)}}</time>（北京时间）。</p>
        <div class="pilot-grid">
          <details v-for="row in response.candidates" :key="row.code">
            <summary>{{row.name}} · {{row.code}} <small>{{historicalLabels[row.historicalStatus]}}</small></summary>
            <dl class="pilot-facts">
              <div><dt>同起点窗口</dt><dd>一年 {{row.windowCounts['1']}} 期 · {{row.windowCounts['2'] ? '两年 '+row.windowCounts['2']+' 期' : '两年尚未到期'}}</dd></div>
              <div><dt>日频跟踪</dt><dd>{{row.dailyTrackingVerified ? '已核验' : '未知'}}</dd></div>
              <div><dt>独立盘中停复牌</dt><dd>{{row.independentIntradayVerified ? '已核验' : '未知'}}</dd></div>
              <div><dt>指定模拟订单可成交份额</dt><dd>{{row.actualExecutionVerified ? '已核验' : '未知'}}</dd></div>
              <div><dt>已核日行情</dt><dd>{{row.dailyVerified}} 个交易日 · <time class="pilot-date" :datetime="row.from">{{row.from}}</time> 至 <time class="pilot-date" :datetime="row.through">{{row.through}}</time></dd></div>
              <div><dt>所查官方登记</dt><dd>{{row.officialRegisterRows}} 条</dd></div>
            </dl>
            <ul v-if="row.barriers.length" class="pilot-barriers" aria-label="仍缺证据">
              <li v-for="barrier in row.barriers" :key="barrier">{{barrier}}</li>
            </ul>
            <p v-if="row.marketMaker" class="muted">主做市公告 {{row.marketMaker.maker}}，自 {{row.marketMaker.effectiveDate}} 起。
              <span v-if="!row.marketMaker.availabilityAtSpecificTimesVerified">指定时点的做市报价可用性未知。</span>
              <a v-if="evidenceUrl(row.marketMaker.url)" :href="evidenceUrl(row.marketMaker.url)" target="_blank" rel="noopener">公告原文 ↗</a>
            </p>
            <template v-if="row.quoteSample">
              <p class="muted">Level-1 五档快照
                <time :datetime="row.quoteSample.exchangeStamp">{{shanghaiClock(row.quoteSample.exchangeStamp)}}</time>（北京时间）
                · 状态 {{row.quoteSample.phase}}<span v-if="row.quoteSample.phase==='T111'">，连续交易</span>。
                <span v-if="row.quoteSample.outsideResearchPeriod!==false">该样本早于研究区间。</span>
              </p>
              <div class="table-scroll" role="region" tabindex="0" :aria-label="row.code+' 历史盘口快照'">
                <table>
                  <thead><tr><th scope="col">档位</th><th scope="col">价格（元/份）</th><th scope="col">显示挂单（份）</th><th scope="col">五档显示合计（份）</th></tr></thead>
                  <tbody>
                    <tr><th scope="row">买一</th><td>{{row.quoteSample.bestBid.price}}</td>
                      <td>{{quantity.format(row.quoteSample.bestBid.shares)}}</td><td>{{quantity.format(row.quoteSample.fiveLevelBidShares)}}</td></tr>
                    <tr><th scope="row">卖一</th><td>{{row.quoteSample.bestAsk.price}}</td>
                      <td>{{quantity.format(row.quoteSample.bestAsk.shares)}}</td><td>{{quantity.format(row.quoteSample.fiveLevelAskShares)}}</td></tr>
                  </tbody>
                </table>
              </div>
              <p v-if="row.quoteSample.sourceUrl && evidenceUrl(row.quoteSample.sourceUrl)" class="muted">
                <a :href="evidenceUrl(row.quoteSample.sourceUrl)" target="_blank" rel="noopener">盘口样本原件 ↗</a>
              </p>
            </template>
            <p v-else class="muted">已核对的历史盘口样本中无该代码。</p>
            <el-button v-if="row.historicalStatus==='admitted' && row.pairId"
              @click="emit('compare',row.pairId)">查看同起点对照</el-button>
          </details>
        </div>
      </template>
    </template>
  </section>
</template>

<style scoped>
.pilot-links { display:flex; flex-wrap:wrap; gap:4px 14px; }
.pilot-execution p { margin:5px 0; }
.pilot-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); align-items:start; gap:8px; margin-top:10px; }
.pilot-grid details { min-width:0; border:1px solid var(--workbench-border); border-radius:6px; padding:8px 10px; }
.pilot-grid summary { cursor:pointer; font-weight:650; }
.pilot-grid summary small { margin-inline-start:6px; color:var(--workbench-muted); font-weight:400; }
.pilot-facts { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:6px 12px; margin:9px 0; }
.pilot-facts dt { color:var(--workbench-muted); font-size:.83rem; }
.pilot-facts dd { margin:2px 0 0; overflow-wrap:anywhere; }
.pilot-date { white-space:nowrap; }
.pilot-barriers { padding-inline-start:20px; margin:8px 0; }
@media(max-width:760px) { .pilot-grid { grid-template-columns:1fr; } }
</style>
