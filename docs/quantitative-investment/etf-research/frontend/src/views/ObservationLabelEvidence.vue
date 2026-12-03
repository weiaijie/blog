<script lang="ts">
type Allocation = 'stock_bond_50_50' | 'bond_100';
type Fees = 'low' | 'base' | 'high';
type Order = { requested:number; filled:number; reason:string };
type LabelMetrics = {
  terminalReturn:string; maxDrawdown:string; marks?:string[];
  commission:string; slippage:string; endingCash:string; availableCash:string;
  dividendReceivable:string; orders:Record<string,Order>;
};
export type LabelResults = Partial<Record<Allocation,Partial<Record<Fees,LabelMetrics>>>>;
type Receipt = {readyAt:string; archiveSha256:string};
export type LabelEvidence = {
  prices:Record<string,{readyAt:string}>;
  openingReceipts:Receipt[];
  decision?:{archiveSha256:string};
};
</script>

<script setup lang="ts">
import { computed, ref } from 'vue';
import Chart from '../components/Chart.vue';

const props = defineProps<{sessions:string[]; results?:LabelResults|null; evidence?:LabelEvidence}>();
const allocation = ref<Allocation>('stock_bond_50_50');
const fees = ref<Fees>('base');
const allocations: Record<Allocation,string> = {stock_bond_50_50:'股债各半',bond_100:'只持国债'};
const scenarios: Record<Fees,string> = {low:'低费',base:'基准费用',high:'高费'};
const orderReasons: Record<string,string> = {
  filled:'按目标成交',cash_limited:'现金不足',opening_blocked:'开盘受限',
  known_ex_dividend_day:'已核验除息日',conservative_9pct_buffer:'触及 9% 研究缓冲',
  outside_daily_range:'模拟成交价超出日内区间',
};
const result = computed(()=>props.results?.[allocation.value]?.[fees.value]);
const marks = computed(()=>{
  const marks=result.value?.marks;
  if (!marks || marks.length!==props.sessions.length+1 || !marks.every(mark=>Number.isFinite(Number(mark)))) return [];
  return props.sessions.map((date,index)=>({date,value:Number(marks[index+1])}));
});
const lines = computed(()=>[{label:'收盘权益',color:'#237764',points:marks.value}]);
const number = new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const percent = new Intl.NumberFormat('zh-CN',{style:'percent',maximumFractionDigits:3});
const beijing = new Intl.DateTimeFormat('zh-CN',{dateStyle:'short',timeStyle:'medium',timeZone:'Asia/Shanghai'});
const money = (value?:string|number) => value===undefined ? '—' : number.format(Number(value))+' 元';
</script>

<template>
  <details v-if="results" class="label-detail">
    <summary>收盘权益、费用与开盘订单</summary>
    <div class="label-controls">
      <label>配置 <select v-model="allocation">
        <option v-for="(label,key) in allocations" :key="key" :value="key">{{label}}</option>
      </select></label>
      <label>费用 <select v-model="fees">
        <option v-for="(label,key) in scenarios" :key="key" :value="key">{{label}}</option>
      </select></label>
    </div>
    <template v-if="result && marks.length">
      <dl class="label-metrics">
        <div><dt>五日净收益</dt><dd>{{percent.format(Number(result.terminalReturn))}}</dd></div>
        <div><dt>最大收盘回撤</dt><dd>{{percent.format(Number(result.maxDrawdown))}}</dd></div>
        <div><dt>佣金</dt><dd>{{money(result.commission)}}</dd></div>
        <div><dt>滑点</dt><dd>{{money(result.slippage)}}</dd></div>
        <div><dt>期末现金</dt><dd>{{money(result.endingCash)}}</dd></div>
        <div><dt>期末可用现金</dt><dd>{{money(result.availableCash)}}</dd></div>
        <div><dt>期末应收股息</dt><dd>{{money(result.dividendReceivable)}}</dd></div>
      </dl>
      <Chart :lines="lines" :height="210" label="五个交易日收盘权益（元）"/>
      <table class="coverage-table">
        <caption>五日资产标记</caption>
        <thead><tr><th scope="col">时点</th><th scope="col">权益</th></tr></thead>
        <tbody>
          <tr><th scope="row">初始本金</th><td>{{money(result.marks?.[0])}}</td></tr>
          <tr v-for="mark in marks" :key="mark.date"><th scope="row">{{mark.date}}</th><td>{{money(mark.value)}}</td></tr>
        </tbody>
      </table>
      <div class="table-scroll" tabindex="0" aria-label="开盘订单表格">
        <table class="coverage-table">
          <caption>{{sessions[0]}} 开盘订单</caption>
          <thead><tr><th scope="col">ETF</th><th scope="col">目标份数</th><th scope="col">成交份数</th><th scope="col">原因</th></tr></thead>
          <tbody>
            <tr v-for="(order,symbol) in result.orders" :key="symbol">
              <th scope="row">{{symbol}}</th><td>{{order.requested}}</td><td>{{order.filled}}</td>
              <td>{{orderReasons[order.reason] ?? order.reason}}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
    <p v-else>这份归档没有此情景的逐日资产标记。</p>
  </details>
  <details v-if="evidence" class="label-detail">
    <summary>价格和开盘证据</summary>
    <table v-if="Object.keys(evidence.prices).length" class="coverage-table">
      <caption>已核验行情</caption>
      <thead><tr><th scope="col">交易日</th><th scope="col">证据就绪（北京时间）</th></tr></thead>
      <tbody>
        <tr v-for="(proof,day) in evidence.prices" :key="day">
          <th scope="row">{{day}}</th><td>{{beijing.format(new Date(proof.readyAt))}}</td>
        </tr>
      </tbody>
    </table>
    <div v-for="receipt in evidence.openingReceipts" :key="receipt.archiveSha256" class="label-receipt">
      开盘归档 {{beijing.format(new Date(receipt.readyAt))}}
      <code>{{receipt.archiveSha256}}</code>
    </div>
    <div v-if="evidence.decision" class="label-receipt">
      盘前决策归档 <code>{{evidence.decision.archiveSha256}}</code>
    </div>
  </details>
</template>

<style scoped>
.label-detail{margin:12px 0}
.label-detail summary{cursor:pointer;font-weight:600}
.label-controls{display:flex;flex-wrap:wrap;gap:8px 16px;margin:10px 0}
.label-controls select{min-height:34px}
.label-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(108px,1fr));gap:10px}
.label-metrics dt{color:#526b7b;font-size:12px}
.label-metrics dd{margin:4px 0;font-variant-numeric:tabular-nums}
.label-detail caption{text-align:left;font-weight:600;padding:10px 0 6px}
.label-receipt{margin:8px 0}
.label-receipt code{display:block;overflow-wrap:anywhere}
</style>
