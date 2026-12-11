<script setup lang="ts">
import {onBeforeUnmount, ref, shallowRef} from 'vue';
import {expansionAPI, shanghaiClock} from '../etfExpansion';
import {getJson} from '../state';

const triggerLabels = {
  captured:'已关联并封存回执', running:'已关联触发，服务运行中',
  awaiting_started_record:'已见触发，等待启动记录', exited_failed:'服务失败退出',
  exited_unsealed:'服务已退出，回执待封存', uncorrelated:'暂未关联到同一次服务',
  outside_slot:'实际触发偏离计划时点', exchange_closed:'目标日期休市',
};
const terminalLabels = {
  result:'原始结果已写入，尚未封存', failure:'原始失败记录已写入，尚未封存', conflicting:'原始终态记录冲突',
};
type Timer = {activeState:string; enabled:boolean|string|null; lastTriggerAt:string|null; nextTriggerAt:string|null};
type Service = {activeState:string; subState:string; invocationId:string|null;
  startedAt:string|null; exitedAt:string|null; result:string|null};
type Trigger = {day:string|null; phase:'close'|'register'|null; triggeredAt:string;
  state:keyof typeof triggerLabels; attempt:string|null;
  attemptState?:'unsealed'|'unsealed_as_of'|'invalid_receipt'|'evidence_collected'|'failed';
  pendingTerminal?:keyof typeof terminalLabels|null};
type Runtime = {state:'observed'|'unavailable'; observedAt:string; timer:Timer|null; service:Service|null; latestTrigger:Trigger|null};

const endpoint = expansionAPI + '/runtime';
const snapshot = shallowRef<Runtime>();
const loading = ref(false);
const error = ref('');
let request:AbortController|undefined;

const activeStates:Record<string,string> = {active:'已活动',activating:'启动中',inactive:'未运行',failed:'失败',deactivating:'停止中'};
const serviceStates:Record<string,string> = {running:'正在执行',dead:'已退出',exited:'已退出',start:'正在启动',failed:'失败'};
const results:Record<string,string> = {success:'成功',timeout:'超时','exit-code':'非零退出',signal:'信号终止'};
const enabledLabel = (enabled:Timer['enabled']) => enabled===true || enabled==='enabled' ? '已启用'
  : enabled===false || enabled==='disabled' ? '未启用' : enabled ?? '未知';

async function load() {
  request?.abort();
  const controller = new AbortController();
  request = controller;
  loading.value = true;
  error.value = '';
  snapshot.value = undefined;
  try {
    const data = await getJson<Runtime>(endpoint,controller.signal);
    if (!data?.observedAt || !['observed','unavailable'].includes(data.state)) throw Error('运行回执格式不完整。');
    if (!controller.signal.aborted) snapshot.value = data;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '无法读取 Ubuntu 运行状态。';
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

function toggle(event:Event) {
  if ((event.currentTarget as HTMLDetailsElement).open) {
    void load();
  } else {
    request?.abort();
    loading.value = false;
    snapshot.value = undefined;
    error.value = '';
  }
}
onBeforeUnmount(() => request?.abort());
</script>

<template>
  <details class="expansion-runtime" @toggle="toggle">
    <summary>Ubuntu 当前采集进程</summary>
    <div class="actions">
      <el-button :loading="loading" @click="load">刷新 Ubuntu 状态</el-button>
      <a :href="endpoint" target="_blank" rel="noopener">Agent 实时运行 JSON ↗</a>
    </div>
    <p v-if="loading" role="status" class="muted">正在读取 Ubuntu 系统状态…</p>
    <p v-else-if="error" role="alert">Ubuntu 运行状态暂不可读。{{error}}</p>
    <template v-else-if="snapshot">
      <p class="muted">本次读取
        <time :datetime="snapshot.observedAt">{{shanghaiClock(snapshot.observedAt)}}</time>（北京时间）
      </p>
      <p v-if="snapshot.state==='unavailable'" role="status">Ubuntu 运行状态暂不可用。</p>
      <template v-else>
        <dl class="runtime-clocks" aria-label="定时器实际排程">
          <div><dt>定时器</dt><dd v-if="snapshot.timer">{{enabledLabel(snapshot.timer.enabled)}} ·
            {{snapshot.timer.activeState==='active' ? '排程中' : (activeStates[snapshot.timer.activeState] ?? snapshot.timer.activeState)}}</dd>
            <dd v-else>未知</dd></div>
          <div><dt>下次触发</dt><dd>
            <time v-if="snapshot.timer?.nextTriggerAt" :datetime="snapshot.timer.nextTriggerAt">{{shanghaiClock(snapshot.timer.nextTriggerAt)}}</time>
            <span v-else>未知</span>
          </dd></div>
        </dl>
        <section v-if="snapshot.latestTrigger" aria-label="最近实际触发">
          <h3>最近实际触发</h3>
          <p>
            <time :datetime="snapshot.latestTrigger.triggeredAt">{{shanghaiClock(snapshot.latestTrigger.triggeredAt)}}</time>
            <span v-if="snapshot.latestTrigger.day"> · 目标日 {{snapshot.latestTrigger.day}}</span>
            <span v-if="snapshot.latestTrigger.phase"> · {{snapshot.latestTrigger.phase==='close' ? '收盘采集' : '跨日登记'}}</span>
            · {{triggerLabels[snapshot.latestTrigger.state]}}
          </p>
          <p v-if="snapshot.latestTrigger.attempt" class="muted runtime-identity">关联尝试 <code>{{snapshot.latestTrigger.attempt}}</code></p>
          <p v-if="snapshot.latestTrigger.pendingTerminal" class="muted">{{terminalLabels[snapshot.latestTrigger.pendingTerminal]}}</p>
          <p v-if="snapshot.latestTrigger.attemptState==='invalid_receipt'" class="muted">回执完整性核对失败。</p>
        </section>
        <p v-else class="muted">
          <template v-if="snapshot.timer?.lastTriggerAt">定时器最近触发
            <time :datetime="snapshot.timer.lastTriggerAt">{{shanghaiClock(snapshot.timer.lastTriggerAt)}}</time>。暂未关联到采集尝试。
          </template>
          <template v-else>最近实际触发未知。</template>
        </p>
        <dl v-if="snapshot.service" class="runtime-clocks" aria-label="Ubuntu 服务回执">
          <div><dt>系统服务</dt><dd>{{activeStates[snapshot.service.activeState] ?? snapshot.service.activeState}} ·
            {{serviceStates[snapshot.service.subState] ?? snapshot.service.subState}}</dd></div>
          <div v-if="snapshot.service.startedAt"><dt>服务启动</dt><dd>
            <time :datetime="snapshot.service.startedAt">{{shanghaiClock(snapshot.service.startedAt)}}</time>
          </dd></div>
          <div v-if="snapshot.service.exitedAt"><dt>服务退出</dt><dd>
            <time :datetime="snapshot.service.exitedAt">{{shanghaiClock(snapshot.service.exitedAt)}}</time>
            <span v-if="snapshot.service.result"> · {{results[snapshot.service.result] ?? snapshot.service.result}}</span>
          </dd></div>
          <div v-if="snapshot.service.invocationId" class="runtime-identity"><dt>调用 ID</dt><dd><code>{{snapshot.service.invocationId}}</code></dd></div>
        </dl>
        <p v-else class="muted">系统服务状态未知。</p>
        <p class="muted">系统运行状态与已封存回执分开记录。采集和回测准入以对应的核验回执为准。</p>
      </template>
    </template>
  </details>
</template>

<style scoped>
.expansion-runtime { border:1px solid var(--workbench-border); padding:10px 12px; border-radius:6px; margin-bottom:14px; }
.expansion-runtime summary { cursor:pointer; font-weight:650; }
.expansion-runtime h3 { margin:10px 0 2px; font-size:.95rem; }
.expansion-runtime p { margin:4px 0; }
.runtime-clocks { display:flex; flex-wrap:wrap; gap:6px 22px; margin:8px 0; }
.runtime-clocks div { min-width:0; }
.runtime-clocks dt { font-size:.83rem; color:var(--workbench-muted); }
.runtime-clocks dd { margin:2px 0 0; }
.runtime-identity { overflow-wrap:anywhere; }
</style>
