export const expansionAPI = '/api/v1/research/etf-expansion';
export const fundNames: Record<string, string> = {
  '510300':'沪深300', '513500':'标普500', '159920':'恒生指数', '511010':'5 年国债',
  '510500':'中证500', '512100':'中证1000', '510880':'上证红利', '513180':'恒生科技',
  '513100':'纳斯达克100', '511160':'1–3 年国债', '511130':'30 年国债', '518880':'黄金',
};
export const fundLabel = (code: string) => fundNames[code] ? `${fundNames[code]} · ${code}` : code;
export const sampleNames: Record<string,string> = {
  us_equity:'标普500与纳斯达克100', hk_equity:'恒生指数与恒生科技',
  government_duration:'短、中、长国债', requested:'自定义配比',
};

type Numeric = string | number;
export type Position = {
  code:string; name:string; quantity:Numeric; fair_value_cny:Numeric; reported_nav_pct:Numeric;
  nav_fraction:Numeric; market:string; disclosure_rank:number|null; role:string;
  government_issue?:{BOND_FULL:string; ISSUE_OWNER:string; END_DATE:string; residual_days:number};
};
export type Fund = {
  kind:'equity'|'government_bonds'|'gold'; net_assets_cny:Numeric;
  source:{
    path:string; url:string; sha256:string; published_date:string; captured_at_utc:string|null;
    requested_at?:string|null; received_at?:string|null;
  };
  positions:Position[]; disclosed_nav_fraction:Numeric; remaining_nav_fraction:Numeric;
  disclosure_nav_fraction_by_role:Record<string,Numeric>;
  industry_nav_fractions:Record<string,Numeric>; industry_classification:string|null;
  complementary_disclosure:{nested_fund?:{name:string; nav_fraction:Numeric; underlying_positions:null}};
};
type Exposure = {
  name:string; portfolio_fraction:Numeric;
  funds:Record<string,{securities:string[]; portfolio_fraction:Numeric}>;
};
export type Portfolio = {
  weights:Record<string,Numeric>; known_portfolio_fraction:Numeric; remaining_portfolio_fraction:Numeric;
  coverage_by_fund: Record<string,{weight:Numeric;disclosed_portfolio_fraction:Numeric;remaining_portfolio_fraction:Numeric}>;
  direct_positions: Record<string,Exposure>; repeated_across_funds:string[];
  disclosed_markets:Record<string,Numeric>;
  sector_contributions:Record<string,Record<string,Numeric>>;
};
export type Holdings = {
  as_of:string; period_end:string; published_date:string; earliest_as_of:string;
  observedAt?:string; readyAt?:string;
  funds:Record<string,Fund>; portfolios:Record<string,Portfolio>;
};
type StockMarketFractions = {directFraction:Numeric; namedFraction:Numeric; unnamedFraction:Numeric};
export const hongKongDisclosureSectors:Record<string,string> = {
  'Consumer Discretionary':'可选消费',
  'Information Technology':'信息技术',
  'Communication Services':'通信服务',
  'Consumer Staples':'必需消费',
  'Cash and Cash Equivalent':'现金及等价物',
};
export type PortfolioLookthrough = {
  weights:Record<string,Numeric>;
  assetCoverage:Record<string,{portfolioFraction:Numeric; byFund:Record<string,Numeric>}>;
  stockMarkets:Record<string,StockMarketFractions & {byFund:Record<string,StockMarketFractions>}>;
  industries:Record<string,{
    classification:string; name:string; portfolioFraction:Numeric; directStockFraction:Numeric;
    byFund:Record<string,Numeric>; fundClassifications?:Record<string,string>;
  }>;
  repeatedEntities:{
    knownExposure:Numeric; matchedLowerExposure:Numeric; companies:number; governmentIssues:number;
    fullOverlap:Numeric|null;
    items?:{id:string; name:string; kind:'company'|'government_issue'; portfolioFraction:Numeric;
      matchedLowerFraction:Numeric; byFund:Exposure['funds']}[];
  };
  nestedFundDisclosure?:{
    parentFund:string; nestedFund:string; periodEnd:string; checkedAt:string;
    wrapperPortfolioFraction:Numeric; knownCompaniesPortfolioFraction:Numeric;
    unallocatedCompaniesPortfolioFraction:Numeric; knownCompaniesInMultipleFunds:number;
    industriesByPortfolioFraction:Record<string,Numeric>; industryUnallocatedPortfolioFraction:Numeric;
    companies:{
      id:string; stockCode:string; name:string; nestedFundFraction:Numeric; nestedPortfolioFraction:Numeric;
      directByFund:Record<string,Numeric>; knownCombinedFraction:Numeric;
    }[];
    fullHoldings:null;
  };
};
export type LookthroughReport = {
  status:'verified'|'not_yet_available'; asOf:string; observedAt:string; periodEnd:string;
  readyAt:string|null; portfolios:Record<string,PortfolioLookthrough>;
};
type IndexSource = {url:string; requested_at_utc:string; status:number};
type IndexRow = {rank:number; ticker:string; name:string; weightPercent:Numeric};
export type IndexEvidence = {
  etf:string; index:string; status:string; weightDate:string|null; top10:IndexRow[]|null; sources:IndexSource[];
  sourceScope?:string;
};
export type IndexCoverage = {
  targetWeightDate:string; verifiedIndexes:number; requestedIndexes:number; indexes:Record<string,IndexEvidence>;
};
type Attempt = {
  id:string; phase:string; startedAt:string; scheduled:boolean; state:string; finishedAt?:string;
};
type ReviewState = 'collecting'|'awaiting_register'|'awaiting_seal'|'sealed';
export type ExpansionReviewStatus = {
  state:ReviewState; dueAt:string|null; sealedAt:string|null; reportSha256:string|null; manifestSha256:string|null;
};
export type ExpansionPeriod = {
  review:number; sessions:string[]; schedulePairs:number; reviewStatus?:ExpansionReviewStatus;
};
type PhaseState = {
  state:string; coverage:string|null; dueAt?:string|null; readyAt?:string|null; receipt?:string|null;
};
export type ExpansionCloseCheck = {
  threeSourceOhlc:boolean; receivedSources:string[];
  volume?:{status:string; shares?:number; tradedAmountCny?:string; reason?:string};
  catalog?:{status:string; count?:number; reason?:string};
  issues?:string[];
};
export type Admission = 'admitted'|'unreviewed'|'blocked';
export type ExpansionFundEvidence = {
  scheduledPrice:boolean|null; price:'scheduled'|'supplemental'|'missing'|'conflict'|'unknown';
  volume:string; catalog:string; noticeCount:number|null;
  registration:'pending'|'failed'|'unknown'|'rows_reported'|'query_empty'|'conflict';
  admission:Admission; reasons:string[]; admissionVersion?:string;
};
export type ExpansionDayEvidence = {
  fundCount:number; scheduledPrices:number; reconciledPrices:number;
  benchmarkAdmission:Admission; allAdmission:Admission; funds:Record<string,ExpansionFundEvidence>;
};
export type ExpansionSession = {
  day:string; phases:Record<'close'|'register',PhaseState>; evidence?:ExpansionDayEvidence;
};
export type PriceFollowup = {
  verifiedAt:string; scheduledAgreement:number; reconciledAgreement:number; funds:number; reportUrl:string;
  fundChecks:Record<string, {state:'matched'|'missing_sohu'|'blocked_conflict'}>;
};
export type RegisterChecks = {
  registrationVersion:number; szseRegisterState:string; absenceProvesNoSuspensions:boolean;
  targetedFundChecks:Record<string, {state:string; fullRowsOnDay?:number; targetedRowsOnDay?:number}>;
};
export type ScheduledSession = ExpansionSession & {
  closeChecks:Record<string,ExpansionCloseCheck>|null; priceFollowup?:PriceFollowup; registerChecks?:RegisterChecks|null;
};
type ReportAttempt = Attempt & {
  manifestSha256?:string; failedAttempts:string[]; requestCount?:number; retryCount?:number;
};
export type ExpansionReviewReport = {
  period:number; sessions:string[]; asOf:string;
  counts:{
    expectedSessions:number; scheduledPairs:number; closeCaptured:number; registerCaptured:number;
    completeMarketSessions:number; requestCount:number; failedRequests:number; retryRequests:number;
    manualAttempts:number; admittedSessions:number|null;
    completePriceSessions?:number; admittedBenchmarkSessions?:number; unknownAdmissionSessions?:number; blockedAdmissionSessions?:number;
  };
  funds:{
    code:string; name:string; threeSourceDays:number; catalogDays:number; volumeDays?:number;
    missingQuoteDays:string[]; missingCatalogDays:string[]; missingVolumeDays?:string[];
  }[];
  days:(ExpansionSession & {attempts:ReportAttempt[]; admission:string})[];
  research:{
    comparisonSha256:string|null; pairedCases:number; holdingsSha256:string|null;
    holdingsFunds:number; indexSha256:string|null; indexesVerified:number;
  };
};
export type ExpansionReviewResponse = ExpansionReviewStatus & {
  period:number; sessions:string[]; report?:ExpansionReviewReport|null;
};
export type CalendarPlan = {
  basis:'confirmed'|'awaiting_registration'|'not_started'; startDay:string|null; verifiedThrough:string;
  targetTradingDays:number; plannedSessions:string[]; awaitingCalendarDays:number|null;
  reviewTargets:{period:number; sessions:string[]; endDay:string|null; registerDueAt:string|null}[];
};
export type ExpansionStatus = {
  observedAt:string; firstScheduledDay:string|null; targetTradingDays:number; calendarVerifiedThrough:string;
  tradingDaysInWindow:number; scheduledPairs:number;
  weeklyPeriods:ExpansionPeriod[]; attemptsByDay:Record<string,Attempt[]>;
  sessionLedger?:ExpansionSession[];
  latestScheduledSession?:ScheduledSession|null;
  calendarPlan?:CalendarPlan;
};
export type WeightInput = {code:string; percent:string};

export function expansionUrl(resource: 'holdings'|'index'|'status'|'holdings-coverage'|'common-windows'|'lookthrough',
  asOf = '', weights = '', observedAt = '') {
  const query = new URLSearchParams();
  if (asOf) query.set('asOf', asOf);
  if (weights) query.set('weights', weights);
  if (observedAt) query.set('observedAt',observedAt);
  return expansionAPI + '/' + resource + (query.size ? '?' + query : '');
}

export function matchPortfolioLookthrough(
  report:LookthroughReport|undefined, holdings:Holdings|undefined, key:string,
) {
  if (report?.status!=='verified' || !holdings
      || report.asOf!==holdings.as_of || report.periodEnd!==holdings.period_end) return undefined;
  const portfolio = report.portfolios[key];
  const expected = holdings.portfolios[key]?.weights;
  if (!portfolio || !expected || Object.keys(portfolio.weights).length!==Object.keys(expected).length) return undefined;
  return Object.entries(expected).every(([code,weight])=>Number(portfolio.weights[code])===Number(weight))
    ? portfolio : undefined;
}

export const expansionReviewUrl = (period:number, asOf:string) =>
  expansionAPI+'/review?'+new URLSearchParams({period:String(period),asOf});
export const expansionDayUrl = (day:string, asOf:string) =>
  expansionAPI+'/day?'+new URLSearchParams({day,asOf});

export function verifiedReview(result:ExpansionReviewResponse, expected:ExpansionPeriod) {
  const state = expected.reviewStatus;
  const report = result.report;
  if (state?.state !== 'sealed' || result.state !== 'sealed' || !report
      || !state.reportSha256 || !state.manifestSha256
      || result.reportSha256 !== state.reportSha256 || result.manifestSha256 !== state.manifestSha256
      || result.period !== expected.review || report.period !== expected.review
      || result.sealedAt !== state.sealedAt || result.sessions.length !== expected.sessions.length
      || report.sessions.length !== expected.sessions.length || report.days.length !== expected.sessions.length
      || expected.sessions.some((day,i)=>result.sessions[i]!==day || report.sessions[i]!==day || report.days[i]?.day!==day))
    return undefined;
  return report;
}

const phaseLabels:Record<string,string> = {
  captured:'已收证据', upcoming:'未到时点', awaiting_receipt:'待回执', failed:'失败',
  unsealed:'待封存', not_captured:'缺采集回执', invalid_receipt:'回执完整性异常',
};
const admissionLabels:Record<string,string> = {
  admitted:'已准入', unreviewed:'待准入核验', blocked:'准入受阻',
};

export function expansionAdmissionLabel(state:string) {
  return admissionLabels[state] ?? '准入状态未知';
}

export function expansionPhaseLabel(phase:PhaseState) {
  return (phaseLabels[phase.state] ?? '待核验') + (phase.coverage==='partial' ? ' · 部分来源' : '');
}

export function encodeWeights(rows: WeightInput[], allowed: string[]) {
  const seen = new Set<string>();
  let total = 0;
  const weights = rows.map(({code, percent}) => {
    if (!allowed.includes(code)) throw Error('请选择每一行的基金。');
    if (seen.has(code)) throw Error('每只基金只能填写一次。');
    seen.add(code);
    if (!/^\d{1,3}(?:\.\d{1,4})?$/.test(percent)) throw Error('权重填百分比，最多保留 4 位小数。');
    const [whole, fraction = ''] = percent.split('.');
    const units = Number(whole) * 10_000 + Number(fraction.padEnd(4, '0'));
    if (units <= 0 || units > 1_000_000) throw Error('每只基金的权重须大于 0%，且不超过 100%。');
    total += units;
    const decimal = units === 1_000_000 ? '1' : '0.' + String(units).padStart(6, '0').replace(/0+$/, '');
    return `${code}:${decimal}`;
  });
  if (total !== 1_000_000) throw Error('所有基金的权重合计须为 100%。');
  return weights.sort().join(',');
}

export function comparableTopTen(fund: Fund, index: IndexEvidence|undefined, fundDate: string) {
  if (!index || index.status !== 'verified' || index.weightDate !== fundDate || !index.top10) return [];
  return index.top10.map(row => {
    const listed = fund.positions.filter(p => p.code === row.ticker);
    const fundFraction = listed.length ? listed.reduce((sum,p) => sum + Number(p.nav_fraction), 0) : null;
    return {...row, fundFraction};
  });
}

export function evidenceUrl(url: string) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' && !parsed.username && !parsed.password ? parsed.href : undefined;
  } catch {
    return undefined;
  }
}

const percentFormat = new Intl.NumberFormat('zh-CN', {style:'percent', minimumFractionDigits:2, maximumFractionDigits:2});
const amountFormat = new Intl.NumberFormat('zh-CN', {maximumFractionDigits:2});
export const fraction = (value: Numeric|null) => value === null ? '未知' : percentFormat.format(Number(value));
export const amount = (value: Numeric) => amountFormat.format(Number(value));
export const shanghaiClock = (value: string) =>
  new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false});
