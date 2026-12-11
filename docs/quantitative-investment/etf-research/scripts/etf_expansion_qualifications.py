"""Project the frozen ETF comparison archives into a candidate evidence ledger."""
from collections import Counter
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json

from etf_research.policy_events import instant


PRICES = 'reports/2026-12-11-expansion-prices/prices.json'
NOTICES = 'reports/2026-12-11-etf-official-notices/full-findings.json'
TURNOVER = 'reports/2026-12-11-513100-official-turnover-proof/verification.json'
MINUTE_CHECK = 'reports/2026-12-11-513100-official-minute-readback/verification.json'
TURNOVER_PRECISION = 'reports/2026-12-12-513100-source-precision/verification.json'
TURNOVER_PRECISION_SHA = '1a009847b9291afa654fcc07ba36744c5f29433f1daa9ce30d030e651a9e46f4'
SEGMENTED_NASDAQ_RESEARCH = 'reports/2026-12-12-matched-window-dependence/README.md'
TRACKING = 'reports/2026-12-11-expansion-qualification/tracking.json'
TRACKING_SHA = '126fe54f32046bd0b38c6fd80f9cb48b960ad70bc773d68274749fcaa4589572'
TRACKING_DISCLOSURES = 'reports/2026-12-11-etf-tracking-disclosures/disclosures.json'
TRACKING_DISCLOSURES_SHA = 'de744804d12754a6844581310a3d76fa1ddd71dc79de36c7bbf1ac64681b94a4'
DAILY_TRACKING = 'reports/2026-12-11-etf-tracking-daily/results.json'
DAILY_TRACKING_SHA = '32b5308be063b179f29dc8c07fb43de41b8757af70bee841a972f4d34f1310e4'
SUPPLEMENT = 'reports/2026-12-11-etf-tracking-supplement/'
DAILY_REPORTS = (
    (DAILY_TRACKING, DAILY_TRACKING_SHA),
    (SUPPLEMENT+'bonds/results.json', '17ec0c79e97405c05010fe615025b9dd361130d5fcf72e86705b2406e460d8fc'),
    (SUPPLEMENT+'gold/result.json', 'e853b723a95bc3c153fc802a1d79cce6f976f60442cdec3d61374b355568b277'),
    (SUPPLEMENT+'qdii/results.json', '1926d0f3ee34add7de351f76ad193967f14f8304eff980365fc8bf9661d62c58'),
    (SUPPLEMENT+'hstech/results.json', 'c6794e563160f41a22552381eb470ac572f6ace9ce04fa3dca2b6038e0f0680b'),
)
TRACKING_BLOCKERS = (
    (SUPPLEMENT+'bonds/blockers.json', '10b6c8daf015cc732034cad33db73f7c58e86a87615d6f4b04e25b74174d463a'),
)
GOLD = 'reports/2026-12-11-expansion-518880/admission.json'
UNIVERSE = 'config/etf_expansion.json'
COMPARISONS = 'config/etf_expansion_comparisons.json'
BASELINE_ADMISSION = 'reports/2026-12-11-dec10-replay/admission.json'
TRACKING_GATE = '跟踪表现'
EXECUTION_GATE = '停复牌与执行'
PILOT_EXECUTION = 'reports/2026-12-12-expansion-pilot-execution-controls/evidence.json'
PILOT_EXECUTION_SHA = 'e452e2d564f3d730aee8ae3602981ad58254fea0acf8598fa01bc5bef5777030'
PILOT_EXECUTION_READY_AT = instant('2026-12-11T20:29:54.203863+00:00')
PILOT_EXECUTION_THROUGH = '2026-12-10'
PILOT_CODES = ('510500', '512100', '510880', '511160')


def checked_report(root, path, expected):
    body = (root / path).read_bytes()
    if sha256(body).hexdigest() != expected:
        raise ValueError(f'ETF qualification checksum differs: {path}')
    return json.loads(body)


def gate(label, status, detail, **evidence):
    return dict(label=label, status=status, detail=detail, evidence=evidence)


def candidate_gates(price, notice, tracking, period, manager_reports, daily_tracking, admitted, shortfall, turnover, gold,
                    *, tracking_blocker):
    liquid = price['liquidity']
    latest = max(notice['productFeeObservations'], key=lambda row: row['announced'])
    changes = notice['contractAndFeeChanges']
    dividends = len(notice['dividends'])
    conversion = notice['prelistingConversion']
    aligns = notice['matchesQuarterMarketRegister']
    halt_count = notice['targetRegisterRows']
    amount = Decimal(liquid['medianAmountCny']) / 100_000_000
    minimum = Decimal(liquid['thresholdCny']) / 10_000
    verified, expected = price['verifiedPriceVolumeDays'], price['expectedDays']
    history = f'{verified} / {expected} 个交易日通过价格和量额核验。'
    if shortfall:
        history += (f'{shortfall["date"]} 上交所公开成交额比按收盘价和成交份额推得的下界少 '
                    f'{shortfall["exchangeAmountShortfallCny"]} 元。')
    separate_notice_review = turnover is not None and admitted is None
    if separate_notice_review:
        comparison = turnover['independentPrecisionCrossCheck']
        history += (f'{comparison["source"]} 同日成交额为 {Decimal(comparison["amountCny"]):,.2f} 元。'
                    '这是数据商对照，交易所同日精确原件及整数转换规则仍待核。')

    events = f'复核公告目录 {notice["catalogRows"]} 条，识别正式现金分红 {dividends} 次。'
    event_scope = {}
    if separate_notice_review:
        events += f'已审范围 {notice["from"]} 至 {notice["through"]}。全段模拟待准入，入账次数留空。'
        event_scope = dict(reviewedFrom=notice['from'], reviewedThrough=notice['through'],
                           replayBookingStatus='awaiting_full_history_admission')
    if conversion:
        events += f'{conversion["conversionDate"]} 上市前折算，每旧份折 {conversion["newSharesPerOldShare"]} 新份。'
    if gold:
        events += f'{gold["suspension"]} 暂停实物一级申赎，{gold["resumption"]} 恢复。现金申赎和二级交易正常。'

    annual, interim = (manager_reports[key] for key in ('annual2025', 'interim2026'))
    tracking_detail = (
        f'{period} 季报中，基金净值与基准收益相差 {tracking["gapPp"]} 个百分点。'
        f'2025 年报和 2026 年中报的净值收益差分别为 {annual["differencePp"]}、'
        f'{interim["differencePp"]} 个百分点。'
    )
    if daily := annual['reportedDailyError']:
        tracking_detail += f'2025 年报披露日跟踪误差 {daily["trackingErrorPct"]}%。'
    if daily_tracking:
        tracking_detail += (f'2026 上半年按 {daily_tracking["returns"]} 个日收益复算，'
                            f'年化跟踪误差 {Decimal(daily_tracking["annualizedTrackingErrorPct"]):.4f}%，'
                            '基金和基准的区间收益均与中报一致。')
        if daily_tracking.get('exchangeHolidayCarry'):
            tracking_detail += '纳指基准用美元中间价折算，三天美股休市沿用最近官方收盘。'
        if daily_tracking.get('hkClosingCarry'):
            tracking_detail += '恒生科技基准用港元中间价折算，三天港股休市沿用最近官方收盘。'
    else:
        tracking_detail += (f'独立复算的年化跟踪误差未知。公开指数两位小数点位复算 '
                            f'{tracking_blocker["endpointsRoundedPct"]}%，中报为 '
                            f'{tracking_blocker["interimBenchmarkReturnPct"]}%，待更高精度原件。')

    return [
        gate('日线与量额', 'blocked' if shortfall else 'verified' if verified == expected else 'unknown',
             history, verifiedPriceVolumeDays=verified, expectedDays=expected,
             fromDate=price['firstExpected'], through=price['through'], amountDiscrepancy=turnover),
        gate('流动性', 'verified' if liquid['passed'] else 'blocked',
             f'{liquid["days"]} 日成交额中位数 {amount:.2f} 亿元，门槛 {minimum:f} 万元。',
             **{key: liquid[key] for key in ('first', 'last', 'days', 'medianAmountCny', 'thresholdCny', 'passed')}),
        gate('基金费率披露', 'verified',
             f'{latest["announced"]} 披露的年管理费 {latest["managementAnnualPct"]}%、托管费 {latest["custodyAnnualPct"]}%。'
             f'期内留档合同或费率变更 {len(changes)} 份。',
             latestDisclosure=latest, feeAndContractNotices=changes),
        gate(TRACKING_GATE, 'verified' if daily_tracking else 'unknown',
             tracking_detail, reportPeriodEnd=period, managerReports=manager_reports,
             independentDailySample=daily_tracking, independentDailyBlocker=tracking_blocker, **tracking),
        gate('公告、分红和折算', 'verified' if admitted or separate_notice_review else 'unknown',
             events, officialCatalogRows=notice['catalogRows'], officialDividends=dividends,
             bookedDividends=admitted['bookedDividends'] if admitted else None,
             prelistingConversion=conversion, goldPrimaryMarketEvent=gold, **event_scope),
        gate(EXECUTION_GATE, 'unknown',
             f'专项与季度市场登记{"一致" if aligns else "未对齐"}，已核登记 {halt_count} 条。独立盘中完整性和实际可成交量未知。',
             targetRegisterRows=halt_count, matchesQuarterMarketRegister=aligns,
             independentlyCompleteHistoricalHaltCensus=False, actualExecutablePricesVerified=False),
    ]


def qualification_scope_summary(candidate_rows, minimum_admitted):
    historical, both_horizons, daily_tracking = [], [], []
    official_register, independent_intraday, unknown_intraday = [], [], []
    for row in candidate_rows:
        code = row['code']
        if row['status'] == 'admitted':
            historical.append(code)
            if all(row['windowCounts'][years] > 0 for years in ('1', '2')):
                both_horizons.append(code)
        evidence = {gate['label']: gate['evidence'] for gate in row['gates']}
        if evidence[TRACKING_GATE]['independentDailySample'] is not None:
            daily_tracking.append(code)
        execution = evidence[EXECUTION_GATE]
        if execution['matchesQuarterMarketRegister'] is True:
            official_register.append(code)
        if execution['independentlyCompleteHistoricalHaltCensus'] is True:
            independent_intraday.append(code)
        else:
            unknown_intraday.append(code)
    return dict(
        candidateCount=len(candidate_rows),
        minimumAdmittedAdditions=minimum_admitted,
        historicalAdmitted=historical,
        historicalMinimumMet=len(historical) >= minimum_admitted,
        dailyTrackingVerified=daily_tracking,
        historicalAndDailyTracking=[code for code in historical if code in daily_tracking],
        oneAndTwoYears=both_horizons,
        oneAndTwoYearsAndDailyTracking=[code for code in both_horizons if code in daily_tracking],
        officialRegisterAligned=official_register,
        independentIntradayVerified=independent_intraday,
        independentIntradayUnknown=unknown_intraday,
    )


def qualification_report(root, summary, scopes, archive_path):
    universe = json.loads((root / UNIVERSE).read_bytes())
    provenance = summary['provenance']
    prices = checked_report(root, PRICES, provenance['priceReportSha256'])
    notices = checked_report(root, NOTICES, provenance['additionalNoticeAuditSha256'])
    config = checked_report(root, COMPARISONS, scopes['comparisonConfigSha256'])
    tracking = checked_report(root, TRACKING, TRACKING_SHA)
    disclosures = checked_report(root, TRACKING_DISCLOSURES, TRACKING_DISCLOSURES_SHA)
    digest = sha256((root / archive_path).read_bytes()).hexdigest()
    if digest != scopes['releaseSha256'] or len({summary['through'], prices['through'], notices['through']}) != 1:
        raise ValueError('ETF qualification archives are for different releases')
    baseline = universe['benchmarkFunds']
    candidates = {fund['code'] for fund in universe['candidates']}
    if (set(disclosures['funds']) != candidates
            or disclosures['verifiedComparativeRows'] != len(candidates) * 2):
        raise ValueError('ETF tracking disclosures do not cover the registered candidates')
    daily_samples = {}
    for path, expected in DAILY_REPORTS:
        report = checked_report(root, path, expected)
        if (report.get('interimLedgerSha256', TRACKING_DISCLOSURES_SHA) != TRACKING_DISCLOSURES_SHA
                or report.get('noticeLedgerSha256', provenance['additionalNoticeAuditSha256'])
                != provenance['additionalNoticeAuditSha256']):
            raise ValueError('Independent daily tracking conflicts with the official evidence ledgers')
        for code, sample in report['funds'].items():
            if (code not in candidates or code in daily_samples or not sample['matchedInterimDisclosure']
                    or sample['interimSha256'] != disclosures['funds'][code]['interim2026']['sourceSha256']):
                raise ValueError('Independent daily tracking conflicts with the candidate interim evidence')
            daily_samples[code] = path, sample
    daily_blockers = {}
    for path, expected in TRACKING_BLOCKERS:
        for code, reason in checked_report(root, path, expected).items():
            if code not in candidates or code in daily_samples or code in daily_blockers:
                raise ValueError('Daily tracking blockers conflict with verified evidence')
            daily_blockers[code] = path, reason
    if (daily_samples.keys() | daily_blockers.keys()) != candidates:
        raise ValueError('Incomplete daily tracking coverage ledger')
    pairs = {}
    for pair in config['comparisons']:
        code, = set(pair['weights']) & candidates
        pairs[code] = pair['name']
    published_pairs = {row['name']: row for row in summary['comparisons']}
    rows = [
        dict(code=fund['code'], name=fund['index'], status='baseline', through=summary['through'],
             note='原四只基金，按原基准回测的独立版本查证。', gates=[],
             sources=[dict(label='原四只历史版本准入', path=BASELINE_ADMISSION)])
        for fund in baseline
    ]
    for fund in universe['candidates']:
        code = fund['code']
        pair = pairs[code]
        admitted = summary['candidateQualifications'].get(code)
        published = published_pairs.get(pair)
        shortfall = scopes['globallyUnadmitted'].get(pair)
        if bool(admitted) != bool(published) or (published and (shortfall or pair in summary['waiting'])):
            raise ValueError('ETF candidate qualification disagrees with its comparison')
        state = 'admitted' if admitted else 'blocked' if shortfall else 'unreviewed'
        price, notice = prices['funds'][code], notices['securityEvidence'][code]
        turnover = None
        sources = [
            dict(label='价格、量额与流动性', path=PRICES),
            dict(label='官方公告与登记', path=NOTICES),
            dict(label='同期季报跟踪核对', path=TRACKING),
            dict(label='年报和中报跟踪原件', path=TRACKING_DISCLOSURES),
        ]
        daily_path, daily_tracking = daily_samples.get(code, (None, None))
        blocker_path, tracking_blocker = daily_blockers.get(code, (None, None))
        if daily_path:
            sources.append(dict(label='官方净值和基准的日频跟踪复算', path=daily_path))
        if blocker_path:
            sources.append(dict(label='独立日频跟踪缺证', path=blocker_path))
        if code == '513100' and shortfall:
            detail = checked_report(root, TURNOVER, '95dcfb318ba91637fda9db5098c2a57c9b7de38fb8a38252cf6910ce73e2b2e3')
            turnover = detail['inheritedDiscrepancy']
            if (turnover['code'] != code or turnover['day'] != shortfall['date']
                    or turnover['day'] not in price['volumeIssues'] or shortfall['eligibleForReplay']
                    or -Decimal(turnover['sseMinusImpliedCny']) != Decimal(shortfall['exchangeAmountShortfallCny'])):
                raise ValueError('ETF amount discrepancy does not match its blocked comparison')
            sources.append(dict(label='目标日的交易所量额核对', path=TURNOVER))
            minute = checked_report(root, MINUTE_CHECK, '8cf2a89ad37aff1811b23df2f044cb8dba28165e333221cee0b789253d84292f')
            if (minute['targetDay'] != shortfall['date'] or minute['code'] != code
                    or minute['queries']['mink-target-day']['returnedRows'] != 0 or
                    minute['authoritativeTargetDayAmountCny'] is not None):
                raise ValueError('ETF minute evidence does not match the unresolved target')
            sources.append(dict(label='上交所公开分钟查询与日期对照', path=MINUTE_CHECK))
            precision = checked_report(root, TURNOVER_PRECISION, TURNOVER_PRECISION_SHA)
            target = precision['target']
            if (precision['code'] != code or precision['targetDay'] != shortfall['date']
                    or precision['frozenAdmission'] != 'blocked'
                    or precision['authoritativeTargetDayFineAmountCny'] is not None
                    or precision['officialIntegerConversion'] is not None
                    or Decimal(target['ssePublicCny']) != Decimal(turnover['ssePublicAmountCny'])
                    or Decimal(target['ftFineCny']) != Decimal(turnover['impliedAmountCny'])):
                raise ValueError('ETF provider precision evidence does not match the unresolved target')
            if ((notice['from'], notice['through']) != (price['firstExpected'], price['through'])
                    or notice['matchesQuarterMarketRegister'] is not True
                    or len(notice['secondaryHalts']) != notice['targetRegisterRows']):
                raise ValueError('ETF document review scope differs from the blocked comparison')
            turnover = dict(turnover, independentPrecisionCrossCheck=dict(
                source=precision['source'], amountCny=target['ftFineCny'],
                distinctProviders=precision['distinctHighPrecisionProviders'],
                nearestWholeYuanMatches=precision['nearestWholeYuanMatches'],
                truncationMatches=precision['truncationMatches'],
                sampleCount=len(precision['comparisons']),
            ))
            sources.extend((
                dict(label='第三方精确成交额及公开整元对照', path=TURNOVER_PRECISION),
                dict(label='缺口前后分段研究与边界', path=SEGMENTED_NASDAQ_RESEARCH),
            ))
        gold = None
        if code == '518880':
            gold = checked_report(root, GOLD, '3a970bbfb534222688be11ee46765c3f3e6e043847111a5b3dfafe074edfdba7')['primaryMarketEvent']
            sources.append(dict(label='黄金一级申赎调整', path=GOLD))
        row = dict(code=code, name=fund['index'], status=state,
                   gates=candidate_gates(price, notice, tracking['funds'][code], tracking['reportPeriodEnd'],
                                         disclosures['funds'][code], daily_tracking, admitted, shortfall, turnover, gold,
                                         tracking_blocker=tracking_blocker),
                   sources=sources)
        if published:
            if (admitted['fromDate'] != published['firstSession'] or admitted['through'] != published['lastSession']
                    or admitted['verifiedSessions'] != published['sessionCount'] or not admitted['priceEvidence']):
                raise ValueError('ETF candidate price history disagrees with its published coverage')
            counts = {years: evidence['count'] for years, evidence in published['periods']['candidate'].items()}
            detail = f'已发布 {counts["1"]} 个一年窗口。'
            detail += f'已发布 {counts["2"]} 个两年窗口。' if counts['2'] else '两年窗口尚未到期。'
            row.update(pairId=pair, note=detail, through=admitted['through'], windowCounts=counts)
            row['from'] = admitted['fromDate']
            sources.append(dict(label='配对回测与最差期回放', path=archive_path))
        if shortfall:
            row['note'] = f'{shortfall["date"]} 量额差 {shortfall["exchangeAmountShortfallCny"]} 元，目标日权威精确金额未知。'
        rows.append(row)
    counts = Counter(row['status'] for row in rows)
    return dict(asOf=summary['through'], scope='historical_comparison', rows=rows,
                counts={key: counts[key] for key in ('baseline', 'admitted', 'blocked', 'unreviewed')},
                scopeSummary=qualification_scope_summary(rows[len(baseline):], universe['minAdmittedAdditions']))


def pilot_execution_report(root, observed, qualifications):
    clock = dict(
        observedAt=observed.isoformat(), evidenceReadyAt=PILOT_EXECUTION_READY_AT.isoformat(),
        researchThrough=PILOT_EXECUTION_THROUGH, pilotSize=len(PILOT_CODES),
    )
    if observed < PILOT_EXECUTION_READY_AT:
        return dict(status='not_yet_available', strictFullVerified=None, candidates=[], **clock)

    report = checked_report(root, PILOT_EXECUTION, PILOT_EXECUTION_SHA)
    if (report['schemaVersion'] != 1 or instant(report['checkedAt']) != PILOT_EXECUTION_READY_AT
            or set(report['funds']) != set(PILOT_CODES) or report['admissionChanged']):
        raise ValueError('ETF pilot execution evidence is outside its verified scope')
    ledger = qualifications(root)
    if ledger['asOf'] != PILOT_EXECUTION_THROUGH:
        raise ValueError('ETF pilot execution evidence and qualification periods differ')
    rows = {row['code']: row for row in ledger['rows']}
    result = []
    for code in PILOT_CODES:
        row, fund = rows[code], report['funds'][code]
        gates = {item['label']: item for item in row['gates']}
        execution = gates[EXECUTION_GATE]['evidence']
        if (row['status'] != 'admitted'
                or fund['from'] != row['from'] or fund['through'] != row['through']
                or fund['dailyVerified'] != gates['日线与量额']['evidence']['verifiedPriceVolumeDays']
                or fund['officialRegisterRows'] != execution['targetRegisterRows']
                or fund['sameExchangeQuarterlyCheckAligned'] is not execution['matchesQuarterMarketRegister']):
            raise ValueError(f'ETF pilot execution evidence disagrees with the qualification of {code}')

        maker = fund['historicalMakerNotice']
        source = report['marketMaking']['sseMarketMakerNoticesAndCurrentRule'][maker['sourceFile']]
        if (source['status'] != 200 or instant(source['observedAt']) > PILOT_EXECUTION_READY_AT
                or maker['effectiveDate'] > fund['through']):
            raise ValueError(f'ETF pilot market-making record is outside the verified scope of {code}')
        quote = fund['l1Sample']
        if quote is not None:
            stamp = date.fromisoformat(quote['exchangeStamp'][:10])
            sample = report['snapshot']['source']
            if (stamp.isoformat() != report['snapshot']['date'] or stamp >= date.fromisoformat(fund['from'])
                    or sample['status'] != 200 or instant(sample['readyAt']) > PILOT_EXECUTION_READY_AT):
                raise ValueError(f'ETF pilot quote sample is outside the archived control scope of {code}')
            quote = dict(quote, sourceUrl=sample['url'], outsideResearchPeriod=True)

        tracking = gates[TRACKING_GATE]['status'] == 'verified'
        intraday = execution['independentlyCompleteHistoricalHaltCensus'] and fund['historicalIntradayHaltCensus'] is not None
        actual = execution['actualExecutablePricesVerified'] and fund['actualExecutableShares'] is not None
        barriers = []
        if not intraday:
            barriers.append('研究区间的独立盘中停复牌覆盖未核实。')
        if not actual:
            barriers.append('缺少能匹配订单时点、方向、价位和队列的可成交份额证据。')
        result.append(dict(
            code=code, name=row['name'], pairId=row['pairId'], historicalStatus=row['status'],
            windowCounts=row['windowCounts'], through=fund['through'],
            dailyVerified=fund['dailyVerified'], officialRegisterRows=fund['officialRegisterRows'],
            dailyTrackingVerified=tracking, independentIntradayVerified=intraday, actualExecutionVerified=actual,
            barriers=barriers, quoteSample=quote,
            marketMaker=dict(maker=maker['maker'], effectiveDate=maker['effectiveDate'], url=source['url'],
                             availabilityAtSpecificTimesVerified=maker['availabilityAtSpecificTimesVerified']),
            **{'from': fund['from']},
        ))
    strict = sum(
        item['historicalStatus'] == 'admitted' and item['dailyTrackingVerified']
        and item['independentIntradayVerified'] and item['actualExecutionVerified']
        for item in result
    )
    return dict(status='verified', strictFullVerified=strict, candidates=result, reportPath=PILOT_EXECUTION, **clock)
