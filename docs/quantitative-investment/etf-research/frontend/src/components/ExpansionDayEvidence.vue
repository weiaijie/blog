<script setup lang="ts">
import {expansionAdmissionLabel, expansionDayUrl, fundLabel, type ExpansionDayEvidence} from '../etfExpansion';

defineProps<{day:string; observedAt:string; evidence:ExpansionDayEvidence}>();

const priceLabels:Record<string,string> = {
  scheduled:'定时证据一致', supplemental:'补证核验一致', missing:'三源价格证据不齐',
  conflict:'价格冲突', unknown:'未核验',
};
const volumeLabels:Record<string,string> = {confirmed:'已核验', blocked:'受阻', unknown:'未核验'};
const catalogLabels:Record<string,string> = {complete:'目录完整', blocked:'受阻', unknown:'未核验'};
const registerLabels:Record<string,string> = {
  pending:'待登记回执', failed:'登记失败', unknown:'覆盖未知',
  rows_reported:'查得登记记录', query_empty:'当次查询为空', conflict:'登记结果冲突',
};
const reasonLabels:Record<string,string> = {
  close_waiting:'暂无定时收盘回执', price_missing:'三源价格缺证', price_conflict:'三源价格冲突',
  volume_missing:'量额缺证', volume_conflict:'量额核验受阻',
  catalog_missing:'公告目录缺证', catalog_conflict:'公告目录核验受阻', notices_pending:'公告正文待核',
  register_waiting:'待跨日登记', register_failed:'跨日登记失败',
  register_scope_unknown:'登记覆盖未知', register_conflict:'登记结果冲突', release_pending:'待发布准入版本',
};
</script>

<template>
  <details class="day-evidence">
    <summary>{{day}} 逐基金覆盖与准入</summary>
    <p class="muted">定时三源价格 {{evidence.scheduledPrices}} / {{evidence.fundCount}} ·
      当前三源价格 {{evidence.reconciledPrices}} / {{evidence.fundCount}}。</p>
    <p class="muted">原四只 {{expansionAdmissionLabel(evidence.benchmarkAdmission)}} ·
      全池 {{expansionAdmissionLabel(evidence.allAdmission)}}。</p>
    <p><a :href="expansionDayUrl(day,observedAt)" target="_blank" rel="noopener">Agent 当日证据 JSON ↗</a></p>
    <p class="muted day-scroll-hint">横向滚动查看价格、量额、目录和登记。</p>
    <div class="table-scroll" tabindex="0" role="region" :aria-label="day+' 逐基金证据与准入'">
      <table>
        <thead><tr><th scope="col">基金</th><th scope="col">回测准入</th><th scope="col">定时三源</th>
          <th scope="col">当前价格</th><th scope="col">量额</th><th scope="col">公告目录</th><th scope="col">停复牌登记</th></tr></thead>
        <tbody>
          <tr v-for="(row,code) in evidence.funds" :key="code">
            <th scope="row">{{fundLabel(code)}}</th>
            <td>
              <strong>{{expansionAdmissionLabel(row.admission)}}</strong>
              <small v-if="row.admissionVersion">{{row.admissionVersion}}</small>
              <ul v-if="row.reasons.length" class="admission-reasons">
                <li v-for="reason in row.reasons" :key="reason">{{reasonLabels[reason] ?? reason}}</li>
              </ul>
            </td>
            <td>{{row.scheduledPrice===null ? '未知' : row.scheduledPrice ? '一致' : '未通过'}}</td>
            <td>{{priceLabels[row.price] ?? '未核验'}}</td>
            <td>{{volumeLabels[row.volume] ?? '未核验'}}</td>
            <td>{{catalogLabels[row.catalog] ?? '未核验'}}<span v-if="row.noticeCount!==null"> · {{row.noticeCount}} 条</span></td>
            <td>{{registerLabels[row.registration] ?? '覆盖未知'}}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </details>
</template>

<style scoped>
.day-evidence { margin-top:12px; min-width:0; }
.day-evidence td, .day-evidence th { vertical-align:top; }
.day-evidence td:nth-child(2) { min-width:130px; white-space:normal; overflow-wrap:anywhere; }
.day-evidence td small { display:block; }
.admission-reasons { display:grid; gap:3px; margin:4px 0 0; list-style:none; padding:0; color:var(--workbench-muted); }
.day-scroll-hint { display:none; }
@media (max-width:680px) {
  .day-scroll-hint { display:block; }
}
</style>
