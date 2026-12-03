<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue';
import { getJson } from '../state';

type Job = {state:string;lastTriggerAt:string|null;finishedAt:string|null;nextAt:string|null};
type Volume = {roles:string[];state:string;usedBytes:number;availableBytes:number;availableInodes:number|null};
type CapacityDay = {date:string;state:string;checkedAt:string|null;
  volumes:{roles:string[];availableBytes:number;changeBytes:number|null}[]};
type ArchiveMirror = {state:string;
  primary:{snapshot:string;finishedAt:string;files:number;manifestSha256:string}|null;
  mirror:{snapshot:string;finishedAt:string;receiptSha256:string;files?:number}|null};
type IndependentBackup = {state:string;nextExportAt:string|null;finishedAt:string|null;
  snapshot:string|null;batchId:string|null;files:number|null};
type RuntimeHealth = {state:string;checkedAt:string|null;issues:string[];jobs:Record<string,Job>;
  archiveMirror?:ArchiveMirror;
  independentBackup?:IndependentBackup;
  storage?:{volumes:Volume[];unavailable:string[]};
  storageHistory?:{sampleTime:string;days:CapacityDay[]}};
const endpoint='/api/v1/research/observation/runtime-health';
const names:Record<string,string>={
  'calendar-watch':'交易日历巡检',observation:'来源采集',model:'分折训练',decision:'盘前封存',forecast:'预测封存',opening:'开盘取证',
  label:'五日标签',evaluation:'样本外评估','monthly-coverage':'月度覆盖','observation-export':'夜间证据导出',
};
const states:Record<string,string>={
  current:'记录可查',attention:'有待核对',stale:'观察已过期',waiting:'等待运行',
  completed:'已完成',late_trigger:'补跑或触发迟到',running:'执行中',stalled:'执行超时',
  failed:'执行失败',missed_schedule:'计划时点漏跑',timer_inactive:'定时器未启用',
  execution_unverified:'执行回执待核验',unit_unavailable:'服务状态未知',
  timer_configuration_mismatch:'定时配置待核对',
};
const storageNames:Record<string,string>={
  project:'前瞻模拟与工作台',observation:'独立采集',
  'observation-archive':'独立证据归档','export-spool':'导出批次','full-archive':'整库归档',
  'archive-mirror':'第二盘镜像',
  'independent-backup':'独立研究备份',
};
const archiveStates:Record<string,string>={
  awaiting_primary:'等待主盘封存', primary_unverified:'主盘凭证待核验',
  awaiting_mirror_receipt:'等待镜像回执', mirror_failed:'镜像失败',
  mirror_unverified:'镜像凭证待核验', mirror_verified:'镜像回执已核验',
};
const backupStates:Record<string,string>={
  awaiting_first_backup:'等待首个夜间批次', awaiting_backup:'等待该批次备份', awaiting_export:'等待导出成功',
  running:'备份中', stalled:'备份超时', failed:'备份失败', backup_unlinked:'联动配置待核对',
  backup_unverified:'备份回执待核验', backup_verified:'备份已核验',
};
const storageRoles=(roles:string[])=>roles.map(role=>storageNames[role] ?? role).join('、');
const number=new Intl.NumberFormat('zh-CN');
const capacitySize=(bytes:number)=>bytes<1024**3
  ? `${(bytes/1024**2).toFixed(0)} MiB` : `${(bytes/1024**3).toFixed(2)} GiB`;
function capacityChange(bytes:number|null){
  if (bytes===null) return '—';
  return (bytes>0 ? '+' : bytes<0 ? '−' : '')+capacitySize(Math.abs(bytes));
}
const historyStates:Record<string,string>={missing:'缺该时点回执',unverified:'回执校验失败',unavailable:'该时点容量未知'};
function capacity(volume:Volume){
  const {usedBytes,availableBytes,availableInodes}=volume;
  const used=usedBytes+availableBytes ? `，已用 ${Math.ceil(100*usedBytes/(usedBytes+availableBytes))}%` : '';
  const inodes=availableInodes===null ? '可用 inode 未知' : `可用 inode ${number.format(availableInodes)}`;
  const free=availableBytes<1024**3 ? `${(availableBytes/1024**2).toFixed(0)} MiB` : `${(availableBytes/1024**3).toFixed(1)} GiB`;
  return `可用 ${free}${used}，${inodes}`;
}
const report=ref<RuntimeHealth>();
const busy=ref(false);
const failure=ref('');
let pending:AbortController|undefined;
const time=(value:string|null)=>value ? value.slice(0,19).replace('T',' ') : '—';
async function load(){
  pending?.abort();
  const request=new AbortController();
  pending=request;
  busy.value=true;
  failure.value='';
  try {
    const snapshot=await getJson<RuntimeHealth>(endpoint,request.signal);
    if(!request.signal.aborted)report.value=snapshot;
  } catch(e) {
    if(!request.signal.aborted)failure.value=(e as Error).message;
  } finally {
    if(!request.signal.aborted)busy.value=false;
  }
}
onMounted(load);
onBeforeUnmount(()=>pending?.abort());
</script>

<template>
  <details class="panel runtime-health">
    <summary>独立研究运行健康<span v-if="report && !failure"> · {{states[report.state] ?? report.state}}</span></summary>
    <div class="runtime-head">
      <p v-if="report?.checkedAt && !failure">最近核查 {{time(report.checkedAt)}}（北京时间）</p>
      <a :href="endpoint" target="_blank" rel="noopener">Agent 同源 JSON ↗</a>
      <button type="button" :disabled="busy" @click="load">刷新</button>
    </div>
    <p v-if="failure" role="alert">{{failure}}</p>
    <p v-else-if="busy && !report" role="status">正在读取运行记录…</p>
    <p v-else-if="!report?.checkedAt">等待下一次健康核查。</p>
    <div v-else class="runtime-table" tabindex="0" aria-label="独立研究定时任务运行记录">
      <table>
        <thead><tr><th scope="col">任务</th><th scope="col">状态</th><th scope="col">最近触发</th>
          <th scope="col">最近结束</th><th scope="col">下次触发</th></tr></thead>
        <tbody><tr v-for="(job,key) in report.jobs" :key="key">
          <th scope="row">{{names[key] ?? key}}</th><td>{{states[job.state] ?? job.state}}</td>
          <td>{{time(job.lastTriggerAt)}}</td><td>{{time(job.finishedAt)}}</td><td>{{time(job.nextAt)}}</td>
        </tr></tbody>
      </table>
    </div>
    <section v-if="report?.archiveMirror && !failure" class="storage" aria-label="整库跨盘归档">
      <h3>整库跨盘归档</h3>
      <ul>
        <li v-if="report.archiveMirror.primary">
          <strong>主盘已封存</strong>
          <span>{{time(report.archiveMirror.primary.finishedAt)}} · {{number.format(report.archiveMirror.primary.files)}} 个文件</span>
        </li>
        <li>
          <strong>{{archiveStates[report.archiveMirror.state] ?? report.archiveMirror.state}}</strong>
          <span v-if="report.archiveMirror.mirror">{{time(report.archiveMirror.mirror.finishedAt)}}</span>
        </li>
      </ul>
      <details v-if="report.archiveMirror.primary" class="archive-proof">
        <summary>快照 ID 和镜像回执校验值</summary>
        <p>快照 <code>{{report.archiveMirror.primary.snapshot}}</code></p>
        <p v-if="report.archiveMirror.mirror">镜像回执 <code>{{report.archiveMirror.mirror.receiptSha256}}</code></p>
      </details>
    </section>
    <section v-if="report?.independentBackup && !failure" class="storage" aria-label="夜间独立研究备份">
      <h3>夜间独立研究备份</h3>
      <ul>
        <li>
          <strong>{{backupStates[report.independentBackup.state] ?? report.independentBackup.state}}</strong>
          <span v-if="report.independentBackup.finishedAt">{{time(report.independentBackup.finishedAt)}}</span>
          <span v-if="report.independentBackup.files!==null">{{number.format(report.independentBackup.files)}} 个文件</span>
        </li>
        <li v-if="report.independentBackup.nextExportAt">下次导出 {{time(report.independentBackup.nextExportAt)}}（北京时间）</li>
      </ul>
      <details v-if="report.independentBackup.snapshot" class="archive-proof">
        <summary>对应批次和第二盘快照</summary>
        <p>批次 <code>{{report.independentBackup.batchId}}</code></p>
        <p>快照 <code>{{report.independentBackup.snapshot}}</code></p>
      </details>
    </section>
    <section v-if="report?.storage && !failure" aria-label="证据存储容量" class="storage">
      <h3>证据存储容量</h3>
      <ul>
        <li v-for="volume in report.storage.volumes" :key="volume.roles.join(',')">
          <strong>{{storageRoles(volume.roles)}}</strong>
          <span>{{capacity(volume)}}</span>
          <span v-if="volume.state==='low_capacity'">需检查剩余容量</span>
        </li>
        <li v-if="report.storage.unavailable.length">容量未知（{{storageRoles(report.storage.unavailable)}}）</li>
      </ul>
      <details v-if="report.storageHistory" class="capacity-history">
        <summary>近 7 日可用空间</summary>
        <p>每日 {{report.storageHistory.sampleTime.slice(0,5)}}（北京时间）。仅比较连续两天口径一致的归档。</p>
        <div class="runtime-table" tabindex="0" aria-label="最近七天证据盘余量">
          <table>
            <thead><tr><th scope="col">日期</th><th scope="col">可用空间</th>
              <th scope="col">比前一日</th></tr></thead>
            <tbody>
              <template v-for="day in report.storageHistory.days" :key="day.date">
                <tr v-for="volume in day.volumes" :key="day.date+volume.roles.join(',')">
                  <th scope="row">{{day.date}}
                    <small v-if="day.volumes.length>1">{{storageRoles(volume.roles)}}</small>
                  </th>
                  <td>{{capacitySize(volume.availableBytes)}}</td>
                  <td>{{capacityChange(volume.changeBytes)}}</td>
                </tr>
                <tr v-if="!day.volumes.length"><th scope="row">{{day.date}}</th>
                  <td>{{historyStates[day.state] ?? day.state}}</td><td>—</td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
      </details>
    </section>
  </details>
</template>

<style scoped>
summary{cursor:pointer;font-weight:600}
.runtime-head{display:flex;align-items:center;gap:8px 16px;flex-wrap:wrap;margin:8px 0}
.runtime-head p{margin:0}
.runtime-table{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px;white-space:nowrap;border-bottom:1px solid #d8e2e8}
.storage h3{font-size:1rem;margin:16px 0 6px}
.storage ul{margin:0;padding:0;list-style:none}
.storage li{display:flex;flex-wrap:wrap;gap:4px 12px;padding:4px 0;font-variant-numeric:tabular-nums}
.archive-proof code{overflow-wrap:anywhere}
.capacity-history{margin-top:12px}
.capacity-history p{font-size:.9rem}
.capacity-history small{display:block;white-space:normal}
</style>
