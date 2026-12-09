<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { apiUrl } from '../domain';
import { getJson } from '../state';
import ObservationCalendar from './ObservationCalendar.vue';
import ObservationMonthly from './ObservationMonthly.vue';
import ObservationContinuity from './ObservationContinuity.vue';
import ObservationLabelEvidence, { type LabelEvidence, type LabelResults } from './ObservationLabelEvidence.vue';

type Issues = Record<string,string>;
type Source = {status:string; readyAt?:string|null; featureReadyAt?:string|null; issues?:Issues};
type Sources = {
  policy: Source & {candidateCount:number|null; reviewedCount:number|null};
  etf: Record<'510300'|'511010',Source>;
  market: {turnover:Source & {cny:string|null}; margin:Source & {balanceIdentity:{status:string; residualCny:string|null}|null}};
};
type Attempt = {
  id:string; phase:string; scheduled:boolean; startedAt:string; archivedAt:string;
  archiveSha256:string; qualified:boolean; sources:Sources|null; failedSources:string[];
  qualificationReason?:'scheduled_archive_not_eligible';
  qualificationEvidence?:{
    timer:{state:string;plannedAt:string|null;recordedTriggerAt:string|null};
    missingSources:string[]|null;
  };
};
type DecisionClock = {scheduledAt:string|null; deadline:string|null};
type TransportRecovery = {usedAttempt:string; retryAttempt:string; failedRequests:string[]; dependencyReadyAt:string[]};
type PolicyInterval = {
  endAt:string; complete:boolean; missingPolls:string[]; upcomingPolls:string[];
  pendingReviews:{slot:string; unreviewedRevisions:string[]; emptyCaptureUnchecked:boolean}[];
};
type PolicyCoverage = {
  eventCount:number|null; eventIds?:string[];
  coveredIntervals?:number; expectedIntervals?:number; intervals?:PolicyInterval[]; observedReviewedEventIds?:string[];
};
type DecisionAttempt = {
  id:string; status:string; startedAt?:string; archivedAt?:string; archiveSha256?:string;
  availableVariants?:Record<string,boolean>; featureGaps?:Record<string,string|null>; forecastProduced?:boolean;
  transportRecoveries?:Record<string,Record<string,TransportRecovery>>;
  policyCoverage?:PolicyCoverage;
};
type Decision = DecisionClock & {status:string; latest?:DecisionAttempt|null; attempts?:DecisionAttempt[]};
type LabelAttempt = {
  id:string; status:string; archivedAt?:string; readyAt?:string|null; archiveSha256?:string;
  gaps?:Record<string,string|{reason:string}>; results?:LabelResults|null; evidence?:LabelEvidence;
};
type LabelReadiness = {
  status:'checked'|'basis_unverified'; prices:{day:string;role:'anchor'|'holding';status:string;readyAt:string|null}[];
  holdingClosesVerified?:number; holdingClosesExpected?:number;
  versionConsistency?:{status:string; basisDay:string|null; checkedDays:number; conflicts:Record<string,string[]>};
  opening?:{status:string; receipts:unknown[]; matched:Record<string,string>; gaps:Record<string,string>};
};
type OutcomeLabel = {status:string; sessions:string[]; notBefore:string|null; readyAt:string|null;
  attempts?:LabelAttempt[]; inputReadiness?:LabelReadiness|null};
type FitProgress = {status:string; trainingDays:number};
type ModelProgress = {status:string; firstFoldStart?:string; fold:{start:string;end:string}|null;
  comparisons?:Record<string,FitProgress>; modelReceipt?:{modelSealedAt:string;archiveSha256:string}};
type Prediction = {status:string; trainingDays?:number; eventIds?:string[]; baseline?:number[]; expanded?:number[]};
type ForecastAttempt = {id:string; status:string; sealedAt?:string; reason?:string|null; archiveSha256?:string;
  comparisons?:Record<string,Prediction>; modelArchiveSha256?:string|null};
type Forecast = {status:string; deadline:string|null; readyAt:string|null; attempts?:ForecastAttempt[]};
type EvidenceRequest = {
  source:string; request:string|null; state:string; expectedDates:string[]; returnedDates:string[];
  rowCount:number|null; receivedAt:string|null; httpStatus:number|null;
};
type SourceEvidence = {archiveSha256:string; state:string; requests:EvidenceRequest[]};
type MissingCollectionWindow = {
  state:'awaiting_first_poll'|'awaiting_cutoff'|'missing_after_cutoff'|'cutoff_unknown';
  firstPollAt:string; cutoffAt:string|null;
};
type Day = {
  day:string; expected:boolean; status:string; archivedAttempts:number; latest:Attempt|null;
  missingCollectionWindow?:MissingCollectionWindow;
  issues:{id:string; status:string}[]; latestSourceEvidence?:SourceEvidence|null; decision:Decision; label:OutcomeLabel; forecast:Forecast; modelProgress?:ModelProgress;
};
type LabelQueueItem = {entryDay:string; notBefore:string; sessions:string[]; status:string};
type EvidenceGate = {pairs:number; folds:number;policyEvents:number};
type AssessmentGroup = {status:string; completedPairs:number|null; folds:number|null; policyEvents:number|null;
  shortfall:EvidenceGate|null; selectedWindows:number|null;matchedWindows:number|null; economicStatus?:string};
type MidtermReview = {
  cutoffAt:string;
  acquisition:{expected:number;qualified:number;missingCalendarYear:number|null};
  decisions:{eligibleInputDays:number;expected:number};
  labels:{ready:number;due:number};
  policy:{independentEventIds:string[]|null};
  comparisons:Record<string,{completedPairs:number;quarters:number;independentEvents:number}>;
};
type StudySchedule = {
  originOn:string; phase:'initial_training'|'out_of_sample'|'observation_period_elapsed';
  firstHoldoutOn:string; finalOn:string; calendarUpperBound:number|null;
  folds:{startOn:string;endBefore:string;verifiedCalendarDays:number|null;calendarComplete:boolean;
    missingCalendarYear:number|null}[];
};
type EvaluationProgress = {
  status:string; archiveState:string; assessedAt:string|null; verifiedAt:string|null; archiveSha256:string|null;
  archiveIssues:{unverified:number;pending:number}; originSinceArchive:boolean;
  thresholds:EvidenceGate; comparisons:Record<string,AssessmentGroup>; midtermReview?:MidtermReview|null;
  studySchedule?:StudySchedule|null;
};
type QualifiedEvidence = {
  session:string; archivedAt:string; archiveSha256:string; status:'verified'|'unverified';
  values:{
    etf:Record<string,{totalShares:string; unitNav:string; estimatedNetSubscriptionCny:string; featureReadyAt:string}>;
    policyCandidateCount:number;
    market:{turnoverCny:string; financingBuyShare:string; featureReadyAt:string;
      balanceIdentity:{status:string; residualCny:string|null}};
  }|null;
};
type PublicEvidence =
  | {status:'verified'; through:string; verifiedAt:string; batchCount:number; catalogUrl:string;
     readbackScope?:'catalog_manifests'|'complete_evidence_chain'; filesReadBack?:number}
  | {status:'awaiting_readback'|'unverified'|'unavailable'};
type Overview = {
  reportedAt:string; calendarUnknownYear:number|null; nextBefore:string|null;
  counts:{expected:number; archived:number; qualified:number; missing:number};
  missingCollectionCounts?:{awaiting:number;afterCutoff:number;cutoffUnknown:number};
  firstQualifiedArchive:{session:string; date:string; midtermOn:string; finalOn:string}|null;
  latestQualifiedEvidence?:QualifiedEvidence|null;
  publicEvidence?:PublicEvidence;
  sessions:Day[]; nextDecision:DecisionClock|null;
  decisionCounts:{expected:number; sealedOnTime:number; eligibleInputDays:number; gaps:number};
  labelCounts:{due:number; ready:number; gaps:number; holding:number; unknownCalendar:number};
  labelQueue?:{nextMaturity:LabelQueueItem|null; oldestPending:LabelQueueItem|null;
    latestReady?:(LabelQueueItem & {readyAt:string})|null};
  modelProgress:ModelProgress;
  evaluation:EvaluationProgress;
  forecastCounts:{due:number; sealedDays:number; gaps:number; sealedPairs:Record<string,number>;unknownCalendar:number};
};
const endpoint = '/api/v1/research/observation';
const evaluationEndpoint = endpoint+'/evaluation';
const trainingEndpoint = endpoint+'/training-coverage';
const sampleLedgerEndpoint = endpoint+'/sample-ledger';
type ArchiveReference = {archivedAt:string; archiveSha256:string};
type AnchorInputSource = {
  status:'verified'|'missing_at_decision'|'unverified'; usedArchive:ArchiveReference|null;
  receivedAt:string|null; retryArchive:ArchiveReference|null;
};
type SampleLedgerRow = {
  day:string; phase:string; collection:{status:string;firstQualified:{archivedAt:string}|null};
  anchorDay?:string|null; anchorQualification?:{qualifiedByReferenceTime:boolean|null;firstQualified?:ArchiveReference|null};
  anchorInputSources?:Record<string,AnchorInputSource>;
  inputClock?:{evidenceCutoff:string|null}; decision?:{status:string}; label?:{status:string;readyAt:string|null};
  forecast?:{status:string}; assessment?:Record<string,{reason:string|null}>;
};
type SampleLedger = {schemaVersion:number; asOf:string; status:string; rows:SampleLedgerRow[]};
type TrainingCoverage = {
  asOf:string; minimumTrainingDays:number; firstFoldStart?:string; checkedDecisionDays?:number;
  admittedBaselineDays?:number; comparisons:Record<string,{readyTrainingDays:number;remainingDays:number}>;
  calendarCapacity?: {
    knownThrough:string|null; missingCalendarYear:number|null; knownWindows:number;
    comparisons:Record<string,{sealedInputExclusions:number;maximumFromKnownWindows:number;minimumBeyondKnownWindows:number}>;
  };
};
const trainingCoverage = ref<TrainingCoverage>();
const trainingLoading = ref(false);
const trainingError = ref('');
const policyReviewEndpoint = endpoint+'/policy-review';
const policyQueueEndpoint = endpoint+'/policy-queue';
type PolicySourceFinding = {
  title:string; sourceUrl:string; sourceDirectoryUrls:string[]; evidenceUrl:string;
  publishedAt:string; bodyReceivedAt:string; recordedAt:string; effectiveOn?:string|null;
  classification?:'related_progress'|'public_consultation'; feedbackDeadline?:string|null;
  status:string; admittedToFrozenInput:boolean;
};
type PolicyQueue = {
  asOf:string; completeCaptures:number; reviewSummary:PolicyReview;
  pending:{revisionKey:string;title:string;url:string;receivedAt:string;appearances:number;previousVersions:string[];
    firstSeen:{captureStatus?:string}}[];
  emptyPending:unknown[]; incompleteCaptures:unknown[]; archiveIssues:unknown[];
  coverageAudit?: {
    findings:{decisionDay:string;title:string;sourceUrl:string;catalogArchivedAt:string;
      bodyReceivedAt:string;recordedAt:string;evidenceUrl:string;sealedPolicyEventCount:number}[];
    sourceFindings?:PolicySourceFinding[];
    invalidEvidence:number;
  };
};
const policyQueue = ref<PolicyQueue>();
type PolicyReview = {
  reviewedRevisions:number; independentEventIds:string[]; lastReviewAt:string|null;
  independentEvents?:{
    eventId:string;stage:string;revision:number;reviewedAt:string;
    sources:{url:string;title:string|null;sha256:string;capturedAt:string;role:string}[];
  }[];
  followups:{parentEventId:string;url:string;publishedAt:string;sha256:string;reviewedAt:string}[];
};
const policyReview = ref<PolicyReview>();
const policyStages:Record<string,string> = {
  deployment:'部署',details:'细则',implementation:'实施',progress:'进展',adjustment:'调整',
};
const policySourceClassifications = {
  related_progress:'既有行动进展',
  public_consultation:'公开征求意见',
};
const policyReviewBusy = ref(false);
const policyReviewError = ref('');
const policySourceFindings = computed(() => {
  const findings = policyQueue.value?.coverageAudit?.sourceFindings;
  if (policyReviewError.value || !Array.isArray(findings)) return [];
  return findings.filter(finding =>
    finding?.status==='verified_source_coverage_gap' && finding.admittedToFrozenInput===false);
});

const overview = ref<Overview>();
const publicAsOf = ref('');
const publicHistory = ref<Pick<Overview,'reportedAt'|'publicEvidence'>>();
const publicLoading = ref(false);
const publicError = ref('');
const publicResult = computed(() => (publicHistory.value ?? overview.value)?.publicEvidence);
const publicReportedAt = computed(() => (publicHistory.value ?? overview.value)?.reportedAt);
const selected = ref('');
const detail = ref<Day & {attempts:Attempt[]}>();
const detailReportedAt = ref('');
const loading = ref(false);
const detailLoading = ref(false);
const error = ref('');
const detailError = ref('');
const sampleLedger = ref<SampleLedger>();
const sampleLedgerLoading = ref(false);
const sampleLedgerError = ref('');
const sampleLedgerRow = computed(() => sampleLedger.value?.rows.find(row => row.day === detail.value?.day));
const sampleLedgerUrl = computed(() => detail.value && detailReportedAt.value
  ? apiUrl(sampleLedgerEndpoint,{day:detail.value.day,asOf:detailReportedAt.value}) : '');
const lifecycle = new AbortController();
async function loadTrainingCoverage(event:Event) {
  if (!(event.currentTarget as HTMLDetailsElement).open || !overview.value || trainingLoading.value) return;
  const asOf = overview.value.reportedAt;
  if (trainingCoverage.value && Date.parse(trainingCoverage.value.asOf) === Date.parse(asOf)) return;
  trainingLoading.value = true;
  trainingError.value = '';
  try {
    trainingCoverage.value = await getJson<TrainingCoverage>(apiUrl(trainingEndpoint,{asOf,calendarCapacity:'1'}),lifecycle.signal);
  } catch (error) {
    if (!lifecycle.signal.aborted) trainingError.value = (error as Error).message;
  } finally {
    trainingLoading.value = false;
  }
}
let detailRequest:AbortController|undefined;
let sampleLedgerRequest:AbortController|undefined;
const evidenceNames:Record<string,string> = {
  shares:'上交所 ETF 清算份额', huatai:'510300 管理人净值', guotai:'511010 管理人净值',
  margin:'上交所两融汇总', margin_detail:'上交所两融明细',
};
const evidenceStates:Record<string,string> = {
  not_requested:'未发出请求', response_unavailable:'未取得可用响应', empty_response:'返回零行',
  date_mismatch:'返回日期不全或不符', dates_present:'响应包含所需日期', unverified:'响应待核验',
};
const inputPriceStates:Record<string,string> = {
  before_close_check:'未到收盘核验时点', awaiting_publication:'等待核验发布', verified:'已核验发布',
  price_evidence_invalid:'行情证据未通过核验', anchor_version_conflict:'前收版本与盘前封存不符',
};
const inputVersionConflicts:Record<string,string> = {
  published_price_revision_or_missing_day:'收盘行情有修订或缺日',
  published_dividend_version_conflict:'当时已知的分红公告版本冲突',
};
const inputOpeningStates:Record<string,string> = {
  waiting_opening_evidence:'等待开盘取证', awaiting_price_reconciliation:'已取证，等待行情对账',
  opening_matched:'开盘证据已对账', opening_gaps:'开盘证据仍有缺口', opening_basis_unverified:'开盘对账依据待核验',
};
const openingMatches:Record<string,string> = {
  tradable:'开盘价和前收一致', blocked:'开盘受限', known_ex_dividend_day:'已核验除息日',
};
const phases:Record<string,string> = {
  qualified:'合格归档', complete:'完整归档', partial:'部分可用', failed:'采集失败',
  interrupted:'采集中断', missing:'未见采集', unverified:'归档待核验',
  pending_archive:'等待归档', not_scheduled:'非计划日', calendar_unknown:'日历待核验',
  awaiting_market_close:'等待收盘',
};
const missingCollectionStates:Record<MissingCollectionWindow['state'],string> = {
  awaiting_first_poll:'等待首次定时采集', awaiting_cutoff:'采集窗口未结束',
  missing_after_cutoff:'过截止未见归档', cutoff_unknown:'采集截止时间待核验',
};
function collectionStatus(day:Day) {
  return day.missingCollectionWindow
    ? missingCollectionStates[day.missingCollectionWindow.state]
    : phases[day.status] ?? day.status;
}
const decisionStates:Record<string,string> = {
  prelaunch:'封存启动前', not_scheduled:'休市', calendar_unknown:'日历待核验',
  pending:'待封存', pending_archive:'封存进行中', missing:'未见封存', incomplete:'封存未完成',
  unverified:'封存校验失败', missed_deadline:'超过截止', failed:'封存失败',
  missing_inputs:'基线缺输入', study_origin_pending:'已按时封存，待观察起点',
  eligible_inputs:'已按时封存，可入样候选',
};
const labelStates:Record<string,string> = {
  decision_ineligible:'暂无合格决策', calendar_unverified:'持有日历待核验',
  holding_period_incomplete:'持有期未满', mature_unsealed:'到期，待封存',
  pending_archive:'等待归档', unverified:'标签校验失败',
  evidence_missing:'证据缺失', evidence_complete:'标签已就绪',
};
const labelGaps:Record<string,string> = {
  opening_evidence_missing:'缺少开盘证据', opening_sources_conflict:'开盘证据冲突',
  opening_quote_differs_from_admitted_ohlc:'开盘快照与三源行情冲突',
  ex_dividend_timing_unverified:'除息时点待核验', opening_reference_change_unexplained:'开盘参考价变化待核验',
  price_evidence_invalid:'行情证据校验失败', price_evidence_not_ready:'行情证据未就绪',
  anchor_price_version_differs_from_sealed_decision:'前收盘版本与封存决策不一致',
  published_price_revision_or_missing_day:'已发布行情缺日或发生修订',
  published_dividend_version_conflict:'分红证据版本冲突',
};
const modelStates:Record<string,string> = {
  observation_origin_pending:'等待首个合格归档', training_accumulation:'积累训练样本',
  awaiting_model:'等待该折模型封存', model_verified:'该折模型已就绪',
  model_unverified:'模型归档校验失败', insufficient_training:'训练样本不足',
  observation_ended:'已至观察期末', fitted:'已拟合',
};
const forecastStates:Record<string,string> = {
  ...modelStates, not_scheduled:'无预测安排', calendar_unverified:'预测日历待核验',
  holding_window_crosses_fold:'持有期跨折', pending:'等待截止', pending_archive:'等待归档',
  incomplete:'归档未完成', missing:'未见封存', unverified:'预测核验失败',
  no_prediction:'未产出预测', sealed_predictions:'预测已按时封存', missed_deadline:'归档超过截止',
  outside_scheduled_cutoff:'错过计划时点', model_not_ready:'当时模型未就绪',
  evidence_unavailable:'证据待核验', decision_missing:'缺当日决策',
  decision_missing_inputs:'决策输入不齐', decision_study_origin_pending:'当时观察期尚未起算',
  inputs_missing:'扩展输入不齐', policy_event_previously_seen:'政策事件已在训练或先前折使用',
  predicted:'已计算预测',
};
const evaluationStates:Record<string,string> = {
  observation_origin_pending:'等待首个合格归档', awaiting_evaluation:'等待评估任务封存',
  observation_in_progress:'观察期间，累计覆盖证据', evaluation_available:'已至评估阶段',
  final_labels_pending:'等待五日标签', final_evidence_unverified:'评估证据待核验',
  economic_evidence_unverified:'经济对照证据待核验', calendar_unverified:'交易日历待核验',
  insufficient_samples:'样本不足', improved:'达到主要检验的改善标准', not_established:'尚未达到改善标准',
  uncertain:'区间无法确定', exploratory:'探索性结果',
};
const samplePhases:Record<string,string> = {
  prelaunch:'正式封存开始前', initial_training:'初期训练', out_of_sample:'样本外评估阶段',
  window_outside_fold:'持有窗口跨折', calendar_unverified:'研究日历待核验',
};
function sampleAssessmentLabel(reason:string|null) {
  if (reason === null) return '已纳入配对评估';
  if (reason === 'label_outcome_unverified') return '标签结果待核验';
  if (reason === 'decision_unverified') return decisionStates.unverified;
  if (reason.startsWith('label_')) return labelStates[reason.slice('label_'.length)] ?? reason;
  return forecastStates[reason.replace(/^forecast_/,'')] ?? reason;
}
const metricProgress = (value:number|null, goal:number) => value===null ? '待核验' : value+' / '+goal;
const labelGap = (code:string|{reason:string}) => {
  const key=typeof code==='string' ? code : code.reason;
  return labelGaps[key] ?? key;
};
const percent = (value:string|number) => Number(value).toLocaleString('zh-CN',{style:'percent',maximumFractionDigits:3});
const variants:Record<string,string> = {
  baseline:'量价基线', policy:'加入政策', etf:'加入 ETF 份额净值', margin:'加入两融', combined:'全量增量',
};
const recoveryNames:Record<string,string> = {
  '510300':'沪深300 ETF 份额净值','511010':'国债 ETF 份额净值',
  turnover:'沪市成交额',margin:'沪市股票融资买入占比',
};
const featureNames:Record<string,string> = {
  stockReturn5:'股票 ETF 五日收益', stockReturn20:'股票 ETF 二十日收益', stockVol20:'股票 ETF 波动',
  bondReturn5:'国债 ETF 五日收益', bondReturn20:'国债 ETF 二十日收益', bondVol20:'国债 ETF 波动',
  turnover20:'沪市成交强度', policyActiveCount:'政策事件数', stockShareFlow:'510300 份额净值',
  bondShareFlow:'511010 份额净值', stockFinancingBuyShare:'沪市融资买入占比',
};
const gapReasons:Record<string,string> = {
  archive_missing:'未找到来源归档', archive_not_ready:'来源归档晚于读取时点',
  archive_proof_invalid:'来源归档校验失败', attempt_not_verified:'采集核验未完成',
  price_publication_or_matching_closes_not_ready:'同日行情或复权证据待核验',
  price_publication_proof_invalid:'行情凭证校验失败', required_turnover_not_ready:'成交额窗口缺日',
  warmup_proof_invalid:'成交额历史凭证校验失败', same_valuation_day_basis_missing:'同估值日证据未齐',
  matched_margin_basis_missing:'同口径两融证据未齐', five_decision_intervals_without_certified_review:'五个政策区间覆盖未齐',
  policy_review_proof_invalid:'政策审核凭证校验失败',
};
const sourceStates:Record<string,string> = {
  archived:'已归档', verified:'已核验', verified_estimate:'可估算',
  coverage_incomplete:'覆盖不完整', unknown:'待补证', unknown_at_cutoff:'当时不可用',
};
const time = (value?:string|null) => value ? new Date(value).toLocaleString('zh-CN',{
  timeZone:'Asia/Shanghai',hour12:false,
}) : '未就绪';
const label = (value?:Source) => value ? sourceStates[value.status] ?? value.status : '—';
const reason = (key:string) => {
  if (key.startsWith('shares_')) return '清算份额';
  if (key.startsWith('nav_')) return '单位净值';
  if (key.startsWith('catalog_')) return '折算或币种口径';
  return ({margin:'相邻交易日两融汇总未齐',gov_list:'中国政府网索引',csrc_home:'证监会索引'} as Record<string,string>)[key];
};
const attemptTimerLabels:Record<string,string> = {
  manager_clock_unavailable:'定时器时钟证据未取得',
  scheduled_slot_unverified:'定时计划或启动时点未通过核验',
};
const attemptSourceLabels:Record<string,string> = {
  policy:'政策原文','510300':'510300 份额净值','511010':'511010 份额净值',turnover:'沪市成交',margin:'沪市两融',
};
const missing = (source?:Source) => [...new Set(Object.entries(source?.issues ?? {})
  .map(([key,message])=>reason(key) ?? message))].join('、');
const turnover = (value:string|null) => value===null ? '' : (Number(value)/1e8).toLocaleString('zh-CN',{
  maximumFractionDigits:2,
})+' 亿元';
const displayNumber = (value:string) => Number(value).toLocaleString('zh-CN',{maximumFractionDigits:6});

async function refreshPolicyReview() {
  if (policyReviewBusy.value) return;
  policyReviewBusy.value = true;
  policyReviewError.value = '';
  try {
    const pending = await getJson<PolicyQueue>(policyQueueEndpoint,lifecycle.signal);
    policyQueue.value = pending;
    policyReview.value = pending.reviewSummary;
  } catch (error) {
    if (!lifecycle.signal.aborted) policyReviewError.value = (error as Error).message;
  } finally {
    policyReviewBusy.value = false;
  }
}

function loadPolicyReview(event: Event) {
  if ((event.currentTarget as HTMLDetailsElement).open) void refreshPolicyReview();
}

async function load(before?:string) {
  loading.value = true;
  error.value = '';
  try {
    const result = await getJson<Overview>(apiUrl(endpoint,before ? {before} : {}),lifecycle.signal);
    overview.value = before && overview.value
      ? {...result,sessions:[...overview.value.sessions,...result.sessions]} : result;
    if (!before && selected.value) void openDay(selected.value);
  } catch (problem) {
    if (!lifecycle.signal.aborted) error.value = (problem as Error).message;
  } finally {
    loading.value = false;
  }
}
async function loadPublicHistory() {
  if (!publicAsOf.value || publicLoading.value) return;
  publicLoading.value = true;
  publicError.value = '';
  try {
    publicHistory.value = await getJson<Pick<Overview,'reportedAt'|'publicEvidence'>>(
      apiUrl(endpoint,{asOf:publicAsOf.value+'+08:00'}),lifecycle.signal,
    );
  } catch (problem) {
    if (!lifecycle.signal.aborted) publicError.value = (problem as Error).message;
  } finally {
    publicLoading.value = false;
  }
}
function resetPublicHistory() {
  publicAsOf.value = '';
  publicHistory.value = undefined;
  publicError.value = '';
}
const labelDetail = ref<HTMLElement>();
async function openLabelDay(day:string) {
  await openDay(day);
  await nextTick();
  if (selected.value === day) labelDetail.value?.focus();
}

async function openDay(day:string) {
  detailRequest?.abort();
  sampleLedgerRequest?.abort();
  sampleLedgerRequest = undefined;
  sampleLedger.value = undefined;
  sampleLedgerLoading.value = false;
  sampleLedgerError.value = '';
  const request = new AbortController();
  detailRequest = request;
  selected.value = day;
  detail.value = undefined;
  detailReportedAt.value = '';
  detailLoading.value = true;
  detailError.value = '';
  try {
    const result = await getJson<{reportedAt?:string;session:Day & {attempts:Attempt[]}}>(
      apiUrl(endpoint,{day}),request.signal,
    );
    if (detailRequest===request) {
      detailReportedAt.value = result.reportedAt ?? '';
      detail.value = result.session;
    }
  } catch (problem) {
    if (!request.signal.aborted) detailError.value = (problem as Error).message;
  } finally {
    if (detailRequest===request) detailLoading.value = false;
  }
}

async function loadSampleLedger(event:Event) {
  const url = sampleLedgerUrl.value;
  if (!(event.currentTarget as HTMLDetailsElement).open || !url || sampleLedger.value || sampleLedgerLoading.value) return;
  const request = new AbortController();
  sampleLedgerRequest = request;
  sampleLedgerLoading.value = true;
  sampleLedgerError.value = '';
  try {
    const result = await getJson<SampleLedger>(url,request.signal);
    if (result.schemaVersion !== 1 || !Array.isArray(result.rows)) throw Error('样本台账响应待核验。');
    if (sampleLedgerRequest===request) sampleLedger.value = result;
  } catch (problem) {
    if (sampleLedgerRequest===request && !request.signal.aborted) sampleLedgerError.value = (problem as Error).message;
  } finally {
    if (sampleLedgerRequest===request) sampleLedgerLoading.value = false;
  }
}

onMounted(()=>load());
onBeforeUnmount(()=>{lifecycle.abort();detailRequest?.abort();sampleLedgerRequest?.abort();});
</script>

<template>
  <section class="panel" aria-labelledby="coverage-title">
    <div class="section-head coverage-head">
      <div>
        <h2 id="coverage-title">前瞻数据覆盖</h2>
        <p class="muted" v-if="overview">北京时间 {{time(overview.reportedAt)}} 核对</p>
      </div>
      <div class="coverage-actions">
        <el-button :loading="loading" @click="load()">刷新覆盖</el-button>
        <a :href="endpoint" target="_blank" rel="noopener">Agent 覆盖 JSON ↗</a>
      </div>
    </div>
    <p v-if="loading && !overview" role="status">正在核对日级归档…</p>
    <el-alert v-if="error" :title="error" type="error" :closable="false"/>
    <div v-if="overview">
      <p v-if="overview.firstQualifiedArchive" class="milestone">
        观察期自 <strong>{{overview.firstQualifiedArchive.date}}</strong> 起算，
        6 个月复盘 {{overview.firstQualifiedArchive.midtermOn}}，
        12 个月结题 {{overview.firstQualifiedArchive.finalOn}}。
      </p>
      <p v-else class="milestone"><strong>观察期尚未起算</strong> · 等待首个完整的定时归档通过核验。</p>
      <dl class="coverage-counts">
        <div><dt>应采交易日</dt><dd>{{overview.counts.expected}}</dd></div>
        <div><dt>已有归档</dt><dd>{{overview.counts.archived}}</dd></div>
        <div><dt>合格归档</dt><dd>{{overview.counts.qualified}}</dd></div>
        <template v-if="overview.missingCollectionCounts">
          <div><dt>窗口内未见归档</dt><dd>{{overview.missingCollectionCounts.awaiting}}</dd></div>
          <div><dt>过截止未见归档</dt><dd>{{overview.missingCollectionCounts.afterCutoff}}</dd></div>
          <div v-if="overview.missingCollectionCounts.cutoffUnknown">
            <dt>截止时间待核验</dt><dd>{{overview.missingCollectionCounts.cutoffUnknown}}</dd>
          </div>
        </template>
        <div v-else><dt>未见采集</dt><dd>{{overview.counts.missing}}</dd></div>
      </dl>
      <section v-if="overview.latestQualifiedEvidence" class="decision-summary" aria-labelledby="latest-evidence-title">
        <div class="section-head coverage-head">
          <div>
            <h3 id="latest-evidence-title">最新合格采集 · {{overview.latestQualifiedEvidence.session}}</h3>
            <p class="muted">归档核验 {{time(overview.latestQualifiedEvidence.archivedAt)}}（北京时间）</p>
          </div>
          <a :href="apiUrl(endpoint,{asOf:overview.reportedAt})" target="_blank" rel="noopener">Agent 同时点 JSON ↗</a>
        </div>
        <template v-if="overview.latestQualifiedEvidence.values">
          <dl class="attempt-sources">
            <div v-for="(fund,symbol) in overview.latestQualifiedEvidence.values.etf" :key="symbol">
              <dt>{{symbol}} 份额净值</dt>
              <dd>
                {{displayNumber(fund.totalShares)}} 份 · {{displayNumber(fund.unitNav)}} 元
                <small>估算净申购 {{displayNumber(fund.estimatedNetSubscriptionCny)}} 元</small>
              </dd>
            </div>
            <div>
              <dt>沪市主板 A 股与科创板</dt>
              <dd>
                成交 {{turnover(overview.latestQualifiedEvidence.values.market.turnoverCny)}}
                <small>股票融资买入占比 {{percent(overview.latestQualifiedEvidence.values.market.financingBuyShare)}}</small>
                <small v-if="overview.latestQualifiedEvidence.values.market.balanceIdentity.status==='mismatch'">
                  两融余额对账差额 {{overview.latestQualifiedEvidence.values.market.balanceIdentity.residualCny}} 元
                </small>
              </dd>
            </div>
            <div>
              <dt>政策原文</dt>
              <dd>本次采集候选 {{overview.latestQualifiedEvidence.values.policyCandidateCount}} 条</dd>
            </div>
          </dl>
        </template>
        <p v-else role="status">来源文件复验失败，数值待核验。</p>
      </section>
      <section v-if="publicResult" class="decision-summary" aria-labelledby="public-evidence-title">
        <div class="section-head coverage-head">
          <div>
            <h3 id="public-evidence-title">GitHub 公开证据</h3>
            <p v-if="publicHistory" class="muted">回看时点 {{time(publicReportedAt)}}（北京时间）</p>
            <template v-if="publicResult.status==='verified'">
              <p>证据截止 <strong>{{time(publicResult.through)}}</strong>（北京时间） · {{publicResult.batchCount}} 批</p>
              <p class="muted">GitHub 读回复核 {{time(publicResult.verifiedAt)}}（北京时间）</p>
              <p v-if="publicResult.readbackScope==='catalog_manifests'" class="muted">
                已核对 {{publicResult.filesReadBack?.toLocaleString('zh-CN')}} 个目录、清单、索引与批次回执文件
              </p>
              <p v-else-if="publicResult.readbackScope==='complete_evidence_chain'" class="muted">
                已核对 {{publicResult.filesReadBack?.toLocaleString('zh-CN')}} 个文件，包含归档原件
              </p>
            </template>
            <p v-else class="muted">
              {{publicResult.status==='unverified' ? '公开批次校验失败，截止时间待确认。' : '当前时点没有已核对的公开截止。'}}
            </p>
          </div>
          <div class="coverage-actions">
            <a v-if="publicResult.status==='verified'" :href="publicResult.catalogUrl"
               target="_blank" rel="noopener">查看批次目录 ↗</a>
            <a v-if="publicReportedAt" :href="apiUrl(endpoint,{asOf:publicReportedAt})"
               target="_blank" rel="noopener">Agent 同时点公开证据 ↗</a>
          </div>
        </div>
        <form class="coverage-actions" @submit.prevent="loadPublicHistory">
          <label for="public-readback-asof">读回回看时间（北京时间）</label>
          <input id="public-readback-asof" v-model="publicAsOf" type="datetime-local" step="1" :disabled="publicLoading">
          <el-button native-type="submit" :loading="publicLoading" :disabled="!publicAsOf">回看公开证据</el-button>
          <el-button v-if="publicHistory" :disabled="publicLoading" @click="resetPublicHistory">返回当前</el-button>
        </form>
        <p v-if="publicError" role="alert">{{publicError}}</p>
      </section>
      <section class="decision-summary" aria-labelledby="decision-title">
        <div class="section-head coverage-head">
          <div>
            <h3 id="decision-title">08:55 决策封存</h3>
            <p v-if="overview.nextDecision" class="muted">下次启动 {{time(overview.nextDecision.scheduledAt)}}（北京时间）</p>
            <p v-else class="muted">下一次启动等待交易日历核验。</p>
          </div>
        </div>
        <dl class="coverage-counts">
          <div><dt>已到截止</dt><dd>{{overview.decisionCounts.expected}}</dd></div>
          <div><dt>按时封存</dt><dd>{{overview.decisionCounts.sealedOnTime}}</dd></div>
          <div><dt>可入样候选</dt><dd>{{overview.decisionCounts.eligibleInputDays}}</dd></div>
          <div><dt>封存缺口</dt><dd>{{overview.decisionCounts.gaps}}</dd></div>
        </dl>
        <p class="muted">可入样候选需等待五交易日收益与回撤标签核验。</p>
      </section>
      <section class="decision-summary" aria-labelledby="label-title">
        <h3 id="label-title">五交易日标签</h3>
        <dl class="coverage-counts">
          <div><dt>持有期未满</dt><dd>{{overview.labelCounts.holding}}</dd></div>
          <div><dt>到期窗口</dt><dd>{{overview.labelCounts.due}}</dd></div>
          <div><dt>标签已就绪</dt><dd>{{overview.labelCounts.ready}}</dd></div>
          <div><dt>到期缺口</dt><dd>{{overview.labelCounts.gaps}}</dd></div>
        </dl>
        <p v-if="overview.labelQueue?.nextMaturity" class="muted">
          下一次到期 {{time(overview.labelQueue.nextMaturity.notBefore)}}（北京时间）
          · <button type="button" class="date-button" @click="openLabelDay(overview.labelQueue.nextMaturity.entryDay)">
            {{overview.labelQueue.nextMaturity.entryDay}} 标签明细</button>
        </p>
        <p v-if="overview.labelQueue?.oldestPending" class="muted">
          最早到期待核验 · <button type="button" class="date-button" @click="openLabelDay(overview.labelQueue.oldestPending.entryDay)">
            {{overview.labelQueue.oldestPending.entryDay}} 标签明细</button>
          · {{labelStates[overview.labelQueue.oldestPending.status] ?? overview.labelQueue.oldestPending.status}}
        </p>
        <p v-if="overview.labelQueue?.latestReady" class="muted">
          最近就绪 {{time(overview.labelQueue.latestReady.readyAt)}} ·
          <button type="button" class="date-button" @click="openLabelDay(overview.labelQueue.latestReady.entryDay)">
            {{overview.labelQueue.latestReady.entryDay}} 标签明细</button>
        </p>
        <p v-if="overview.labelCounts.unknownCalendar" class="muted">另有 {{overview.labelCounts.unknownCalendar}} 个候选窗口待核验交易日历。</p>
      </section>
      <section class="decision-summary" aria-labelledby="forecast-title">
        <h3 id="forecast-title">训练与预测</h3>
        <p>{{modelStates[overview.modelProgress.status] ?? overview.modelProgress.status}}
          <span v-if="overview.modelProgress.firstFoldStart"> · 首折 {{overview.modelProgress.firstFoldStart}}</span>
          <span v-if="overview.modelProgress.fold"> · {{overview.modelProgress.fold.start}} 至 {{overview.modelProgress.fold.end}} 前</span>
          <span v-if="overview.modelProgress.modelReceipt"> · 模型封存 {{time(overview.modelProgress.modelReceipt.modelSealedAt)}}</span>
        </p>
        <dl class="coverage-counts">
          <div><dt>应预测日</dt><dd>{{overview.forecastCounts.due}}</dd></div>
          <div><dt>按时封存日</dt><dd>{{overview.forecastCounts.sealedDays}}</dd></div>
          <div><dt>预测缺口</dt><dd>{{overview.forecastCounts.gaps}}</dd></div>
        </dl>
        <dl v-if="overview.modelProgress.comparisons || overview.forecastCounts.sealedDays" class="attempt-sources">
          <div v-for="(pairs,name) in overview.forecastCounts.sealedPairs" :key="name">
            <dt>{{variants[name] ?? name}}</dt>
            <dd v-if="overview.modelProgress.comparisons?.[name]">
              {{modelStates[overview.modelProgress.comparisons[name].status] ?? overview.modelProgress.comparisons[name].status}}
              · 训练 {{overview.modelProgress.comparisons[name].trainingDays}} 行
            </dd>
            <dd>已封存 {{pairs}} 对</dd>
          </div>
        </dl>
        <p v-if="overview.forecastCounts.unknownCalendar" class="muted">
          {{overview.forecastCounts.unknownCalendar}} 个预测日期仍待核验交易日历。
        </p>
        <details class="receipt" @toggle="loadTrainingCoverage">
          <summary>首折训练准入进度</summary>
          <p v-if="trainingLoading" role="status">核对已封存的盘前输入和五日标签…</p>
          <p v-else-if="trainingError" role="alert">{{trainingError}}</p>
          <template v-else-if="trainingCoverage?.firstFoldStart">
            <p>已核对 {{trainingCoverage.checkedDecisionDays}} 个到点决策日 ·
              {{trainingCoverage.admittedBaselineDays}} 个日期的基础输入和五日标签均齐全。</p>
            <p v-if="trainingCoverage.calendarCapacity">
              已核验日历至 {{trainingCoverage.calendarCapacity.knownThrough ?? '未知'}}，
              可排定 {{trainingCoverage.calendarCapacity.knownWindows}} 个完整五日窗口。
              <template v-if="trainingCoverage.calendarCapacity.missingCalendarYear">
                {{trainingCoverage.calendarCapacity.missingCalendarYear}} 年交易日历待核验。
              </template>
            </p>
            <dl class="attempt-sources">
              <div v-for="(group,name) in trainingCoverage.comparisons" :key="name">
                <dt>{{variants[name] ?? name}}</dt>
                <dd>{{group.readyTrainingDays}} / {{trainingCoverage.minimumTrainingDays}} 日</dd>
                <template v-if="trainingCoverage.calendarCapacity?.comparisons[name]">
                  <dd>已知窗口最多 {{trainingCoverage.calendarCapacity.comparisons[name].maximumFromKnownWindows}} 日</dd>
                  <dd v-if="trainingCoverage.calendarCapacity.comparisons[name].sealedInputExclusions">
                    {{trainingCoverage.calendarCapacity.comparisons[name].sealedInputExclusions}} 日已封存缺必要输入
                  </dd>
                  <dd v-if="trainingCoverage.calendarCapacity.missingCalendarYear">
                    已知窗口之外至少还需 {{trainingCoverage.calendarCapacity.comparisons[name].minimumBeyondKnownWindows}} 日
                  </dd>
                </template>
              </div>
            </dl>
            <p class="muted">按 {{time(trainingCoverage.asOf)}} 的归档统计，首折 {{trainingCoverage.firstFoldStart}}。</p>
          </template>
          <p v-else-if="trainingCoverage">等待首个合格研究归档。</p>
          <a :href="apiUrl(trainingEndpoint,{asOf:overview.reportedAt,calendarCapacity:'1'})" target="_blank" rel="noopener">Agent 同时点训练准入 JSON ↗</a>
        </details>
      </section>
      <section class="decision-summary" aria-labelledby="evaluation-title">
        <div class="section-head coverage-head">
          <div>
            <h3 id="evaluation-title">样本外评估</h3>
            <p>{{evaluationStates[overview.evaluation.status] ?? overview.evaluation.status}}</p>
          </div>
          <a :href="apiUrl(evaluationEndpoint,overview.evaluation.archiveSha256 ? {archive:overview.evaluation.archiveSha256} : {})"
            target="_blank" rel="noopener">查看评估 JSON ↗</a>
        </div>
        <p class="muted" v-if="overview.evaluation.assessedAt">
          评估时点 {{time(overview.evaluation.assessedAt)}} · 归档核验 {{time(overview.evaluation.verifiedAt)}}
        </p>
        <p class="muted" v-else>{{overview.evaluation.archiveState==='unverified' ? '评估归档校验未通过' : '等待首份定时评估归档'}}</p>
        <p v-if="overview.evaluation.originSinceArchive" class="muted">观察期已起算，表内保留上一次归档时的结果。</p>
        <p v-if="overview.evaluation.archiveIssues.unverified || overview.evaluation.archiveIssues.pending" class="muted">
          {{overview.evaluation.archiveIssues.unverified}} 份未通过核验 · {{overview.evaluation.archiveIssues.pending}} 份等待归档。
        </p>
        <p v-if="overview.evaluation.studySchedule?.phase==='initial_training'">
          {{overview.evaluation.studySchedule.originOn}} 起积累初期训练样本。
          首个样本外区间从 {{overview.evaluation.studySchedule.firstHoldoutOn}} 起。
        </p>
        <details v-if="overview.evaluation.studySchedule" class="decision-summary">
          <summary>样本外区间与交易日历</summary>
          <div class="table-scroll" tabindex="0" aria-label="样本外区间与交易日历">
            <table class="coverage-table">
              <thead><tr><th scope="col">区间开始</th><th scope="col">区间截止日前</th><th scope="col">日历可用窗口</th></tr></thead>
              <tbody><tr v-for="fold in overview.evaluation.studySchedule.folds" :key="fold.startOn">
                <th scope="row">{{fold.startOn}}</th><td>{{fold.endBefore}}</td>
                <td v-if="fold.calendarComplete">{{fold.verifiedCalendarDays}} 日</td>
                <td v-else-if="fold.missingCalendarYear">
                  {{fold.missingCalendarYear}} 年交易日历待核验
                  <small v-if="fold.verifiedCalendarDays">已有 {{fold.verifiedCalendarDays}} 日可核验</small>
                </td>
                <td v-else>等待评估核验</td>
              </tr></tbody>
            </table>
          </div>
          <p class="muted" v-if="overview.evaluation.studySchedule.calendarUpperBound!==null">
            日历最多容纳 {{overview.evaluation.studySchedule.calendarUpperBound}} 个可配对日期，实际数量以已封存配对为准。
          </p>
        </details>
        <details v-if="overview.evaluation.midtermReview" class="decision-summary">
          <summary>6 个月中期复盘</summary>
          <p>证据截止 {{time(overview.evaluation.midtermReview.cutoffAt)}}</p>
          <p>合格归档 {{overview.evaluation.midtermReview.acquisition.qualified}} / {{overview.evaluation.midtermReview.acquisition.expected}} 日
            · 决策入样 {{overview.evaluation.midtermReview.decisions.eligibleInputDays}} / {{overview.evaluation.midtermReview.decisions.expected}} 日
            · 五日标签 {{overview.evaluation.midtermReview.labels.ready}} / {{overview.evaluation.midtermReview.labels.due}} 份</p>
          <p>期间新增独立政策事件 {{overview.evaluation.midtermReview.policy.independentEventIds?.length ?? '待核验'}}</p>
          <ul class="decision-gaps">
            <li v-for="(group,name) in overview.evaluation.midtermReview.comparisons" :key="name">
              {{variants[name] ?? name}} · {{group.completedPairs}} 个配对日 · {{group.quarters}} 个样本外季度
            </li>
          </ul>
          <p v-if="overview.evaluation.midtermReview.acquisition.missingCalendarYear" class="muted">
            {{overview.evaluation.midtermReview.acquisition.missingCalendarYear}} 年日历待核验，当前统计覆盖已确认日期。</p>
        </details>
        <div class="table-scroll" tabindex="0" aria-label="各组评估门槛">
          <table class="coverage-table">
            <thead><tr><th scope="col">比较</th><th scope="col">状态</th><th scope="col">已配对日期</th>
              <th scope="col">覆盖折</th><th scope="col">独立政策事件</th><th scope="col">经济对照窗口</th></tr></thead>
            <tbody>
              <tr v-for="(group,name) in overview.evaluation.comparisons" :key="name">
                <th scope="row">{{variants[name] ?? name}}</th>
                <td>{{evaluationStates[group.status] ?? group.status}}</td>
                <td>{{metricProgress(group.completedPairs,overview.evaluation.thresholds.pairs)}}
                  <small v-if="group.shortfall?.pairs">还差 {{group.shortfall.pairs}} 日</small>
                </td>
                <td>{{metricProgress(group.folds,overview.evaluation.thresholds.folds)}}
                  <small v-if="group.shortfall?.folds">还差 {{group.shortfall.folds}} 折</small>
                </td>
                <td>{{name==='policy' || name==='combined' ? metricProgress(group.policyEvents,overview.evaluation.thresholds.policyEvents) : '—'}}
                  <small v-if="group.shortfall?.policyEvents">还差 {{group.shortfall.policyEvents}} 个</small>
                </td>
                <td>{{group.selectedWindows===null ? '待核验' : metricProgress(group.matchedWindows,group.selectedWindows)}}
                  <small v-if="group.economicStatus">{{evaluationStates[group.economicStatus] ?? group.economicStatus}}</small>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <details class="decision-summary policy-review" @toggle="loadPolicyReview">
        <summary>政策审核与关联公告</summary>
        <p v-if="policyReviewBusy" role="status">核对政策审核记录…</p>
        <p v-if="policyReviewError" role="alert">{{policyReviewError}}</p>
        <p v-if="policyReview">已审核 {{policyReview.reviewedRevisions}} 个版本 ·
          {{policyReview.independentEventIds.length}} 个独立事件 · {{policyReview.followups.length}} 条关联公告</p>
        <p v-if="policyReview?.lastReviewAt" class="muted">最近审核 {{time(policyReview.lastReviewAt)}}</p>
        <details v-if="policyReview?.independentEvents?.length" class="receipt">
          <summary>独立事件的原文依据</summary>
          <ul class="decision-gaps">
            <li v-for="event in policyReview.independentEvents" :key="event.eventId">
              <strong>{{event.sources[0]?.title || event.eventId}}</strong>
              <p>{{policyStages[event.stage] ?? event.stage}} · 第 {{event.revision}} 版
                · 审核 {{time(event.reviewedAt)}}</p>
              <ul>
                <li v-for="source in event.sources" :key="source.url+'#'+source.sha256">
                  <a :href="source.url" target="_blank" rel="noopener">官方原文 ↗</a>
                  · {{source.role==='government_reprint' ? '官方转载' : '原发'}}
                  · 收报 {{time(source.capturedAt)}}
                </li>
              </ul>
            </li>
          </ul>
        </details>
        <ul v-if="policyReview?.followups.length" class="decision-gaps">
          <li v-for="item in policyReview.followups" :key="item.sha256">
            关联 {{item.parentEventId}} · 发布 {{time(item.publishedAt)}}
            <a :href="item.url" target="_blank" rel="noopener">公告原文 ↗</a>
          </li>
        </ul>
        <div v-if="policyQueue">
          <p>待审 {{policyQueue.pending.length}} 个版本 · {{policyQueue.completeCaptures}} 份完整政策采集</p>
          <section v-if="policyQueue.coverageAudit?.findings.length" aria-label="已核实的政策采集漏检">
            <h4>已核实的政策采集漏检</h4>
            <ul class="decision-gaps">
              <li v-for="finding in policyQueue.coverageAudit.findings" :key="finding.evidenceUrl">
                <a :href="finding.sourceUrl" target="_blank" rel="noopener">{{finding.title}} ↗</a>
                <p>{{finding.decisionDay}} 盘前封存事件数 {{finding.sealedPolicyEventCount}}。标题筛选漏掉正文，事后补收单独记录。</p>
                <small class="queue-capture">目录归档 {{time(finding.catalogArchivedAt)}} · 正文补收 {{time(finding.bodyReceivedAt)}} · 审计登记 {{time(finding.recordedAt)}}（北京时间）</small>
                <a :href="finding.evidenceUrl" target="_blank" rel="noopener">查看复算证据 ↗</a>
              </li>
            </ul>
          </section>
          <section v-if="policySourceFindings.length" aria-label="已核实的政策来源缺口">
            <h4>已核实的政策来源缺口</h4>
            <ul class="decision-gaps">
              <li v-for="finding in policySourceFindings" :key="finding.sourceUrl">
                <a :href="finding.sourceUrl" target="_blank" rel="noopener">{{finding.title}} ↗</a>
                <p v-if="finding.classification">{{policySourceClassifications[finding.classification]}} · 覆盖审计补证</p>
                <p v-else>官方发布目录在当时的采集范围之外，补收材料用于独立覆盖审计。</p>
                <small class="queue-capture">
                  原文发布 <time :datetime="finding.publishedAt" :title="finding.publishedAt">{{time(finding.publishedAt)}}</time>
                  <template v-if="finding.effectiveOn"> · 施行 <time :datetime="finding.effectiveOn">{{finding.effectiveOn}}</time></template>
                  <template v-if="finding.feedbackDeadline"> · 反馈截止 <time :datetime="finding.feedbackDeadline">{{finding.feedbackDeadline}}</time></template>
                </small>
                <small class="queue-capture">
                  正文实收 <time :datetime="finding.bodyReceivedAt" :title="finding.bodyReceivedAt">{{time(finding.bodyReceivedAt)}}</time>
                  · 审计登记 <time :datetime="finding.recordedAt" :title="finding.recordedAt">{{time(finding.recordedAt)}}</time>（北京时间）
                </small>
                <div class="policy-review-links">
                  <a :href="finding.evidenceUrl" target="_blank" rel="noopener">查看复算证据 ↗</a>
                  <a v-for="(url,index) in finding.sourceDirectoryUrls" :key="url" :href="url"
                    target="_blank" rel="noopener">官方目录 {{index+1}} ↗</a>
                </div>
              </li>
            </ul>
          </section>
          <p v-if="policyQueue.coverageAudit?.invalidEvidence" class="muted">
            {{policyQueue.coverageAudit.invalidEvidence}} 条政策覆盖审计证据待核对
          </p>
          <ul v-if="policyQueue.pending.length" class="decision-gaps">
            <li v-for="item in policyQueue.pending" :key="item.revisionKey">
              <a :href="item.url" target="_blank" rel="noopener">{{item.title}} ↗</a>
              <span v-if="item.previousVersions.length"> · 同网址出现新版本</span>
              <span v-if="item.firstSeen.captureStatus==='coverage_incomplete'"> · 原文已核验，该批覆盖不完整</span>
              <small class="queue-capture">首次取回 {{time(item.receivedAt)}} · 见于 {{item.appearances}} 份采集</small>
            </li>
          </ul>
          <p v-if="policyQueue.emptyPending.length || policyQueue.incompleteCaptures.length || policyQueue.archiveIssues.length" class="muted">
            空结果待确认 {{policyQueue.emptyPending.length}} 份 · 不完整取证 {{policyQueue.incompleteCaptures.length}} 份
            · 归档异常或待确认 {{policyQueue.archiveIssues.length}} 份
          </p>
        </div>
        <div class="policy-review-links">
          <button type="button" :disabled="policyReviewBusy" @click="refreshPolicyReview">刷新审核</button>
          <a :href="policyQueueEndpoint" target="_blank" rel="noopener">待审队列 JSON ↗</a>
          <a :href="policyReviewEndpoint" target="_blank" rel="noopener">审核结果 JSON ↗</a>
        </div>
      </details>
      <ObservationContinuity />
      <ObservationMonthly />
      <ObservationCalendar />
      <div v-if="overview.sessions.length" class="table-scroll" tabindex="0" aria-label="按交易日核对采集来源">
        <table class="coverage-table">
          <thead><tr><th scope="col">交易日</th><th scope="col">归档状态</th><th scope="col">决策封存</th><th scope="col">五日标签</th><th scope="col">预测</th>
            <th scope="col">政策</th><th scope="col">510300</th><th scope="col">511010</th>
            <th scope="col">沪市成交</th><th scope="col">沪市两融</th><th scope="col">归档次数</th></tr></thead>
          <tbody>
            <tr v-for="row in overview.sessions" :key="row.day" :class="{focused: row.day===selected}">
              <th scope="row"><button class="text-button date-button" :aria-pressed="row.day===selected"
                @click="openDay(row.day)">{{row.day}}</button></th>
              <td><strong>{{collectionStatus(row)}}</strong></td>
              <td>{{decisionStates[row.decision.status] ?? row.decision.status}}</td>
              <td>{{labelStates[row.label.status] ?? row.label.status}}</td>
              <td>{{forecastStates[row.forecast.status] ?? row.forecast.status}}</td>
              <td>{{label(row.latest?.sources?.policy)}}</td>
              <td>{{label(row.latest?.sources?.etf['510300'])}}</td>
              <td>{{label(row.latest?.sources?.etf['511010'])}}</td>
              <td>{{label(row.latest?.sources?.market.turnover)}}</td>
              <td>{{label(row.latest?.sources?.market.margin)}}</td>
              <td>{{row.archivedAttempts}}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else>当前没有可列出的交易日。</p>
      <el-button v-if="overview.nextBefore" class="older" :loading="loading"
        @click="load(overview.nextBefore ?? undefined)">更早的交易日</el-button>
      <p v-if="detailLoading" role="status">正在核对 {{selected}} 的采集记录…</p>
      <el-alert v-if="detailError" :title="detailError" type="error" :closable="false"/>
      <div v-if="detail" class="coverage-detail" aria-live="polite">
        <div class="section-head coverage-head">
          <h3>{{detail.day}} · 决策与采集记录</h3>
          <a :href="apiUrl(endpoint,detailReportedAt ? {day:detail.day,asOf:detailReportedAt} : {day:detail.day})"
            target="_blank" rel="noopener">Agent 当日 JSON ↗</a>
        </div>
        <details v-if="sampleLedgerUrl" :key="sampleLedgerUrl" class="receipt decision-summary" @toggle="loadSampleLedger">
          <summary>样本资格与前瞻证据</summary>
          <p class="muted">详情核查时点
            <time :datetime="detailReportedAt" :title="detailReportedAt">{{time(detailReportedAt)}}</time>（北京时间）
          </p>
          <p v-if="sampleLedgerLoading" role="status">正在核对当日样本台账…</p>
          <p v-if="sampleLedgerError" role="alert">{{sampleLedgerError}}</p>
          <template v-if="sampleLedgerRow">
            <dl class="attempt-sources">
              <div><dt>研究阶段</dt><dd>{{samplePhases[sampleLedgerRow.phase] ?? sampleLedgerRow.phase}}</dd></div>
              <div><dt>当日采集</dt><dd>{{phases[sampleLedgerRow.collection.status] ?? sampleLedgerRow.collection.status}}
                <small v-if="sampleLedgerRow.collection.firstQualified">
                  首次合格归档
                  <time :datetime="sampleLedgerRow.collection.firstQualified.archivedAt">
                    {{time(sampleLedgerRow.collection.firstQualified.archivedAt)}}
                  </time>
                </small></dd></div>
              <div v-if="sampleLedgerRow.anchorQualification"><dt>盘前来源日期</dt>
                <dd>{{sampleLedgerRow.anchorDay ?? '日期待核验'}}
                  <small v-if="sampleLedgerRow.anchorQualification.qualifiedByReferenceTime===true">参考时点已有合格归档</small>
                  <small v-else-if="sampleLedgerRow.anchorQualification.qualifiedByReferenceTime===false">参考时点暂无合格归档</small>
                  <small v-else>参考时点的归档资格待核验</small>
                  <small v-if="sampleLedgerRow.inputClock?.evidenceCutoff">证据截止
                    <time :datetime="sampleLedgerRow.inputClock.evidenceCutoff">{{time(sampleLedgerRow.inputClock.evidenceCutoff)}}</time>
                  </small>
                  <small v-if="sampleLedgerRow.anchorQualification.firstQualified">
                    来源日最早合格归档
                    <time :datetime="sampleLedgerRow.anchorQualification.firstQualified.archivedAt">
                      {{time(sampleLedgerRow.anchorQualification.firstQualified.archivedAt)}}
                    </time>
                    · <code class="sample-archive-sha" :title="sampleLedgerRow.anchorQualification.firstQualified.archiveSha256">
                      {{sampleLedgerRow.anchorQualification.firstQualified.archiveSha256.slice(0,12)}}…
                    </code>
                  </small>
                </dd>
              </div>
              <div v-if="sampleLedgerRow.decision"><dt>盘前决策</dt>
                <dd>{{decisionStates[sampleLedgerRow.decision.status] ?? sampleLedgerRow.decision.status}}</dd></div>
              <div v-if="sampleLedgerRow.label"><dt>五日标签</dt>
                <dd>{{labelStates[sampleLedgerRow.label.status] ?? sampleLedgerRow.label.status}}
                  <small v-if="sampleLedgerRow.label.readyAt">实际就绪
                    <time :datetime="sampleLedgerRow.label.readyAt">{{time(sampleLedgerRow.label.readyAt)}}</time>
                  </small>
                </dd></div>
              <div v-if="sampleLedgerRow.forecast"><dt>预测封存</dt>
                <dd>{{forecastStates[sampleLedgerRow.forecast.status] ?? sampleLedgerRow.forecast.status}}</dd></div>
            </dl>
            <section v-if="sampleLedgerRow.anchorInputSources && Object.keys(sampleLedgerRow.anchorInputSources).length"
              class="decision-detail" aria-label="盘前决策实际引用">
              <h4>盘前决策实际引用</h4>
              <dl class="attempt-sources">
                <div v-for="(source,name) in sampleLedgerRow.anchorInputSources" :key="name">
                  <dt>{{featureNames[name] ?? name}}</dt>
                  <dd>
                    <template v-if="source.status==='verified' && source.usedArchive">
                      引用归档 <time :datetime="source.usedArchive.archivedAt">{{time(source.usedArchive.archivedAt)}}</time>
                      · <code class="sample-archive-sha" :title="source.usedArchive.archiveSha256">{{source.usedArchive.archiveSha256.slice(0,12)}}…</code>
                      <small v-if="source.receivedAt">来源实收
                        <time :datetime="source.receivedAt">{{time(source.receivedAt)}}</time>
                      </small>
                      <small v-if="source.retryArchive">补采归档
                        <time :datetime="source.retryArchive.archivedAt">{{time(source.retryArchive.archivedAt)}}</time>
                        · <code class="sample-archive-sha" :title="source.retryArchive.archiveSha256">{{source.retryArchive.archiveSha256.slice(0,12)}}…</code>
                      </small>
                    </template>
                    <template v-else-if="source.status==='missing_at_decision'">盘前决策时缺证</template>
                    <template v-else>引用证据待核验</template>
                  </dd>
                </div>
              </dl>
            </section>
            <ul v-if="sampleLedgerRow.assessment && Object.keys(sampleLedgerRow.assessment).length" class="decision-gaps">
              <li v-for="(assessment,variant) in sampleLedgerRow.assessment" :key="variant">
                {{variants[variant] ?? variant}} · {{sampleAssessmentLabel(assessment.reason)}}
              </li>
            </ul>
            <p v-else-if="sampleLedgerRow.phase==='out_of_sample'">此时点暂无该日已封存的配对评估。</p>
          </template>
          <p v-else-if="sampleLedger">{{sampleLedger.status==='observation_origin_pending'
            ? '等待首个合格归档。' : '此时点暂无该日样本台账。'}}</p>
          <a :href="sampleLedgerUrl" target="_blank" rel="noopener">Agent 同时点样本台账 JSON ↗</a>
        </details>
        <p v-if="detail.missingCollectionWindow" class="muted">
          {{collectionStatus(detail)}} · 首次定时采集 {{time(detail.missingCollectionWindow.firstPollAt)}}
          <span v-if="detail.missingCollectionWindow.cutoffAt">
            · 采集截止 {{time(detail.missingCollectionWindow.cutoffAt)}}
          </span>
        </p>
        <section class="decision-detail" aria-label="当日决策封存">
          <p><strong>决策封存 · {{decisionStates[detail.decision.status] ?? detail.decision.status}}</strong>
            <span v-if="detail.decision.deadline" class="muted">截止 {{time(detail.decision.deadline)}}</span>
          </p>
          <ol v-if="detail.decision.attempts?.length" class="attempts">
            <li v-for="attempt in detail.decision.attempts" :key="attempt.id">
              <p class="attempt-title"><strong>{{decisionStates[attempt.status] ?? attempt.status}}</strong>
                <span v-if="attempt.archivedAt">归档 {{time(attempt.archivedAt)}}</span></p>
              <dl v-if="attempt.availableVariants" class="attempt-sources">
                <div v-for="(available,name) in attempt.availableVariants" :key="name">
                  <dt>{{variants[name] ?? name}}</dt><dd>{{available ? '输入齐备' : '输入缺失'}}</dd>
                </div>
              </dl>
              <ul v-if="attempt.featureGaps && Object.keys(attempt.featureGaps).length" class="decision-gaps">
                <li v-for="(gap,name) in attempt.featureGaps" :key="name">
                  {{featureNames[name] ?? name}} · {{gap ? gapReasons[gap] ?? gap : '证据待核验'}}
                </li>
              </ul>
              <details v-if="attempt.policyCoverage" class="receipt">
                <summary>
                  <template v-if="attempt.policyCoverage.eventCount!==null">
                    政策输入已核验 · {{attempt.policyCoverage.eventCount}} 个独立事件
                  </template>
                  <template v-else>
                    政策区间覆盖 {{attempt.policyCoverage.coveredIntervals}} / {{attempt.policyCoverage.expectedIntervals}}
                  </template>
                </summary>
                <p v-if="attempt.policyCoverage.eventIds?.length">
                  入模事件 {{attempt.policyCoverage.eventIds.join('、')}}
                </p>
                <template v-if="attempt.policyCoverage.intervals">
                  <p>当时已审核的候选独立事件 {{attempt.policyCoverage.observedReviewedEventIds?.length ?? 0}} 个</p>
                  <ul class="decision-gaps">
                    <li v-for="interval in attempt.policyCoverage.intervals" :key="interval.endAt">
                      <strong>{{time(interval.endAt)}} 截止</strong>
                      <span v-if="interval.complete"> · 证据齐备</span>
                      <p v-for="slot in interval.missingPolls" :key="slot">缺定时取证 {{time(slot)}}</p>
                      <p v-for="slot in interval.upcomingPolls" :key="slot">当时尚未到采集时点 {{time(slot)}}</p>
                      <p v-for="item in interval.pendingReviews" :key="item.slot">
                        {{time(item.slot)}} · {{item.emptyCaptureUnchecked ? '空列表待审核' : item.unreviewedRevisions.length+' 个版本待审核'}}
                      </p>
                    </li>
                  </ul>
                </template>
              </details>
              <details v-if="attempt.transportRecoveries" class="receipt">
                <summary>重试无响应时沿用的已核验输入</summary>
                <ul v-for="(recoveries,day) in attempt.transportRecoveries" :key="day" class="decision-gaps">
                  <li v-for="(recovery,source) in recoveries" :key="source">
                    <strong>{{day}} · {{recoveryNames[source] ?? source}}</strong>
                    <span> · 无响应 {{recovery.failedRequests.join('、')}}</span>
                    <p>原始归档 <code>{{recovery.usedAttempt.split('/').at(-1)}}</code> ·
                      重试归档 <code>{{recovery.retryAttempt.split('/').at(-1)}}</code></p>
                  </li>
                </ul>
              </details>
              <details v-if="attempt.archiveSha256" class="receipt"><summary>决策归档校验值</summary>
                <code>{{attempt.archiveSha256}}</code></details>
            </li>
          </ol>
        </section>
        <section ref="labelDetail" tabindex="-1" class="decision-detail" aria-label="当日五交易日标签">
          <p><strong>五交易日标签 · {{labelStates[detail.label.status] ?? detail.label.status}}</strong>
            <span v-if="detail.label.readyAt" class="muted">实际就绪 {{time(detail.label.readyAt)}}</span>
            <span v-else-if="detail.label.notBefore" class="muted">到期 {{time(detail.label.notBefore)}}</span>
          </p>
          <p v-if="detail.label.sessions.length" class="muted">持有日 {{detail.label.sessions.join('、')}}</p>
          <p v-if="detail.label.inputReadiness?.status==='basis_unverified'">窗口日历或盘前依据待核验。</p>
          <details v-if="detail.label.inputReadiness?.status==='checked'" class="receipt" open>
            <summary>逐日行情 · 已核验 {{detail.label.inputReadiness.holdingClosesVerified}} /
              {{detail.label.inputReadiness.holdingClosesExpected}} 个持有日</summary>
            <div class="table-scroll" tabindex="0" aria-label="窗口逐日行情">
              <table class="coverage-table">
                <thead><tr><th scope="col">交易日</th><th scope="col">行情状态</th><th scope="col">就绪时间</th></tr></thead>
                <tbody>
                  <tr v-for="price in detail.label.inputReadiness.prices" :key="price.day">
                    <th scope="row">{{price.day}}{{price.role==='anchor' ? ' · 前收' : ''}}</th>
                    <td>{{inputPriceStates[price.status] ?? price.status}}</td>
                    <td>{{price.readyAt ? time(price.readyAt) : '—'}}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <template v-if="detail.label.inputReadiness.versionConsistency">
              <p v-if="detail.label.inputReadiness.versionConsistency.status==='consistent'" class="muted">
                以 {{detail.label.inputReadiness.versionConsistency.basisDay}} 的已核验版本复核，
                {{detail.label.inputReadiness.versionConsistency.checkedDays}} 个已取证日期的行情和分红一致。
              </p>
              <p v-else-if="detail.label.inputReadiness.versionConsistency.status==='single_version'" class="muted">目前只有一份行情版本，等待后续数据对照。</p>
              <template v-else-if="detail.label.inputReadiness.versionConsistency.status==='conflict'">
                <p><strong>行情或分红版本有冲突</strong> · 对照版本 {{detail.label.inputReadiness.versionConsistency.basisDay}}</p>
                <ul class="decision-gaps" aria-label="逐日版本冲突">
                  <li v-for="(reasons,day) in detail.label.inputReadiness.versionConsistency.conflicts" :key="day">
                    {{day}} · {{reasons.map(reason=>inputVersionConflicts[reason] ?? reason).join('、')}}
                  </li>
                </ul>
              </template>
            </template>
            <template v-if="detail.label.inputReadiness.opening">
              <p><strong>{{inputOpeningStates[detail.label.inputReadiness.opening.status] ?? detail.label.inputReadiness.opening.status}}</strong>
                · {{detail.label.inputReadiness.opening.receipts.length}} 份开盘回执</p>
              <ul v-if="Object.keys(detail.label.inputReadiness.opening.matched).length || Object.keys(detail.label.inputReadiness.opening.gaps).length" class="decision-gaps">
                <li v-for="(state,symbol) in detail.label.inputReadiness.opening.matched" :key="symbol">{{symbol}} · {{openingMatches[state] ?? state}}</li>
                <li v-for="(gap,symbol) in detail.label.inputReadiness.opening.gaps" :key="symbol">{{symbol}} · {{labelGap(gap)}}</li>
              </ul>
            </template>
          </details>
          <ol v-if="detail.label.attempts?.length" class="attempts">
            <li v-for="attempt in detail.label.attempts" :key="attempt.id">
              <p class="attempt-title"><strong>{{labelStates[attempt.status] ?? attempt.status}}</strong>
                <span v-if="attempt.archivedAt">归档 {{time(attempt.archivedAt)}}</span></p>
              <dl v-if="attempt.results?.stock_bond_50_50?.base" class="attempt-sources" aria-label="股债各半基准费用">
                <div><dt>五日净收益</dt><dd>{{percent(attempt.results.stock_bond_50_50.base.terminalReturn)}}</dd></div>
                <div><dt>最大收盘回撤</dt><dd>{{percent(attempt.results.stock_bond_50_50.base.maxDrawdown)}}</dd></div>
              </dl>
              <ul v-if="attempt.gaps && Object.keys(attempt.gaps).length" class="decision-gaps">
                <li v-for="(gap,name) in attempt.gaps" :key="name">{{name}} · {{labelGap(gap)}}</li>
              </ul>
              <ObservationLabelEvidence v-if="attempt.results || attempt.evidence"
                :sessions="detail.label.sessions" :results="attempt.results" :evidence="attempt.evidence" />
              <details v-if="attempt.archiveSha256" class="receipt"><summary>标签归档校验值</summary>
                <code>{{attempt.archiveSha256}}</code></details>
            </li>
          </ol>
        </section>
        <section class="decision-detail" aria-label="当日训练与预测">
          <p><strong>预测 · {{forecastStates[detail.forecast.status] ?? detail.forecast.status}}</strong>
            <span v-if="detail.forecast.readyAt" class="muted">实际封存 {{time(detail.forecast.readyAt)}}</span>
            <span v-else-if="detail.forecast.deadline" class="muted">截止 {{time(detail.forecast.deadline)}}</span>
          </p>
          <dl v-if="detail.modelProgress?.comparisons" class="attempt-sources">
            <div v-for="(fit,name) in detail.modelProgress.comparisons" :key="name">
              <dt>{{variants[name] ?? name}}</dt><dd>训练 {{fit.trainingDays}} 行 · {{modelStates[fit.status] ?? fit.status}}</dd>
            </div>
          </dl>
          <ol v-if="detail.forecast.attempts?.length" class="attempts">
            <li v-for="attempt in detail.forecast.attempts" :key="attempt.id">
              <p class="attempt-title"><strong>{{forecastStates[attempt.status] ?? attempt.status}}</strong>
                <span v-if="attempt.reason">{{forecastStates[attempt.reason] ?? attempt.reason}}</span>
                <span v-if="attempt.sealedAt">归档 {{time(attempt.sealedAt)}}</span></p>
              <dl v-if="attempt.comparisons" class="attempt-sources">
                <div v-for="(item,name) in attempt.comparisons" :key="name">
                  <dt>{{variants[name] ?? name}}</dt>
                  <dd>{{forecastStates[item.status] ?? item.status}}</dd>
                  <dd v-if="item.baseline">基线收益 {{percent(item.baseline[0])}} · 回撤 {{percent(item.baseline[1])}}</dd>
                  <dd v-if="item.expanded">扩展收益 {{percent(item.expanded[0])}} · 回撤 {{percent(item.expanded[1])}}</dd>
                </div>
              </dl>
              <details v-if="attempt.archiveSha256" class="receipt"><summary>预测归档校验值</summary>
                <code>{{attempt.archiveSha256}}</code></details>
            </li>
          </ol>
        </section>
        <details v-if="detail.latestSourceEvidence" class="receipt source-evidence">
          <summary>最近一次归档的原始响应</summary>
          <p v-if="detail.latestSourceEvidence.state!=='available'">这次归档没有可核对的来源响应。</p>
          <ul v-else>
            <li v-for="request in detail.latestSourceEvidence.requests" :key="request.request ?? request.source">
              <strong>{{evidenceNames[request.source] ?? request.source}}<template v-if="request.source==='margin_detail'">
                第 {{request.request?.split('_').at(-1)}} 页</template></strong>
              · {{evidenceStates[request.state] ?? request.state}}
              <span v-if="request.httpStatus"> · HTTP {{request.httpStatus}}</span>
              <span v-else-if="request.httpStatus===0"> · 无 HTTP 响应</span>
              <span v-if="request.rowCount!==null"> · {{request.rowCount}} 行</span>
              <small>需要 {{request.expectedDates.join('、')}}
                <template v-if="request.returnedDates.length"> · 返回 {{request.returnedDates.join('、')}}</template>
                <template v-if="request.receivedAt"> · 收报 {{time(request.receivedAt)}}</template>
              </small>
            </li>
          </ul>
        </details>
        <p v-for="issue in detail.issues" :key="issue.id">{{phases[issue.status] ?? issue.status}} · {{issue.id}}</p>
        <p v-if="!detail.attempts.length">这一天没有通过哈希核验的归档。</p>
        <ol v-else class="attempts">
          <li v-for="attempt in detail.attempts" :key="attempt.id">
            <p class="attempt-title"><strong>{{phases[attempt.phase] ?? attempt.phase}}</strong>
              <span>{{attempt.scheduled ? '定时采集' : '手工复查'}}</span>
              <span v-if="attempt.qualified">计入合格归档</span>
              <span v-else-if="attempt.qualificationReason">未通过定时归档准入</span>
            </p>
            <p class="muted">开始 {{time(attempt.startedAt)}} · 归档 {{time(attempt.archivedAt)}}</p>
            <p v-if="attempt.qualificationEvidence && (attempt.scheduled || attempt.qualificationEvidence.missingSources?.length)" class="muted">
              <span v-if="attempt.qualificationEvidence.timer.plannedAt">已核验定时时点 {{time(attempt.qualificationEvidence.timer.plannedAt)}}</span>
              <span v-else-if="attempt.scheduled">{{attemptTimerLabels[attempt.qualificationEvidence.timer.state]}}</span>
              <span v-if="attempt.qualificationEvidence.timer.recordedTriggerAt && !attempt.qualificationEvidence.timer.plannedAt">
                · 系统记录触发 {{time(attempt.qualificationEvidence.timer.recordedTriggerAt)}}</span>
              <span v-if="attempt.scheduled && attempt.qualificationEvidence.missingSources?.length"> · </span>
              <span v-if="attempt.qualificationEvidence.missingSources?.length">缺证来源
                {{attempt.qualificationEvidence.missingSources.map(key=>attemptSourceLabels[key] ?? key).join('、')}}</span>
            </p>
            <dl v-if="attempt.sources" class="attempt-sources">
              <div><dt>政策原文</dt><dd>{{label(attempt.sources.policy)}} · 候选 {{attempt.sources.policy.candidateCount ?? '未知'}} 条</dd></div>
              <div v-for="(fund,symbol) in attempt.sources.etf" :key="symbol"><dt>{{symbol}} 份额净值</dt>
                <dd>{{label(fund)}} · {{fund.featureReadyAt ? time(fund.featureReadyAt) : missing(fund) || '等待来源'}}</dd></div>
              <div><dt>沪市成交</dt><dd>{{label(attempt.sources.market.turnover)}}
                {{turnover(attempt.sources.market.turnover.cny)}} <small v-if="attempt.sources.market.turnover.readyAt">
                {{time(attempt.sources.market.turnover.readyAt)}}</small></dd></div>
              <div><dt>沪市两融</dt><dd>{{label(attempt.sources.market.margin)}}
                {{missing(attempt.sources.market.margin)}}
                <small v-if="attempt.sources.market.margin.readyAt">{{time(attempt.sources.market.margin.readyAt)}}</small>
                <small v-if="attempt.sources.market.margin.balanceIdentity?.status==='mismatch'">
                  余额对账差额 {{attempt.sources.market.margin.balanceIdentity.residualCny}} 元
                </small></dd></div>
            </dl>
            <p v-else-if="attempt.failedSources.length">失败环节 {{attempt.failedSources.join('、')}}</p>
            <details class="receipt"><summary>归档校验值</summary><code>{{attempt.archiveSha256}}</code></details>
          </li>
        </ol>
      </div>
    </div>
  </section>
</template>

<style scoped>
.coverage-head{display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:8px 16px}
.coverage-head h2,.coverage-head h3{margin:0}
.coverage-head p{margin:6px 0 0}
.policy-review summary{cursor:pointer;font-weight:600}
.policy-review li{overflow-wrap:anywhere}
.policy-review-links{display:flex;gap:8px 16px;align-items:center;flex-wrap:wrap}
.queue-capture{display:block;color:#526b7b}
.coverage-actions{display:flex;align-items:center;flex-wrap:wrap;gap:12px}
.milestone{padding:12px 14px;background:#edf5f4;border-left:3px solid #35776c;margin:14px 0}
.decision-summary h3{margin:0}
.decision-summary,.decision-detail{border-top:1px solid #d8e2e8;padding-top:12px;margin:14px 0}
.decision-detail span{margin-inline-start:10px}
.decision-gaps{padding-inline-start:18px;margin:8px 0}
.attempts .decision-gaps li{border:0;padding:0;margin:4px 0}
.coverage-counts{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:16px 0}
.coverage-counts dt,.attempt-sources dt{color:#526b7b;font-size:12px}
.coverage-counts dd{font-size:22px;font-weight:650;margin:4px 0;font-variant-numeric:tabular-nums}
.focused{background:#edf5f4}.coverage-table td small{display:block;color:#526b7b}.date-button{min-height:38px}
.older{margin-top:12px}.coverage-detail{border-top:1px solid #d8e2e8;margin-top:18px;padding-top:16px}
.source-evidence ul{margin:8px 0;padding-inline-start:20px}
.source-evidence li{margin:7px 0}
.source-evidence small{display:block;color:#526b7b}
.attempts{list-style:none;padding:0}.attempts li{border:1px solid #d8e2e8;border-radius:5px;margin:10px 0;padding:12px}
.attempt-title{display:flex;flex-wrap:wrap;gap:6px 14px}.attempt-title,.attempts p{margin:0 0 8px}
.attempt-sources{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px 16px;margin:12px 0}
.attempt-sources dd{margin:3px 0;line-height:1.65}.attempt-sources small{display:block}
.receipt{color:#526b7b}.receipt code{display:block;overflow-wrap:anywhere;margin-top:8px}
.receipt .sample-archive-sha{display:inline;margin:0}
@media(max-width:650px){.coverage-counts{grid-template-columns:repeat(2,1fr)}}
</style>
