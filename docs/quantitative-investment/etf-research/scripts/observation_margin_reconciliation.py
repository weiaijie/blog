"""Reconcile Shanghai financing balances and check the frozen buy-share input."""
from datetime import date, timedelta
from decimal import Decimal

from collect_sse_research_day import announced_pages, margin_row
from market_state_pilot import CODES, amount, financing_detail, result, turnover
from observation_decision_status import decision_row
from observation_status import archive_index, expected_days
from etf_research.admission import completed_date
from etf_research.evidence_archive import safe_path
from etf_research.observation_decision_receipt import DECISIONS
from etf_research.observation_slots import scheduled_slot
from etf_research.policy_events import instant
from etf_research.publication import read

FIELDS = ('rzye', 'rzmre', 'rzche')
BUY_SHARE = 'stockFinancingBuyShare'


def read_capture(root, receipt, record):
    coverage = record['coverage']
    folder = safe_path(root, coverage['evidence']['sse']['path'])
    run = read(folder/'run.json')
    day = date.fromisoformat(run['date'])
    prior = date.fromisoformat(run['previousDate'])
    key = day.strftime('%Y%m%d')
    requests = {item['name']: item for item in read(folder/'requests.json')}
    pages = (2 if run.get('schemaVersion', 1)==1
             else announced_pages(folder, key, requests[f'detail_{key}_1']))
    sealed_turnover = coverage['market']['turnoverCny']
    traded = turnover(folder, key) if sealed_turnover is not None else None
    if traded is not None and traded != Decimal(sealed_turnover):
        raise ValueError(f'Turnover source disagrees with the sealed observation for {day}')
    margin = margin_row(folder, day, prior, traded, pages)
    if margin != coverage['market']['margin'] or day.isoformat() != receipt['session']:
        raise ValueError(f'Financing source disagrees with the sealed observation for {day}')
    summaries = {row['opDate']: row for row in result(folder, 'margin', 'RZRQ_HZ_INFO')['result']}
    detail = {row['stockCode']: row for row in financing_detail(folder, key, pages)}
    totals = {name: sum(amount(row, name) for row in detail.values()) for name in FIELDS}
    current = summaries[key]
    summary_gap = {name: amount(current, name)-totals[name] for name in FIELDS}
    return dict(day=day, prior=prior, margin=margin, detail=detail, totals=totals, summary=current,
                previousSummary=summaries[prior.strftime('%Y%m%d')], summaryGap=summary_gap,
                turnover=str(traded) if traded is not None else None, archive=receipt['archive'], archivedAt=receipt['archiveVerifiedAt'])


def residual_totals(values):
    positives = [value for value in values if value > 0]
    negatives = [value for value in values if value < 0]
    return dict(symbols=len(values), positiveSymbols=len(positives), negativeSymbols=len(negatives),
                zeroSymbols=len(values)-len(positives)-len(negatives),
                positiveCny=sum(positives), negativeCny=sum(negatives), netCny=sum(values))


def decompose(current, previous):
    today, prior = current['detail'], previous['detail']
    common, entered, left = today.keys() & prior.keys(), today.keys() - prior.keys(), prior.keys() - today.keys()
    residuals = {code: amount(today[code], 'rzye')-amount(prior[code], 'rzye')
                 -amount(today[code], 'rzmre')+amount(today[code], 'rzche') for code in common}
    added = sum(amount(today[code], 'rzye')-amount(today[code], 'rzmre')+amount(today[code], 'rzche')
                for code in entered)
    removed = -sum(amount(prior[code], 'rzye') for code in left)
    gap = current['summaryGap']
    previous_summary = amount(current['previousSummary'], 'rzye')
    prior_gap = previous_summary - previous['totals']['rzye']
    bridge = gap['rzye'] - prior_gap - gap['rzmre'] + gap['rzche']
    shared = sum(residuals.values())
    if shared+added+removed+bridge != int(current['margin']['balanceIdentity']['residualCny']):
        raise ValueError(f'Financing decomposition does not add up for {current["day"]}')
    stock_residuals = [value for code, value in residuals.items() if code[:3] in CODES]
    other_residuals = [value for code, value in residuals.items() if code[:3] not in CODES]
    largest = []
    for code in sorted(residuals, key=lambda code: (-abs(residuals[code]), code))[:6]:
        current_balance = amount(today[code], 'rzye')
        prior_balance = amount(prior[code], 'rzye')
        buy = amount(today[code], 'rzmre')
        repayment = amount(today[code], 'rzche')
        largest.append(dict(symbol=code, residualCny=residuals[code], priorBalanceCny=prior_balance,
                            balanceCny=current_balance, buyCny=buy, reportedRepaymentCny=repayment,
                            impliedRepaymentCny=prior_balance+buy-current_balance))
    return dict(sharedSymbols=len(common), sharedResidualCny=shared,
                sharedSymbolsWithNonzeroResidual=sum(value!=0 for value in residuals.values()),
                addedSymbols=sorted(entered), addedResidualCny=added,
                removedSymbols=sorted(left), removedResidualCny=removed,
                changeInSummaryMinusDetailCny=bridge,
                priorSummaryRevisionCny=previous_summary-amount(previous['summary'], 'rzye'),
                sharedScopeResiduals=dict(stockCodes=residual_totals(stock_residuals),
                                          otherCodes=residual_totals(other_residuals)),
                largestShared=largest)


def decision_evidence(root, store, day, following, captures, observed):
    if following is None:
        return dict(status='next_session_unavailable')
    decision = decision_row(root, store, following, observed, planned=True)
    proof = dict(entryDay=str(following), status=decision['status'])
    if decision['status'] != 'eligible_inputs':
        return proof
    selected = decision['latest']
    folder = safe_path(root, f'{DECISIONS}/{following}/{selected["id"]}')
    cell = read(folder/'records/inputs.json')['cells'].get(BUY_SHARE)
    if cell is None:
        return dict(proof, status='no_financing_buy_share')
    references = sorted({item['sha256'] for item in cell['evidence'] if item['root']=='archive'})
    matching = [item['archive'] for item in captures if item['day']==day and item['archive'] in references
                and instant(item['archivedAt']) <= instant(cell['readyAt'])
                and item['margin']['financingBuyShare'] is not None
                and Decimal(item['margin']['financingBuyShare'])==Decimal(cell['value'])]
    verified = cell['asOf']==str(day) and cell['verified'] and bool(matching)
    return dict(proof, status='reproduced' if verified else 'source_not_matched', feature=BUY_SHARE,
                value=cell['value'], readyAt=cell['readyAt'], decisionArchiveSha256=selected['archiveSha256'],
                referencedArchives=references, matchedArchives=matching)


def margin_reconciliation(destination, observed):
    root, store = destination/'ledger', destination/'pack/archive'
    config = read(root/'config/research_observation.json')
    start = date.fromisoformat(config['observationEarliestDate'])
    completed = completed_date(observed)
    calendar, unknown = expected_days(root, start, completed+timedelta(days=31), observed=observed)
    following = dict(zip(calendar, calendar[1:]))
    days = [day for day in calendar if day<=completed]
    entries, issues = archive_index(root, store, config, observed, days=days) if days else ({}, {})
    daily, captures = {}, []
    for day in days:
        for receipt, record in entries.get(str(day), ()):
            if record['coverage'] is None or record['coverage']['market']['margin'] is None:
                continue
            item = read_capture(root, receipt, record)
            captures.append(item)
            if scheduled_slot(record) is not None:
                daily.setdefault(day, item)

    output = []
    for day in days:
        item = daily.get(day)
        check = decision_evidence(root, store, day, following.get(day), captures, observed)
        if item is None:
            output.append(dict(day=str(day), status='no_verified_scheduled_margin', decision=check,
                               archiveIssues=issues.get(str(day),[])))
            continue
        prior = daily.get(item['prior'])
        margin = item['margin']
        output.append(dict(day=str(day), prior=str(item['prior']), status='verified_source',
                           archiveSha256=item['archive'], archivedAt=item['archivedAt'],
                           detailRows=len(item['detail']), summaryMinusDetailCny=item['summaryGap'],
                           priorSummaryBalanceCny=amount(item['previousSummary'],'rzye'),
                           summaryBalanceCny=margin['financingBalanceCny'],
                           balanceResidualCny=int(margin['balanceIdentity']['residualCny']),
                           reconciledFinancingNetCny=margin['reconciledFinancingNetCny'],
                           stockFinancingBuyCny=margin['stockFinancingBuyCny'], turnoverCny=item['turnover'],
                           financingBuyShare=margin['financingBuyShare'],
                           decomposition=decompose(item, prior) if prior else None, decision=check))
    return dict(asOf=observed.isoformat(), calendarUnknownYear=unknown, days=output)
