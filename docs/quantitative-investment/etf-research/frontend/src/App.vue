<script setup lang="ts">
import {computed,defineAsyncComponent,ref,watch} from 'vue';
import {useRoute} from 'vue-router';
import {plan,notice,loadBase,applyPlan} from './state';
import {datasets,money,v9Enabled} from './domain';
const PlanEditor=defineAsyncComponent(()=>import('./components/PlanEditor.vue'));
const route=useRoute(),settings=ref(false),error=ref(''),mobileMenu=ref<HTMLDetailsElement>();
const mainLinks=[['/','研究总览'],['/market','行情与数据'],['/research','模型回测'],['/compare','组合比较']];
const moreLinks=[['/etf-expansion','ETF 持仓穿透'],['/stock-research','股票专题'],['/entry-hold','入场与持有'],['/policy','政策与市场研究'],['/catalog','策略中心'],[v9Enabled?'/changes/dec11':'/changes/dec10','数据更新对比'],['/reports','研究报告']];
const usesPlan=computed(()=>route.meta.usesPlan===true);
function isSelected(path:string){
  const section=path.startsWith('/changes/')?'/changes':path;
  return route.path===section||(section!=='/'&&route.path.startsWith(section+'/'));
}
async function init(){error.value='';try{await loadBase();}catch(e){error.value=String((e as Error).message);}}
watch(()=>[usesPlan.value,route.query.plan] as const,([editable,raw])=>{
  if(!editable||typeof raw!=='string')return;
  try{
    applyPlan(JSON.parse(raw));
    notice.value=route.query.worst?'已从链接恢复比较方案。':'已从链接恢复方案，请运行取得结果。';
  }catch(e){error.value=(e as Error).message;}
},{immediate:true});
watch(()=>route.path,()=>{if(mobileMenu.value)mobileMenu.value.open=false;});
watch(()=>route.meta.title,t=>{document.title=String(t||'量化研究')+' · ETF工作台';},{immediate:true});
function skip(){document.getElementById('main')?.focus();}
init();
</script>
<template>
  <a class="skip" href="#main" @click.prevent="skip">跳到主要内容</a>
  <aside class="sidebar"><a class="brand" href="#/">ETF<span>量化研究工作台</span></a>
    <nav class="desktop-nav" aria-label="主要导航"><RouterLink v-for="[path,label] in [...mainLinks,...moreLinks]" :key="path" :to="path!" :class="{selected:isSelected(path!)}">{{label}}</RouterLink></nav>
    <nav class="mobile-nav" aria-label="主要导航">
      <RouterLink v-for="[path,label] in mainLinks" :key="path" :to="path!" :class="{selected:isSelected(path!)}">{{label}}</RouterLink>
      <details ref="mobileMenu" class="mobile-menu"><summary :class="{selected:moreLinks.some(([path])=>isSelected(path!))}">更多</summary><div class="mobile-menu-links"><RouterLink v-for="[path,label] in moreLinks" :key="path" :to="path!" :class="{selected:isSelected(path!)}">{{label}}</RouterLink></div></details>
    </nav>
    <div class="sidebar-note">研究与模拟账户<br>人民币 · 含分红口径<br><a href="/backtest.html#replay">旧版完整研究页 ↗</a></div>
  </aside>
  <div class="workspace"><header v-if="usesPlan" class="topbar"><div><span class="eyebrow">{{route.meta.title}}</span><strong>{{plan.name}}</strong></div><el-button @click="settings=true">研究设置与保存</el-button></header>
    <div v-if="route.path==='/compare'" class="context-bar"><span>{{datasets[plan.dataset].label}} · {{plan.dataset.slice(-5)}}</span><span>{{plan.start}} — {{plan.end}}</span><span>每户 {{money(plan.capital)}} 元</span><span>{{{low:'低费用',base:'基准费用',high:'高费用'}[plan.fees]}}</span></div>
    <main id="main" tabindex="-1"><el-alert v-if="error" type="error" :title="error" :closable="false"/><el-button v-if="error" @click="init">重试状态加载</el-button><p v-if="usesPlan&&notice" class="notice" role="status">{{notice}}</p><RouterView/></main>
    <footer>仅研究模拟。历史回测与前瞻账户独立；方案保存不会改变18个前瞻账户。行情合格后才能用于计算。</footer>
  </div>
  <el-drawer v-model="settings" title="研究方案" size="min(560px, 100vw)" :close-on-click-modal="false"><PlanEditor @done="settings=false"/></el-drawer>
</template>
