import {money, type Decimal, type Order, type Period, type Point} from './domain.ts';

export const reportUrl = '/api/v6/backtest/entry-hold';
export const order = [
  'volume_daily', 'both_entry', 'volume_entry', 'rise_entry', 'kdj_daily', 'kdj_entry',
  'base', 'balanced', 'bonds',
] as const;
export type Model = typeof order[number];
export type Term = 'full' | '1' | '2';
export const defaultReference: Record<Model, Model> = {
  volume_daily: 'both_entry', both_entry: 'volume_daily',
  volume_entry: 'both_entry', rise_entry: 'both_entry',
  kdj_daily: 'kdj_entry', kdj_entry: 'kdj_daily',
  base: 'balanced', bonds: 'balanced', balanced: 'bonds',
};

export interface Totals {
  pnl: Decimal;
  maxDrawdown: Decimal;
  commission: Decimal;
  slippage: Decimal;
  trades: number;
  exits: number;
  quickReentries: number;
  stockHoldingDays: number;
  observations: number;
}
export interface Study {
  dataVersion: string;
  parameters: {start: string; end: string; capital: Decimal; fees: string};
  models: Record<Model, string>;
  fullPeriod: Record<Model, Totals>;
  periods: Record<'1' | '2', Record<Model, Period & {losing: number; flat: number}>>;
}
export interface Signal {
  date: string;
  votes: number;
  volumeRatio: Decimal;
  return: Decimal;
  k: Decimal;
  d: Decimal;
  trend120: Decimal;
  relative60: Decimal;
  vol20: Decimal;
}
export interface Close extends Point {
  stock: number;
  bond: number;
  cash: Decimal;
  availableCash: Decimal;
  receivables: Decimal;
  regime: 'balanced' | 'bonds';
  transition: 'initial' | 'switch' | 'hold';
  passed: boolean | null;
  holding: boolean;
  orders: Omit<Order,'target'>[];
}
export interface Detail {
  start: string;
  end: string;
  model: Model;
  reference: Model;
  dataVersion: string;
  models: Record<string, {pnl: Decimal; maxDrawdown: Decimal; curve: Close[]}>;
  signals: Signal[];
  difference: Record<'price' | 'dividend' | 'commission' | 'slippage' | 'net', Decimal>;
}

export const signed = (value: Decimal) => (+value > 0 ? '+' : '') + money(value);

export function indicatorValue(value: Decimal, unit: '%' | '倍') {
  return unit === '%' ? (+value * 100).toFixed(4) + '%' : (+value).toFixed(4) + ' 倍';
}

export function referenceQuery(selection: {model: Model; year: Term}, reference: Model, day?: string) {
  return {model: selection.model, year: selection.year, reference, ...(day ? {day} : {})};
}

export function explain(model: Model, row: Close, signal: Signal) {
  if (model === 'bonds' || model === 'balanced') {
    if (row.transition === 'initial') return '首次建仓';
    if (!row.stock && !row.bond) return '首次建仓未成交，当前持有现金';
    if (model === 'balanced' && (!row.stock || !row.bond)) {
      return row.stock ? '仅股票 ETF 建仓，按实际份额持有' : '仅国债 ETF 建仓，按实际份额持有';
    }
    return '一次建仓后按实际份额持有';
  }
  if (signal.votes < 2) return '三项基础条件中仅满足 ' + signal.votes + ' 项';
  if (model === 'base') return '基础条件通过';
  if (model.endsWith('_entry') && row.holding) {
    return '已持有沪深300，基础条件通过，持有期只看基础票';
  }
  const filter = {
    volume_daily: '放量且上涨', both_entry: '放量且上涨', volume_entry: '放量',
    rise_entry: '上涨', kdj_daily: 'K 高于 D', kdj_entry: 'K 高于 D',
  }[model];
  return '基础条件通过，' + filter + (row.passed ? '条件满足' : '条件未满足');
}
