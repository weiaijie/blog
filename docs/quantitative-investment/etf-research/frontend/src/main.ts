import { createApp } from 'vue';
import { createRouter, createWebHashHistory } from 'vue-router';
import { ElButton, ElInput, ElInputNumber, ElSelect, ElOption, ElDrawer, ElAlert } from 'element-plus';
import 'element-plus/theme-chalk/base.css';
import 'element-plus/theme-chalk/el-button.css';
import 'element-plus/theme-chalk/el-input.css';
import 'element-plus/theme-chalk/el-input-number.css';
import 'element-plus/theme-chalk/el-select.css';
import 'element-plus/theme-chalk/el-option.css';
import 'element-plus/theme-chalk/el-drawer.css';
import 'element-plus/theme-chalk/el-overlay.css';
import 'element-plus/theme-chalk/el-icon.css';
import 'element-plus/theme-chalk/el-alert.css';
import './style.css';
import './workbench.css';
import App from './App.vue';
import {v9Enabled} from './domain';
const router = createRouter({history:createWebHashHistory(), routes:[
  {path:'/',component:()=>import('./views/Overview.vue'),meta:{title:'研究总览'}},
  {path:'/policy',component:()=>import('./views/PolicyResearch.vue'),meta:{title:'政策与市场研究'}},
  {path:'/stock-research',component:()=>import('./views/StockResearch.vue'),meta:{title:'股票专题'}},
  {path:'/market',component:()=>import('./views/Market.vue'),meta:{title:'行情与数据'}},
  {path:'/etf-expansion',component:()=>import('./views/EtfExpansion.vue'),meta:{title:'ETF 持仓穿透'}},
  {path:'/catalog',component:()=>import('./views/Catalog.vue'),meta:{title:'策略中心'}},
  {path:'/catalog/graph',component:()=>import('./views/StrategyGraph.vue'),meta:{title:'策略关系图'}},
  {path:'/research',component:()=>import('./views/Research.vue'),meta:{title:'模型回测',usesPlan:true}},
  {path:'/compare',component:()=>import('./views/Compare.vue'),meta:{title:'组合比较',usesPlan:true}},
  {path:'/entry-hold',component:()=>import('./views/EntryHold.vue'),meta:{title:'入场与持有'}},
  {path:'/entry-hold/study',component:()=>import('./views/EntryHoldStudy.vue'),meta:{title:'入场与持有研究'}},
  {path:'/changes',component:()=>import('./views/DataChanges.vue'),meta:{title:'数据更新对比'}},
  {path:'/changes/nov20',component:()=>import('./views/DataChanges.vue'),props:{version:'nov20'},meta:{title:'11月20日版对比'}},
  {path:'/changes/dec10',component:()=>import('./views/DataChanges.vue'),props:{version:'dec10'},meta:{title:'12月10日版对比'}},
  ...(v9Enabled?[{path:'/changes/dec11',component:()=>import('./views/DataChanges.vue'),props:{version:'dec11'},meta:{title:'12月11日版对比'}}]:[]),
  {path:'/changes/nov20-dec10',component:()=>import('./views/DataChanges.vue'),props:{version:'nov20-dec10'},meta:{title:'11月20日至12月10日版对比'}},
  {path:'/changes/attribution',component:()=>import('./views/NewWindows.vue'),meta:{title:'新增两年窗口归因'}},
  {path:'/reports',component:()=>import('./views/Reports.vue'),meta:{title:'研究报告'}},
  {path:'/:pathMatch(.*)*',redirect:'/'},
], scrollBehavior:(to,from,saved)=>{
  if(to.hash==='#forward-accounts')return {el:to.hash};
  if(to.path===from.path)return false;
  return saved||{top:0};
}});
const app=createApp(App);
for(const c of [ElButton,ElInput,ElInputNumber,ElSelect,ElOption,ElDrawer,ElAlert]) app.component(c.name!,c);
app.use(router).mount('#app');
