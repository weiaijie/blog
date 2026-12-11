import {expansionAPI, fraction, fundLabel} from './etfExpansion.ts';

type Amount = string|number;
export type Horizon = 1|2;
export type Drawdown = {
  recovery:string|null; trough_to_recovery_sessions:number|null;
  observed_since_trough_sessions:number|null;
};
export type Period = {
  count:number; profitable?:number; reached?:number; worstPnl?:Amount;
  worstStart?:string; worstEnd?:string; maximumDrawdown?:Amount; drawdownWindow?:Drawdown;
};
export type Comparison = {
  name:string; reference:string; firstSession:string; lastSession:string; sessionCount:number;
  weights:{candidate:Record<string,string>;reference:Record<string,string>};
  periods:{candidate:Record<Horizon,Period>;reference:Record<Horizon,Period>};
  settings:{capitalCny:Amount;feeScenario:string;rebalance:string;annualTarget:Amount};
};
export type ComparisonReport = {
  through:string; comparisons:Comparison[]; waiting:string[]; provenance:{anchorVersion:string};
};
type Daily = {date:string; equity:Amount; drawdown:Amount};
export type WorstWindow = {
  comparison:string|{name:string}; duration:Horizon|string; start:string; end:string;
  lines:{candidate:Daily[];reference:Daily[]}; orders:{candidate:unknown[];reference:unknown[]};
};

const names:Record<string,string> = {
  csi_500:'中证500', csi_1000:'中证1000', sse_dividend:'上证红利',
  hang_seng_tech:'恒生科技', nasdaq_100:'纳斯达克100', short_government:'1–3 年国债',
  long_government:'30 年国债', gold:'黄金',
};
export const comparisonName = (name:string) => names[name] ?? name;
export const comparisonsEndpoint = expansionAPI+'/comparisons';
export const worstEndpoint = (name:string,years:Horizon) =>
  expansionAPI+'/worst-window?'+new URLSearchParams({case:name,years:String(years)});

export function describeAllocation(weights:Record<string,string>) {
  return Object.entries(weights).map(([code,value])=>{
    const [numerator,denominator='1'] = value.split('/');
    return fundLabel(code)+' '+fraction(Number(numerator)/Number(denominator));
  }).join('，');
}

export function recoveryLabel(drawdown:Drawdown|undefined) {
  if (!drawdown) return '未知';
  if (drawdown.recovery) return drawdown.recovery+
    (drawdown.trough_to_recovery_sessions === null ? '' : `（谷底后 ${drawdown.trough_to_recovery_sessions} 日）`);
  return drawdown.observed_since_trough_sessions === null
    ? '期末未恢复'
    : `期末未恢复（谷底后已观察 ${drawdown.observed_since_trough_sessions} 日）`;
}

export function matchesWorstWindow(window:WorstWindow, expected:Comparison, duration:Horizon) {
  const {worstStart,worstEnd} = expected.periods.candidate[duration];
  const name = typeof window.comparison === 'string' ? window.comparison : window.comparison?.name;
  if (name !== expected.name || Number(window.duration) !== duration || window.start !== worstStart || window.end !== worstEnd)
    return false;
  const {candidate,reference} = window.lines;
  if (candidate.length < 2 || candidate.length !== reference.length
    || candidate[0]?.date !== window.start || candidate.at(-1)?.date !== window.end)
    return false;
  return candidate.every((row,i)=> {
    const opposite = reference[i];
    return opposite?.date === row.date && (!i || candidate[i-1]!.date < row.date)
      && [row,opposite].every(point=>Number.isFinite(Number(point.equity)) && Number(point.equity)>0)
      && [row,opposite].every(point=>Number.isFinite(Number(point.drawdown)) && Number(point.drawdown)<=0);
  });
}
