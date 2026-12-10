import {apiUrl, type Decimal, type Period} from './domain.ts';
import {defaultReference, order, type Model, type Study, type Totals} from './entryHold.ts';

export const studyPath = '/entry-hold/study';
export const studyEndpoint = '/api/v6/backtest/entry-hold-study';
export const studyFees = {low: '低费用', base: '基准费用', high: '高费用'} as const;
export type Fee = keyof typeof studyFees;
export const studyRanges = {
  extended: {start: '2019-03-20', end: '2026-11-27', label: '长历史'},
  original: {start: '2022-03-30', end: '2026-11-27', label: '原实验'},
} as const;
export type Range = keyof typeof studyRanges;
export type Horizon = '1' | '2';
export type StudyPick = {
  scope: Range; fees: Fee; model: Model; reference: Model; start: string; end: string;
};
type CandidateQuery = Partial<Record<keyof StudyPick, unknown>>;
type WindowStats = Period & {losing: number; flat: number};
export type EvidenceTotals = Totals & {
  drawdownPeak: string | null; drawdownLow: string | null; drawdownRecovery: string | null;
  peakToRecoverySessions: number | null; troughToRecoverySessions: number | null;
  observedSinceTroughSessions: number | null; stockExposure: Decimal;
};
export type Compared = {count: number; wins: number; ties: number; losses: number};
export type Chain = {
  cohortStart: string; cohortEnd: string; count: number;
  windows: {start: string; end: string; pnl: Record<Model, Decimal>}[];
  models: Record<Model, WindowStats>;
  tail: {start: string; through: string; anniversary: string; calendarDaysShort: number} | null;
};
export interface StudySummary extends Study {
  scope: Range;
  sessions: string[];
  fullPeriod: Record<Model, EvidenceTotals>;
  yearGroups?: Record<Horizon, Record<string, Record<Model, WindowStats>>>;
  nonOverlappingChains?: Record<string, Record<Horizon, Chain>>;
  comparisonCounts?: Record<Horizon, Record<Model, Partial<Record<Model, Compared>>>>;
}
export type Amounts = Record<'price'|'dividend'|'commission'|'slippage'|'net', Decimal>;
export type AttributionDay = {
  date: string; change: Decimal; cumulative: Decimal;
  byEtf: Record<string, Amounts>; totals: Amounts;
  cumulativeByEtf: Record<string, Amounts>; cumulativeTotals: Amounts;
};
type StockPriceEffect = Record<'capturedUpside'|'extraDownside'|'avoidedDownside'|'missedUpside', Decimal>;
export interface Attribution {
  days: AttributionDay[];
  increases: string[];
  decreases: string[];
  shortReentries?: {
    count: number; modelCount: number; fewerEpisodes: number;
    modelStillHeldThroughout: number; modelHeldPartly: number; modelNeverHeld: number;
    referenceTradingCosts: Decimal; modelTradingCosts: Decimal; netPathDifference: Decimal;
    outsideEpisodesGap: Decimal; stockPriceEffect: StockPriceEffect;
    episodes: {
      exitDate: string; reentryDate: string; flatSessions: number; modelHeldSessions: number;
      referenceTradingCosts: Decimal; modelTradingCosts: Decimal; netPathDifference: Decimal;
      stockPriceEffect: StockPriceEffect;
    }[];
  } | null;
}

export function isCalendarDate(value: unknown): value is string {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(value + 'T00:00:00Z');
  return !Number.isNaN(+date) && date.toISOString().slice(0, 10) === value;
}

export function chooseStudy(query: CandidateQuery): StudyPick | null {
  const scope = query.scope === undefined ? 'extended' : query.scope;
  const fees = query.fees === undefined ? 'base' : query.fees;
  const model = query.model === undefined ? 'both_entry' : query.model;
  if ((scope !== 'extended' && scope !== 'original') ||
      (fees !== 'low' && fees !== 'base' && fees !== 'high') || !order.includes(model as Model)) return null;
  const chosen = model as Model;
  const reference = query.reference === undefined ? defaultReference[chosen] : query.reference;
  if (!order.includes(reference as Model) || reference === chosen) return null;
  const range = studyRanges[scope];
  const start = query.start === undefined ? range.start : query.start;
  const end = query.end === undefined ? range.end : query.end;
  if (!isCalendarDate(start) || !isCalendarDate(end) || start < range.start || end > range.end || start >= end) return null;
  return {scope, fees, model: chosen, reference: reference as Model, start, end};
}

export function studySummaryUrl(pick: Pick<StudyPick, 'scope'|'fees'>) {
  return apiUrl(studyEndpoint, {scope: pick.scope, fees: pick.fees});
}

export function studyEntriesUrl(pick: Pick<StudyPick, 'scope'|'fees'>) {
  return apiUrl(studyEndpoint + '-entries', {scope: pick.scope, fees: pick.fees});
}

export function studyDetailUrl(pick: StudyPick) {
  return apiUrl(studyEndpoint + '-detail', pick);
}

export function recoveryText(stats: EvidenceTotals, end: string) {
  if (!stats.drawdownPeak || !stats.drawdownLow) return '无回撤';
  if (stats.drawdownRecovery) {
    const delay = stats.troughToRecoverySessions;
    return stats.drawdownRecovery + ' 恢复前高' + (delay === null ? '' : '，谷底后 ' + delay + ' 个交易日');
  }
  const observed = stats.observedSinceTroughSessions;
  return '截至 ' + end + ' 未恢复' + (observed === null ? '' : '，谷底后已过 ' + observed + ' 个交易日');
}
