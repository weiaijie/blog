"""Reproduce the independent study closeout from the published evidence chain."""
import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, reproduce_evaluation, verify_midterm_review
from audit_forward_ledger import audit_forward_accounts
from forward_milestones import publication_report
from forward_public_readback import status as forward_readback_status
from observation_continuity import audit as audit_study_coverage, reconcile_study_coverage
from observation_evaluation_status import ARCHIVE_ID, latest_evaluation
from observation_out_of_sample import VARIANT_NAMES
from observation_public_readback import public_readback_selection
from observation_sample_ledger import sample_ledger
from run_research_observation import first_archive
from etf_research.evidence_archive import safe_path
from etf_research.observation_experiment import MIN_EVENTS, MIN_QUARTERS, MIN_TEST
from etf_research.policy_events import instant
from etf_research.publication import create, read

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = dict(policy='量价＋政策',etf='量价＋份额净值',margin='量价＋两融',combined='量价＋全部')
OUTCOMES = dict(insufficient_samples='样本不足',improved='有样本外改善证据',not_established='未证实改善',
                uncertain='区间估计不足',exploratory='分组探索结果')
FEE_NAMES = dict(low='低费',base='基准费',high='高费')
ACCOUNT_STATES = dict(accumulating='积累中',calendar_unverified='日历待核验',awaiting_valuation='等待到期估值',
                      awaiting_publication='等待正式发布',publication_unverified='发布证据待核验',
                      awaiting_public_readback='等待 GitHub 读回',ledger_conflict='账本待对齐',complete='已核验')


def forward_publication_at(project, evaluation_at, readback_at, *, operation=None):
    recorded = forward_readback_status(project,readback_at,host_ready_through=evaluation_at,operation=operation)
    result = dict(status=recorded['status'],hostReadyThrough=evaluation_at.isoformat(),
                  readbackThrough=readback_at.isoformat(),invalidReceipts=recorded['invalidReceipts'])
    if 'conflictingReceipts' in recorded:
        result['conflictingReceipts'] = recorded['conflictingReceipts']
    if recorded['status']=='verified':
        proof = recorded['proof']
        for key in ('valuationThrough','verifiedAt','hostReadyAt','commit','checkpointSha256','operation'):
            result[key] = proof[key]
        result['receipt'] = recorded['receipt']
    return result


def read_forward_publication(project, proof, evaluation_at, readback_at):
    if proof['status'] != 'verified':
        return None
    published = publication_report(project,evaluation_at,publication_at=instant(proof['hostReadyAt']))
    if (published is None or published['checkpointSha256']!=proof['checkpointSha256']
            or published['publication']['operation']!=proof['operation']):
        raise ValueError('Forward report differs from its GitHub read-back')
    for step in published['milestones']:
        if step['state'] != 'complete':
            continue
        original = step['publication']
        bound = forward_publication_at(project,evaluation_at,readback_at,operation=original['operation'])
        step['publicReadback'] = bound
        if bound['status'] != 'verified':
            step.update(state='awaiting_public_readback',accounts=None,publication=None)
        elif bound['checkpointSha256'] != original['checkpointSha256']:
            raise ValueError('Forward anniversary differs from its GitHub read-back')
    return published


def from_evidence(project, root, store, published, *, archive=None, public_readback_as_of=None):
    cutoff = instant(published['publishedThrough'])
    result = dict(schemaVersion=1,publishedThrough=cutoff.isoformat(),
                  publishedManifestSha256=published['publishedManifestSha256'])
    origin = first_archive(root,store,cutoff)
    if origin is None:
        return dict(result,status='observation_origin_pending')
    selected,issues = latest_evaluation(root,store,cutoff,archive=archive)
    if selected is None or issues['unverified']:
        return dict(result,status='evaluation_evidence_unverified' if issues['unverified'] else 'awaiting_evaluation',
                    archiveIssues=issues)
    receipt,report = selected
    if report['studyOrigin'] is None:
        return dict(result,status='awaiting_evaluation',evaluationArchiveSha256=receipt['archiveSha256'])
    if report['studyOrigin'] != origin:
        raise ValueError('Evaluation belongs to a different published observation origin')
    evaluation_at = instant(report['asOf'])
    if public_readback_as_of is not None:
        result['forwardPublicReadback'] = forward_publication_at(project,evaluation_at,public_readback_as_of)
    if report['status'] != 'evaluation_available':
        return dict(result,status=report['status'],evaluationArchiveSha256=receipt['archiveSha256'])

    if set(report['comparisons']) != set(VARIANT_NAMES):
        raise ValueError('Closeout evaluation is missing a registered comparison')
    if any(group['economics'].get('status')=='economic_evidence_unverified'
           for group in report['comparisons'].values()):
        return dict(result,status='economic_evidence_unverified',evaluationArchiveSha256=receipt['archiveSha256'])
    if any(group['score']['status'] not in OUTCOMES for group in report['comparisons'].values()):
        raise ValueError('Closeout evaluation is missing a registered outcome')

    replay = reproduce_evaluation(project, root, store, receipt, report)
    if public_readback_as_of is None:
        forward = publication_report(project,evaluation_at)
    else:
        forward = read_forward_publication(project,result['forwardPublicReadback'],evaluation_at,public_readback_as_of)
    return dict(result,status='ready',evaluationReceipt=receipt,evaluation=report,forward=forward,**replay)


def percent(value):
    return '待核验' if value is None else f'{float(value):.2%}'


def forward_evidence_lines(forward):
    if forward is None:
        return ['公开仓库在结题时点的账户发布证据待核验。']
    account = 'monthly_50_50_base'
    base = forward['progress'][account]
    lines = [
        f"可核验账户数据至 {forward['asOf']}，共 {forward['returnIntervals']} 个收益区间。"
        f"基准费用月度 50/50 组合累计净收益 {percent(base['netReturn'])}，"
        f"最大收盘回撤 {percent(base['maxCloseDrawdown'])}。",
        f"累计佣金、税费和滑点合计 {float(base['totalCostCny']):,.2f} 元。"
        f"同期净收益比纯债 {100 * base['netReturnVsBond']:+.2f} 个百分点，"
        f"比现金 {100 * base['netReturnVsCash']:+.2f} 个百分点。",
        '',
        '| 观察期限 | 周年日 | 状态 | 核验期末 | 净年化 | 4%～5% 目标对照 | 最大收盘回撤 | 回到前高 |',
        '| --- | --- | --- | --- | ---: | --- | ---: | --- |',
    ]
    for step in forward['milestones']:
        months = step['months']
        state = ACCOUNT_STATES[step['state']]
        stats = step['accounts'] if step['state'] == 'complete' else None
        value = stats[account] if stats else None
        if value is None:
            lines.append(f"| {months} 个月 | {step['anniversary']} | {state} | — | — | 待核验 | — | — |")
            continue
        annualized = value['netAnnualized']
        if annualized is None:
            target = '观察未满一年'
        elif value['atLeast5Pct']:
            target = '达到 5% 门槛'
        elif value['atLeast4Pct']:
            target = '达到 4% 门槛'
        else:
            target = '低于 4% 门槛'
        recovery = value['recovery']
        recovered = (recovery['recoveredOn'] or '期末仍在回撤中') if recovery else '无收盘回撤'
        line = f"| {months} 个月 | {step['anniversary']} | {state} | {step['endSession']} | "
        lines.append(line + f"{percent(annualized) if annualized is not None else '—'} | {target} | "
                     f"{percent(value['maxCloseDrawdown'])} | {recovered} |")
    for step in forward['milestones']:
        proof = step.get('publication')
        if step['state']=='complete' and proof and proof.get('checkpointAsOf',step['endSession'])!=step['endSession']:
            lines.extend(['', f"{step['months']} 个月的 {step['endSession']} 估值随 "
                               f"{proof['checkpointAsOf']} 检查点于 {proof['availableAt']} 发布。"])
    lines.extend(['', '周年复盘使用固定策略、基准费用和期末收盘估值。12 个月和 24 个月窗口共享同一起点，'
                      '长期表现的证据随观察期积累。'])
    return lines


def render(result):
    report = result['evaluation']
    lines = ['# ETF 独立前瞻研究 12 个月结题报告','',
             f"正式观察起点 {report['studyOrigin']['date']}，结题周年 {report['finalOn']}。"
             f"本报告按 {report['asOf']} 的封存评估复算。",'',
             f"评估归档 SHA256 `{result['evaluationReceipt']['archiveSha256']}`。"
             f"公开证据链末端清单 SHA256 `{result['publishedManifestSha256']}`。",'']
    if 'publicReadback' in result:
        proof = result['publicReadback']
        scope = proof.get('readbackScope')
        details = ''
        if scope == 'catalog_manifests':
            details = f"登记的 {proof['filesReadBack']} 个文件覆盖公开目录、清单、索引和批次回执。"
        elif scope == 'complete_evidence_chain':
            details = f"登记的 {proof['filesReadBack']} 个文件包含归档原件。"
        lines.extend([
            f"按 {result['publicReadbackAsOf']} 查询，公开证据共 {proof['batchCount']} 批，"
            f"末批由 GitHub 于 {proof['verifiedAt']} 读回核验。{details}", '',
        ])
    lines.extend([
        f'正式比较每组至少需要 {MIN_TEST} 个成对日期、{MIN_QUARTERS} 个样本外季度，含政策组另需 {MIN_EVENTS} 个独立事件。','',
        '| 比较 | 成对日期 | 尚缺日期 | 样本外季度 | 尚缺季度 | 独立政策事件 | 尚缺事件 | 结果 |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |',
    ])
    for name,group in report['comparisons'].items():
        row, missing = group['score'], group['shortfall']
        events = f"{row['independentEvents']} | {missing['policyEvents']}" if name in ('policy','combined') else '— | —'
        lines.append(f"| {VARIANTS[name]} | {row['completedPairs']} | {missing['pairs']} | "
                     f"{row['quarters']} | {missing['folds']} | {events} | {OUTCOMES[row['status']]} |")

    main = report['comparisons']['combined']
    score = main['score']
    if 'baselineMae' in score:
        lines.extend(['','## 主要比较',''])
        for index,label in enumerate(('五日净收益','五日最大回撤')):
            base,expanded=percent(score['baselineMae'][index]),percent(score['expandedMae'][index])
            interval=score['pairedImprovementInterval']
            limits='区间待核验' if interval is None else '至'.join(f'{100*value:.3f} 个百分点' for value in interval[index])
            lines.append(f'- {label}平均绝对误差为 {base} 和 {expanded}，配对改善区间为 {limits}。')
    intervals = result.get('blockIntervalAudit', {}).get('reconciledComparisons', {})
    if intervals:
        counts = '、'.join(f"{VARIANTS[name]} {row['validResamples']}/{row['resamples']}"
                          for name,row in intervals.items())
        lines.extend(['', f'有效区块重抽样为 {counts} 次。'])
    fold_audit = result.get('foldErrorAudit')
    if fold_audit:
        lines.extend(['','## 各样本外季度的配对误差','',
                      '正差值表示扩展模型误差较低，单位为百分点。空白季度保留在表中。',
                      '', '| 比较 | 季度起止（不含末日） | 成对日 / 可用窗口 | 收益 MAE（基线 / 扩展） | 收益差值 | 回撤 MAE（基线 / 扩展） | 回撤差值 |',
                      '| --- | --- | ---: | ---: | ---: | ---: | ---: |'])
        for variant, folds in fold_audit['reconciledComparisons'].items():
            for fold in folds:
                values = []
                for index in range(2):
                    if fold['pairedDays']:
                        left, right = percent(fold['baselineMae'][index]), percent(fold['expandedMae'][index])
                        diff = 100*fold['meanPairedImprovement'][index]
                        values.extend([f'{left} / {right}',f'{diff:+.3f}'])
                    else:
                        values.extend(['—','—'])
                lines.append(f"| {VARIANTS[variant]} | {fold['start']} 至 {fold['end']} | "
                             f"{fold['pairedDays']} / {fold['eligibleCalendarDays']} | "
                             + ' | '.join(values) + ' |')
    costs = main['economics']
    lines.extend(['','## 非重叠窗口经济对照','',
                  f"按预登记日历选了 {costs['selectedWindows']} 个窗口，其中 {costs['matchedWindows']} 个可同日核对。"])
    economic_audit = result.get('economicAudit', {}).get('reconciledComparisons', {})
    if economic_audit:
        lines.extend([
            '',
            '下表为各组同一已核对窗口的平均差额，计算方向为扩展模型减量价基线。单组覆盖可不同。',
            '各档费用分别列出收益较高、相同及较低的次数。',
            '',
            '| 比较 | 费用 | 同期核对 / 预选 | 目标配比不同窗口 | 收益 较高 / 相同 / 较低 | 净收益差（百分点） | 最大回撤差（百分点） | 佣金差（元） | 滑点差（元） |',
            '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
        ])
        for variant, proof in economic_audit.items():
            effects = proof['pairedEffects']
            for scenario, label in FEE_NAMES.items():
                row = effects['scenarios'][scenario]
                changes = row['meanChanges']
                lines.append(f"| {VARIANTS[variant]} | {label} | {proof['matchedWindows']} / {proof['selectedWindows']} | "
                             f"{effects['allocationChangedWindows']} | {row['higherReturnWindows']} / "
                             f"{row['equalReturnWindows']} / {row['lowerReturnWindows']} | "
                             f"{100*float(changes['terminalReturn']):+.3f} | {100*float(changes['maxDrawdown']):+.3f} | "
                             f"{float(changes['commission']):+.2f} | {float(changes['slippage']):+.2f} |")
    if costs.get('averages'):
        lines.extend(['','| 配置 | 费用情景 | 平均五日净收益 | 平均最大回撤 | 平均佣金 | 平均滑点 | 平均期末可用现金 | 有未成交窗口 |',
                      '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |'])
        names=dict(fixed_50_50='固定 50/50',bond_only='只持国债',baseline='量价基线配置',expanded='全数据配置')
        for key,scenarios in costs['averages'].items():
            for scenario, label in FEE_NAMES.items():
                row = scenarios[scenario]
                available = row['availableCash']
                cash = '待核验' if available is None else f"{float(available):,.2f} 元（{row['availableCashKnownWindows']} 期）"
                lines.append(f"| {names[key]} | {label} | {percent(row['terminalReturn'])} | {percent(row['maxDrawdown'])} | "
                             f"{float(row['commission']):.2f} 元 | {float(row['slippage']):.2f} 元 | "
                             f"{cash} | {row['windowsWithUnfilledOrders']} |")
    study = result.get('annualCollectionCoverage')
    if study is not None:
        counts = study['qualifiedAtActualDecision']
        acquisition = study['acquisition']
        lines.extend(['','## 全年采集覆盖','',
                      f"观察区间截至 {study['studyEndBefore']} 前，共 {acquisition['expected']} 个已核应采日，"
                      f"{acquisition['qualified']} 日有合格归档。"
                      f"其中 {counts.get('available_at_decision',0)} 日的完整归档赶上实际盘前决定，"
                      f"{counts.get('after_decision_by_deadline',0)} 日在实际决定以后、08:55 截止以前就绪。"])
        missing = acquisition['missingCalendarYear']
        if missing is not None:
            lines.append(f"{missing} 年交易日历仍有待核日期，分母按当前已核日历列出。")
    accounting = result.get('sampleLedger',{}).get('holdoutAccounting')
    if accounting is not None:
        lines.extend(['','## 样本外候选日期对账','',
                      '| 季度起点 | 已到截止的核验交易日 | 可评估窗口 | 跨季度 | 日历待核的已知尾部 |',
                      '| --- | ---: | ---: | ---: | ---: |'])
        for fold in accounting['folds']:
            lines.append(f"| {fold['startOn']} | {fold['verifiedDueDays']} | {len(fold['eligibleDueEntries'])} | "
                         f"{len(fold['crossBoundaryDueEntries'])} | {len(fold['unresolvedTailDueEntries'])} |")
        lines.append('各组已配对日期、独立持有日和具体排除原因见逐日复算明细。')
        if capacity := accounting.get('pairCapacity'):
            lines.extend(['','| 比较组 | 已配对日 | 有封存预测待核标签 | 已过截止无可用预测 | 已知未来窗口 | 按现有预测证据推算的配对上限 |',
                          '| --- | ---: | ---: | ---: | ---: | ---: |'])
            for variant,row in capacity.items():
                upper = row['pairUpperBoundWithoutForecastRecovery']
                upper = '日历待核验' if upper is None else str(upper)
                lines.append(f"| {VARIANTS[variant]} | {row['pairedDays']} | {row['sealedForecastsAwaitingVerifiedLabel']} | "
                             f"{row['pastWithoutUsableForecast']} | {row['futureVerifiedEntries']} | {upper} |")
            lines.append('上限假设未来已核验窗口均完成配对，且暂未核到的过去预测未被恢复。')
    policy_events = result.get('sampleLedger',{}).get('policyEventAccounting')
    if policy_events is not None:
        lines.extend(['','## 独立政策事件原文对账','',
                      f"研究开始前已有 {len(policy_events['reviewedBeforeOrigin'])} 个审核事件。"
                      f"观察期间首次可用的审核事件共 {len(policy_events['reviewedDuringStudy'])} 个。",
                      '各比较组计入的事件、关联预测日期和首版官方原文见复算明细。'])
    midterm = result.get('midtermEvidence')
    if midterm is not None:
        lines.extend(['','## 六个月中期复盘','',f"固定证据截止为 {midterm['cutoffAt']}。"])
        if midterm['status']=='reproduced':
            receipt, review = midterm['firstReceipt'], midterm['review']
            days, policy = review['acquisition'], review['policy']
            policy_count = '待核验' if policy['status']!='verified' else str(len(policy['independentEventIds']))
            lines.extend([
                f"首次归档 SHA256 为 `{receipt['archiveSha256']}`，于 {receipt['archiveVerifiedAt']} 核验。",
                f"中期合格采集日为 {days['qualified']}/{days['expected']}，独立政策事件数为 {policy_count}。",
                f"共 {midterm['verifiedCopies']} 份评估归档中的中期复盘与原截止复算一致。",
            ])
        else:
            lines.append('截至结题评估时点，公开证据中暂无可核验的中期复盘。')
        if midterm['missingReviewArchives']:
            lines.append(f"另有 {len(midterm['missingReviewArchives'])} 份到期后的评估归档缺中期复盘，"
                         "清单见复算明细。")
        if midterm.get('holdoutAccounting') is not None:
            rows = midterm['holdoutAccounting']['folds']
            cross = sum(len(row['crossBoundaryDueEntries']) for row in rows)
            unknown = sum(len(row['unresolvedTailDueEntries']) for row in rows)
            lines.append(f"中期截止时另有 {cross} 个已核跨季度日期，"
                         f"以及 {unknown} 个因日历缺证待核的已知尾部日期。")
        continuity = midterm.get('collectionContinuity')
        if continuity is not None:
            counts = continuity['qualifiedAtActualDecision']
            scope = ("从研究起点至中期截止，"
                     if continuity.get('scope')=='from_study_origin'
                     else f"首 {continuity['targetSessions']} 个应采交易日中，")
            lines.append(f"{scope}已核 {continuity['trackedSessions']} 个应采日。"
                         f"其中 {counts.get('available_at_decision',0)} 日在实际决定前已取得完整归档，"
                         f"{counts.get('after_decision_by_deadline',0)} 日在决定之后仍赶上 08:55 截止。")
    lines.extend(['','## 原 18 户模拟账户',''])
    account_readback = result.get('forwardPublicReadback')
    if account_readback is not None and account_readback['status']=='verified':
        lines.append(f"账户采用评估截止前已估值、查阅截止前已读回的 {account_readback['valuationThrough']} 检查点。"
                     f"GitHub 核验时点为 {account_readback['verifiedAt']}。")
    lines.extend(forward_evidence_lines(result['forward']))
    if 'forwardAccounting' in result:
        accounting = result['forwardAccounting']
        lines.extend(['', f"逐户复算 {accounting['verifiedValuations']} 条收盘账本，"
                      "逐日对账价格损益、分红、费用、现金和应收。"])
        opening = accounting.get('openingEvidence')
        if opening is not None:
            days = '、'.join(row['session'] for row in opening['checkpoints'])
            first = opening['firstBoundPublication']
            lines.append(f"原始检查点 {days} 与后续账本逐户对账。"
                         f"最早可核验前后指针的发布时间为 {first['availableAt']}，"
                         f"接续 {first['predecessorSession']} 日检查点。")
            if account_readback is not None:
                lines.append('这段起始账本的时间来自 Ubuntu 操作回执。其 GitHub 核验范围见所选账户读回回执。')
        completed = [str(review['months']) for review in accounting.get('anniversaryEvidence', ())
                     if review['checkedAccounts']]
        if completed:
            lines.append(f"已从逐日账本独立复算 {'、'.join(completed)} 个月的周年收益、门槛、"
                         "最大回撤的恢复日期、成交笔数及分项费用。")
        if accounting['fillsOutsideDailyRange']:
            lines.append(f"有 {accounting['fillsOutsideDailyRange']} 笔场景成交价超出对应 ETF 当日价格范围。"
                         "逐笔价格及超出金额见账本复算明细。")
    label_audit = result['labelAudit']
    forecast_audit = result['forecastAudit']
    lines.extend(['','## 模型、预测和标签复算','',
                  f"复算 {forecast_audit['reproducedForecasts']} 份预测，"
                  f"并从封存的决策和标签重建 {forecast_audit['reproducedModels']} 份模型的训练样本。"])
    cohorts = result.get('trainingCohortAudit')
    if cohorts is not None:
        lines.append(f"按三个预登记折核验了 {cohorts['verifiedModels']} 份训练封存。"
                     "各折的训练日期、跨折排除、其他缺口及未产出预测的封存见复算明细。")
    if 'trainingLabelAudit' in result:
        lines.append(f"从各模型训练引用的行情与费用原件独立复算 "
                     f"{result['trainingLabelAudit']['verified']} 个不同标签归档。")
    if 'decisionFeatureAudit' in result:
        lines.append(f"从来源原件独立重算 {result['decisionFeatureAudit']['verified']} 份训练和预测引用的盘前决策。")
    lines.extend([f"评估引用的 {label_audit['reproduced']} 个不同日期已按原时点复算，"
                  f"其中 {label_audit['complete']} 份完整标签、{label_audit['missing']} 份缺证记录。",
                  '', '[完整评估、各日采集与入样证据、复算清单、各费用情景和 18 户原口径](result.json)', ''])
    return '\n'.join(lines)


def publication_catalog_at(project, catalog, manifest):
    """Select the catalog prefix ending at a previously published manifest."""
    if manifest == catalog['seed']['manifestSha256']:
        return dict(catalog,batches=[],head=dict(batchId=None,manifestSha256=manifest))
    for count, row in enumerate(catalog['batches'], 1):
        receipt = read(safe_path(project,row['receipt']))
        if receipt['packManifestSha256'] == manifest:
            return dict(catalog,batches=catalog['batches'][:count],
                        head=dict(batchId=row['batchId'],manifestSha256=manifest))
    raise ValueError('Requested publication manifest is not in the public catalog')


def run(project, destination, *, archive=None, publication_manifest=None, public_readback_as_of=None):
    readback = {}
    if public_readback_as_of is not None:
        if publication_manifest is not None:
            raise ValueError('Choose a public read-back time or an explicit publication manifest')
        proof, catalog = public_readback_selection(project,public_readback_as_of)
        readback = dict(publicReadbackAsOf=public_readback_as_of.isoformat(), publicReadback=proof)
        if catalog is None:
            return dict(status='public_evidence_'+proof['status'],**readback)
    else:
        catalog = read(project/CATALOG)
        if publication_manifest is not None:
            catalog = publication_catalog_at(project,catalog,publication_manifest)
    with TemporaryDirectory(prefix='etf-closeout-') as temp:
        evidence = Path(temp)/'evidence'
        provenance = audit(project,catalog,destination=evidence)
        root, store = evidence/'ledger', evidence/'pack/archive'
        result=from_evidence(project,root,store,provenance,archive=archive,public_readback_as_of=public_readback_as_of)
        result.update(readback)
        if result['status']=='ready':
            report = result['evaluation']
            observed = instant(report['asOf'])
            result['midtermEvidence'] = verify_midterm_review(project,root,store,observed)
            result['sampleLedger'] = sample_ledger(root,store,observed,assessment=(result['evaluationReceipt'],report),
                                                  include_fold_accounting=True)
            continuity = audit_study_coverage(root,store,observed,include_decision_timing=True,
                                            study_origin=report['studyOrigin'],
                                            study_end_before=date.fromisoformat(report['finalOn']))
            reconcile_study_coverage(continuity,result['sampleLedger'])
            result['annualCollectionCoverage'] = continuity
            if result['forward'] is not None:
                forward = result['forward']
                account_time = (observed if public_readback_as_of is None
                                else instant(result['forwardPublicReadback']['hostReadyAt']))
                accounting = audit_forward_accounts(project,account_time,milestones=forward['milestones'],
                                                    progress=forward['progress'])
                if accounting.get('checkpointSha256') != forward['checkpointSha256']:
                    raise ValueError('Forward accounting audit uses a different published checkpoint')
                if (public_readback_as_of is not None
                        and accounting.get('operation') != result['forwardPublicReadback']['operation']):
                    raise ValueError('Forward accounting audit uses a different GitHub publication')
                result['forwardAccounting'] = accounting
    if result['status']!='ready':
        return result
    document=render(result)
    destination.mkdir(parents=True,exist_ok=False)
    create(destination/'result.json',result)
    with (destination/'README.md').open('x',encoding='utf-8',newline='\n') as output:
        output.write(document)
    if 'forwardPublicReadback' in result:
        readback['forwardPublicReadback'] = result['forwardPublicReadback']
    return dict(status='ready',evaluationArchiveSha256=result['evaluationReceipt']['archiveSha256'],
                publishedThrough=result['publishedThrough'],
                publishedManifestSha256=result['publishedManifestSha256'],**readback)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path,help='New directory for the reproducible closeout')
    parser.add_argument('--archive',help='Reproduce a published evaluation by its archive SHA256')
    publication = parser.add_mutually_exclusive_group()
    publication.add_argument('--publication-manifest',help='Restore only through this public evidence manifest SHA256')
    publication.add_argument('--public-readback-as-of',type=instant,
                             help='Use only the GitHub catalog already verified at this timestamp')
    args=parser.parse_args()
    if args.archive is not None and not ARCHIVE_ID.fullmatch(args.archive):
        parser.error('Expected a 64-character evaluation SHA256')
    if args.publication_manifest is not None and not ARCHIVE_ID.fullmatch(args.publication_manifest):
        parser.error('Expected a 64-character publication manifest SHA256')
    if args.public_readback_as_of is not None and args.public_readback_as_of > datetime.now(timezone.utc):
        parser.error('Public read-back time cannot be in the future')
    result=run(ROOT,args.output,archive=args.archive,publication_manifest=args.publication_manifest,
               public_readback_as_of=args.public_readback_as_of)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))


if __name__ == '__main__':
    main()
