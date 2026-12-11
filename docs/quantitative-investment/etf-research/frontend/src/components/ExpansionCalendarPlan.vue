<script setup lang="ts">
import {shanghaiClock, type CalendarPlan} from '../etfExpansion';

defineProps<{plan:CalendarPlan}>();
</script>

<template>
  <section class="calendar-preview" aria-labelledby="expansion-calendar-title">
    <h3 id="expansion-calendar-title">{{plan.targetTradingDays}} 个交易日安排</h3>
    <p v-if="plan.basis==='awaiting_registration'" class="muted">
      预览从 {{plan.startDay}} 的定时收盘排期，起算等该日登记回执确认。
    </p>
    <p v-else-if="plan.basis==='confirmed'" class="muted">从 {{plan.startDay}} 排期。</p>
    <p v-else class="muted">等待首次定时收盘，起算日待确认。</p>
    <template v-if="plan.startDay">
      <p class="muted">已核验日历可排 {{plan.plannedSessions.length}} / {{plan.targetTradingDays}} 个交易日。
        <span v-if="plan.awaitingCalendarDays">剩余 {{plan.awaitingCalendarDays}} 个待官方交易日历。</span>
      </p>
      <details v-if="plan.reviewTargets.length">
        <summary>查看每五日预计登记时点</summary>
        <ol class="review-targets" aria-label="五日复盘登记排期">
          <li v-for="target in plan.reviewTargets" :key="target.period">
            <strong>第 {{target.period}} 期</strong>
            <span v-if="target.endDay">{{target.sessions[0]}} 至 {{target.endDay}}</span>
            <span v-else-if="target.sessions.length">已有 {{target.sessions.length}} / 5 个交易日可排期</span>
            <span v-if="target.registerDueAt">
              预计登记 <time :datetime="target.registerDueAt">{{shanghaiClock(target.registerDueAt)}}（北京时间）</time>
            </span>
            <span v-else class="muted">待官方日历确认</span>
          </li>
        </ol>
      </details>
    </template>
  </section>
</template>

<style scoped>
.calendar-preview { margin:14px 0; padding:12px 14px; border:1px solid var(--workbench-border); border-radius:6px; }
h3, p { margin:0 0 7px; }
summary { margin-top:7px; }
.review-targets { list-style:none; margin:8px 0 0; padding:0; }
.review-targets li { display:flex; flex-wrap:wrap; gap:3px 12px; padding:6px 0; }
.review-targets li + li { border-top:1px solid var(--workbench-border); }
time { font-variant-numeric:tabular-nums; }
</style>
