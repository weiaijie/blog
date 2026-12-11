<script setup lang="ts">
import {computed,defineAsyncComponent,onBeforeUnmount,ref,shallowRef,watch} from 'vue';
import {expansionAPI,fraction} from '../etfExpansion';
import {money} from '../domain';
import {matchesWorstWindow,type Comparison,type Horizon,type WorstWindow} from '../expansionComparison';
import {getJson} from '../state';
import type {Line} from './Chart.vue';

type Scope = 'post'|'pre';
type Opening = {blockedOrders:number; windows:number; distinctSessions:number};
type ScopeReport = {
  globalHistory:'blocked';
  firstSession:string;
  lastSession:string;
  sessionCount:number;
  sources:{label:string; path:string}[];
} & ({
  admission:'qualified_scope';
  comparison:Comparison;
  opening?:Opening;
  openingByYears?:Record<Horizon,Opening>;
} | {admission:'waiting_evidence'; comparison:null; reason:string});

const Chart=defineAsyncComponent(()=>import('./Chart.vue'));
const scope=ref<Scope>('post');
const horizon=ref<Horizon>(1);
const endpoint=computed(()=>expansionAPI+(scope.value==='pre'?'/nasdaq-pre-gap':'/nasdaq-scope'));
const detailEndpoint=computed(()=>scope.value==='pre'
  ? expansionAPI+'/nasdaq-pre-gap-worst?'+new URLSearchParams({years:String(horizon.value)})
  : expansionAPI+'/nasdaq-scope-worst');
const report=shallowRef<ScopeReport>();
const detail=shallowRef<WorstWindow>();
const loading=ref(true);
const loadingDetail=ref(false);
const error=ref('');
const detailError=ref('');
let summaryRequest:AbortController|undefined;
let detailRequest:AbortController|undefined;

const periods=computed(()=>report.value?.comparison?.periods);
const candidate=computed(()=>periods.value?.candidate[horizon.value]);
const reference=computed(()=>periods.value?.reference[horizon.value]);
const horizonLabel=computed(()=>horizon.value===1?'一年':'两年');
const opening=computed(()=>{
  const result=report.value;
  if(result?.admission!=='qualified_scope') return;
  return result.openingByYears?.[horizon.value]??(horizon.value===1?result.opening:undefined);
});
const plot=computed<Line[]>(()=>{
  if(!detail.value) return [];
  const {candidate,reference}=detail.value.lines;
  return [
    {label:'纳指股债权益',color:'#236076',points:candidate.map(row=>({date:row.date,value:Number(row.equity)}))},
    {label:'标普股债权益',color:'#916110',points:reference.map(row=>({date:row.date,value:Number(row.equity)}))},
    {label:'纳指股债回撤',color:'#236076',pane:1,points:candidate.map(row=>({date:row.date,value:Number(row.drawdown)*100}))},
    {label:'标普股债回撤',color:'#916110',pane:1,points:reference.map(row=>({date:row.date,value:Number(row.drawdown)*100}))},
  ];
});
const blocked=computed(()=>{
  const replay=detail.value;
  if(!replay) return [];
  return [
    ...replay.orders.candidate.filter(order=>order.reason==='opening_halt').map(order=>({group:'纳指股债',...order})),
    ...replay.orders.reference.filter(order=>order.reason==='opening_halt').map(order=>({group:'标普股债',...order})),
  ].sort((a,b)=>a.day.localeCompare(b.day));
});

function sourceUrl(path:string){
  const parts=path.split('/');
  if(/[\\:\x00-\x1f]/.test(path)||parts.some(part=>!part||part==='.'||part==='..')) return '';
  return 'https://github.com/weiaijie/blog/blob/redesign-pc/docs/quantitative-investment/etf-research/'
    +parts.map(encodeURIComponent).join('/');
}

async function load(){
  summaryRequest?.abort();
  const controller=new AbortController();
  summaryRequest=controller;
  error.value='';
  loading.value=true;
  try{
    const result=await getJson<ScopeReport>(endpoint.value,controller.signal);
    if(controller.signal.aborted) return;
    const qualified=result.admission==='qualified_scope'&&result.comparison;
    const pending=scope.value==='pre'&&result.admission==='waiting_evidence'&&result.comparison===null;
    if(result.globalHistory!=='blocked'||(!qualified&&!pending)){
      throw Error('纳指限定区间的准入范围与预期不符。');
    }
    report.value=result;
  }catch(reason){
    if(!controller.signal.aborted) error.value=(reason as Error).message;
  }finally{
    if(!controller.signal.aborted) loading.value=false;
  }
}
function clearDetail(){
  detailRequest?.abort();
  detail.value=undefined;
  detailError.value='';
  loadingDetail.value=false;
}
async function loadDetail(){
  const current=report.value?.comparison;
  const years=horizon.value;
  if(!current?.periods.candidate[years].count) return;
  detailRequest?.abort();
  const controller=new AbortController();
  detailRequest=controller;
  detailError.value='';
  loadingDetail.value=true;
  try{
    const result=await getJson<WorstWindow>(detailEndpoint.value,controller.signal);
    if(controller.signal.aborted) return;
    if(!matchesWorstWindow(result,current,years)){
      throw Error('最差一期的起止日或交易日历与限定区间报告未对上。');
    }
    detail.value=result;
  }catch(reason){
    if(!controller.signal.aborted) detailError.value=(reason as Error).message;
  }finally{
    if(!controller.signal.aborted) loadingDetail.value=false;
  }
}
watch(scope,()=>{
  report.value=undefined;
  horizon.value=1;
  clearDetail();
  void load();
},{immediate:true});
watch(horizon,clearDetail);
onBeforeUnmount(()=>{
  summaryRequest?.abort();
  detailRequest?.abort();
});
</script>

<template>
  <section class="panel" aria-labelledby="expansion-nasdaq-scope-title">
    <div class="section-head">
      <h2 id="expansion-nasdaq-scope-title">纳指 ETF 限定区间回测</h2>
      <a v-if="report" :href="endpoint" target="_blank" rel="noopener">Agent 限定区间 JSON ↗</a>
    </div>
    <div class="actions">
      <label>研究区间
        <select v-model="scope">
          <option value="post">缺口后 · 2025-04-08 至 2026-12-10</option>
          <option value="pre">缺口前 · 2023-01-03 至 2025-04-03</option>
        </select>
      </label>
      <label v-if="periods">持有期限
        <select v-model="horizon">
          <option :value="1">一年</option>
          <option :value="2">两年</option>
        </select>
      </label>
    </div>
    <p v-if="loading" class="muted" role="status">正在读取限定区间回测…</p>
    <div v-else-if="error" class="actions">
      <p role="alert">{{error}}</p>
      <el-button @click="load">重新读取</el-button>
    </div>
    <template v-else-if="report">
      <p class="scope-gates">
        <strong>全历史仍受阻</strong> · 2025-04-07 成交额存在 0.40 元差异，官方精确金额未核实。
        <template v-if="periods?.candidate[2].count===0">
          <strong>两年样本不足</strong> · {{periods.candidate[2].count}} 个到期窗口。
        </template>
      </p>
      <p class="muted">{{report.firstSession}} 至 {{report.lastSession}}，共 {{report.sessionCount}} 个交易日。</p>
      <div v-if="report.admission==='waiting_evidence'" class="actions">
        <p role="status"><strong>缺口前待核验</strong> · {{report.reason}}</p>
        <el-button @click="load">刷新缺口前证据</el-button>
      </div>
      <p v-else-if="!candidate?.count || !reference?.count" class="muted">当前持有期限暂无到期窗口。</p>
      <template v-else>
      <p class="muted">从人民币 10 万元开始，股债各半，按月再平衡，使用基准交易费用。</p>
      <table class="scope-table" :aria-label="'纳指与标普'+horizonLabel+'同起点对照'">
        <thead><tr><th scope="col">满{{horizonLabel}}</th><th scope="col">纳指＋国债</th><th scope="col">标普＋国债</th></tr></thead>
        <tbody>
          <tr><th scope="row">到期窗口</th><td>{{candidate.count}}</td><td>{{reference.count}}</td></tr>
          <tr><th scope="row">赚钱次数</th><td>{{candidate.profitable}}</td><td>{{reference.profitable}}</td></tr>
          <tr><th scope="row">年化达 4% 次数</th><td>{{candidate.reached}}</td><td>{{reference.reached}}</td></tr>
          <tr><th scope="row">最差净盈亏</th><td>{{money(candidate.worstPnl)}} 元</td><td>{{money(reference.worstPnl)}} 元</td></tr>
          <tr><th scope="row">最大收盘回撤</th><td>{{fraction(candidate.maximumDrawdown??null)}}</td><td>{{fraction(reference.maximumDrawdown??null)}}</td></tr>
          <tr><th scope="row">最深回撤恢复</th>
            <td>{{candidate.drawdownWindow ? candidate.drawdownWindow.recovery??'期末未恢复' : '未知'}}</td>
            <td>{{reference.drawdownWindow ? reference.drawdownWindow.recovery??'期末未恢复' : '未知'}}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="opening">纳指组合在 {{opening.windows}} 个满期窗口模拟拦单 {{opening.blockedOrders}} 笔，涉及 {{opening.distinctSessions}} 个开盘停牌日。</p>
      <div class="actions">
        <el-button :loading="loadingDetail" @click="loadDetail">回放纳指净盈亏最差一期</el-button>
        <a :href="detailEndpoint" target="_blank" rel="noopener">Agent 最差一期 JSON ↗</a>
      </div>
      <p v-if="detailError" role="alert">{{detailError}}</p>
      <div v-if="detail" class="scope-replay">
        <h3>纳指净盈亏最差一期的同窗回放</h3>
        <p>{{detail.start}} 至 {{detail.end}}。</p>
        <Chart :lines="plot" :height="360" label="纳指与标普股债同窗权益和回撤"/>
        <h4>该期模拟开盘停牌拦单</h4>
        <p v-if="!blocked.length" class="muted">该期两组均无开盘停牌拦单。</p>
        <div v-else class="table-scroll" tabindex="0" role="region" aria-label="该期停牌拦单明细">
          <table class="scope-orders">
            <thead><tr><th scope="col">日期</th><th scope="col">组合和 ETF</th><th scope="col">申请 / 成交（份）</th></tr></thead>
            <tbody>
              <tr v-for="(order,index) in blocked" :key="index">
                <th scope="row">{{order.day}}</th><td>{{order.group}} · {{order.symbol}}</td><td>{{order.requested}} / {{order.filled}}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      </template>
      <ul v-if="report.sources.length" class="scope-sources" aria-label="限定区间的原始证据">
        <template v-for="source in report.sources" :key="source.path">
          <li v-if="sourceUrl(source.path)">
            <a :href="sourceUrl(source.path)" target="_blank" rel="noopener">{{source.label}} ↗</a>
          </li>
        </template>
      </ul>
    </template>
  </section>
</template>

<style scoped>
.scope-gates { background:#f8f2e9; border-radius:6px; padding:8px 12px; }
.scope-gates strong { color:#72431b; }
.scope-table { white-space:normal; }
.scope-table th, .scope-table td { padding:6px 8px; }
.scope-orders th, .scope-orders td { padding:6px 8px; }
.scope-replay { margin-top:12px; }
.scope-sources { display:flex; flex-wrap:wrap; gap:6px 12px; padding:0; list-style:none; overflow-wrap:anywhere; }
@media(max-width:440px){ .scope-table th, .scope-table td { padding:5px; font-size:.83rem; } }
</style>
