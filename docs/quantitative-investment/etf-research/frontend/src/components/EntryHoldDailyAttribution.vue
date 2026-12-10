<script setup lang="ts">
import {computed, ref} from 'vue';
import {names} from '../domain';
import {signed} from '../entryHold';
import type {Amounts, Attribution} from '../entryHoldStudy';

const props = defineProps<{result: Attribution; day: string}>();
const emit = defineEmits<{select: [date: string]}>();
const selected = computed(() => props.result.days.find(row => row.date === props.day));
const showEpisodes = ref(false);
const parts: [keyof Amounts, string][] = [
  ['price', '价格'], ['dividend', '分红'], ['commission', '佣金'], ['slippage', '滑点'], ['net', '净差额'],
];
</script>

<template>
  <section v-if="selected" class="daily-evidence">
    <h3>{{ day }} · 逐日盈亏差额</h3>
    <p>金额为所选模型减参照。佣金和滑点的正值表示所选模型支付得更少。</p>
    <div class="table-scroll" tabindex="0" aria-label="按 ETF 列示当日差额">
      <table>
        <thead><tr><th scope="col">贡献（元）</th><th v-for="[, label] in parts" :key="label" scope="col">{{ label }}</th></tr></thead>
        <tbody>
          <tr v-for="(row, symbol) in selected.byEtf" :key="symbol">
            <th scope="row">{{ names[symbol] ?? symbol }}</th>
            <td v-for="[key] in parts" :key="key">{{ signed(row[key]) }}</td>
          </tr>
          <tr>
            <th scope="row">当日合计</th>
            <td v-for="[key] in parts" :key="key">{{ signed(selected.totals[key]) }}</td>
          </tr>
          <tr>
            <th scope="row">区间累计</th>
            <td v-for="[key] in parts" :key="key">{{ signed(selected.cumulativeTotals[key]) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <dl v-if="result.shortReentries" class="episodes">
      <div><dt>清仓后 5 日内买回 · 参照 / 所选</dt><dd>{{ result.shortReentries.count }} / {{ result.shortReentries.modelCount }} 次</dd></div>
      <div><dt>所选模型始终持有股票 ETF</dt><dd>{{ result.shortReentries.modelStillHeldThroughout }} 次</dd></div>
      <div><dt>这几段的交易成本差（所选少付）</dt><dd>{{ signed(+result.shortReentries.referenceTradingCosts - +result.shortReentries.modelTradingCosts) }} 元</dd></div>
      <div><dt>这几段的净盈亏差</dt><dd>{{ signed(result.shortReentries.netPathDifference) }} 元</dd></div>
    </dl>
    <details v-if="result.shortReentries?.count" @toggle="showEpisodes = ($event.target as HTMLDetailsElement).open">
      <summary>核对参照模型的清仓和买回区间</summary>
      <template v-if="showEpisodes">
        <p>股票价格贡献按实际相对持仓分解。多持有或少持有股票，分别会放大或缩小涨跌影响。</p>
        <dl class="episodes">
          <div><dt>多持有获得的上涨</dt><dd>{{ signed(result.shortReentries.stockPriceEffect.capturedUpside) }} 元</dd></div>
          <div><dt>多持有承受的下跌</dt><dd>{{ signed(result.shortReentries.stockPriceEffect.extraDownside) }} 元</dd></div>
          <div><dt>少持有避开的下跌</dt><dd>{{ signed(result.shortReentries.stockPriceEffect.avoidedDownside) }} 元</dd></div>
          <div><dt>少持有错过的上涨</dt><dd>{{ signed(result.shortReentries.stockPriceEffect.missedUpside) }} 元</dd></div>
        </dl>
        <div class="table-scroll" tabindex="0" aria-label="短期清仓买回区间明细">
          <table>
            <thead><tr><th scope="col">参照清仓</th><th scope="col">参照买回</th><th scope="col">所选持股日 / 参照空仓日</th>
              <th scope="col">所选少付成本（元）</th><th scope="col">净盈亏差（元）</th></tr></thead>
            <tbody>
              <tr v-for="episode in result.shortReentries.episodes" :key="episode.exitDate">
                <th scope="row"><button type="button" class="text-button" @click="emit('select', episode.exitDate)">{{ episode.exitDate }}</button></th>
                <td><button type="button" class="text-button" @click="emit('select', episode.reentryDate)">{{ episode.reentryDate }}</button></td>
                <td>{{ episode.modelHeldSessions }} / {{ episode.flatSessions }}</td>
                <td>{{ signed(+episode.referenceTradingCosts - +episode.modelTradingCosts) }}</td>
                <td>{{ signed(episode.netPathDifference) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </details>
    <div v-if="result.increases.length || result.decreases.length" class="jump-list">
      <span v-if="result.increases.length">差额增加最多</span>
      <button v-for="date in result.increases.slice(0,3)" :key="'up' + date" type="button" class="text-button" @click="emit('select', date)">{{ date }}</button>
      <span v-if="result.decreases.length">差额减少最多</span>
      <button v-for="date in result.decreases.slice(0,3)" :key="'down' + date" type="button" class="text-button" @click="emit('select', date)">{{ date }}</button>
    </div>
  </section>
</template>

<style scoped>
.daily-evidence { margin:18px 0; }
.daily-evidence p, dt { color:var(--workbench-muted); }
.daily-evidence th, .daily-evidence td { padding:7px 10px; }
.episodes { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:8px; }
.episodes div { padding:10px; border:1px solid var(--workbench-border); border-radius:6px; }
.episodes dt { font-size:12px; }
.episodes dd { margin:4px 0 0; font-variant-numeric:tabular-nums; }
.jump-list { display:flex; align-items:center; flex-wrap:wrap; gap:4px 8px; font-size:13px; }
.jump-list button { min-height:40px; }
@media(max-width:660px) {
  .episodes { grid-template-columns:repeat(2,minmax(0,1fr)); }
}
</style>
