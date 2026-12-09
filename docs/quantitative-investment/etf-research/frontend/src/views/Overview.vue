<script setup lang="ts">
import {market,loadBase,options} from '../state';
import {computed,ref} from 'vue';
import {money,latestApi} from '../domain';
import Chart from '../components/Chart.vue';
import ForwardMilestones from './ForwardMilestones.vue';
import DailySourceTiming from './DailySourceTiming.vue';
import ResearchChecklist from './ResearchChecklist.vue';
const lines=computed(()=>[{label:'前瞻权益（元）',color:'#237764',points:market.value?.curve.map(([date,value])=>({date,value}))||[]}]);
const error=ref(''),refreshing=ref(false);
async function refresh(){refreshing.value=true;error.value='';try{await loadBase(true);}catch(e){error.value=(e as Error).message;}finally{refreshing.value=false;}}
</script>
<template><div class="page-title"><div><h1>ETF 量化研究</h1><p>使用核验行情回放模型、比较组合，跟踪前瞻模拟账户。</p></div></div>
  <div class="home-actions">
    <RouterLink class="primary-link" to="/research">开始模型回测</RouterLink>
    <RouterLink class="primary-link" to="/compare">比较组合</RouterLink>
    <RouterLink class="primary-link" :to="{path:'/',hash:'#forward-accounts'}">查看模拟账户</RouterLink>
  </div>
  <section id="forward-accounts" class="panel"><div class="section-head"><h2>模拟账户与回测范围</h2><el-button :loading="refreshing" @click="refresh">刷新状态</el-button></div><el-alert v-if="error" :title="error" type="error" :closable="false"/>
    <dl v-if="market" class="stats"><div><dt>前瞻账户截止</dt><dd>{{market.asOf}}</dd></div><div><dt>前瞻收盘估值</dt><dd>{{market.sessions}} 个交易日</dd></div><div><dt>月度50/50权益</dt><dd>{{money(market.curve.at(-1)?.[1])}} 元</dd></div><div><dt>历史回测截止</dt><dd>{{market.coverage['510300']?.backtestWindows.at(-1)?.[1]}}</dd></div></dl>
    <p class="muted">此处权益仅展示18户中的月度50/50基准账户。前瞻从2026-11-05开始，不把历史回测接入前瞻收益，样本不足不展示前瞻年化。</p>
    <Chart v-if="market" :lines="lines" :height="250" label="独立前瞻模拟账户权益"/>
  </section>
  <ResearchChecklist/>
  <DailySourceTiming/>
  <ForwardMilestones/>
  <section v-if="options?.evidence" class="panel"><h2>近期数据核验 · {{options.evidence.through}}</h2><p>相对 {{options.evidence.priorThrough}} 版，四只 ETF 新增 {{options.evidence.addedSessions.length}} 个交易日。日期为 {{options.evidence.addedSessions.join('、')}}。</p><p v-if="options.evidence.openingHalts.length">标普 ETF 新增开盘停牌日为 {{options.evidence.openingHalts.join('、')}}，回放保留被拦的开盘单。</p><ul><li v-for="item in options.evidence.unknown" :key="item">{{item}}</li></ul><a :href="latestApi+'/backtest/evidence'" target="_blank" rel="noopener">查看逐份公告、来源哈希与核验明细（JSON）</a></section>
  <section class="panel"><h2>研究证据边界</h2><p>模型长期年化4%～5%是否可行，仍需要一至两年的前瞻观察。历史窗口大量重叠，赚钱次数不能用作未来成功概率。</p><p>截至2026-10-30的原样本两年ADX对照中，746期胜纯债、616期落后；其中321期加回费用仍落后。完整停复牌、部分正式除息参考价、全持仓穿透及真实成交仍有证据缺口。</p><RouterLink to="/reports">查看专题报告</RouterLink></section>
</template>
