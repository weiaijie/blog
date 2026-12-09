"""Reconcile five-session marks directly from entry orders, cash and admitted closes."""
from datetime import date
from decimal import Decimal

from observation_label_readiness import input_readiness, window_consistency
from observation_price_inputs import admitted_prices
from etf_research.baselines import RULES, SCENARIOS, SYMBOLS, debit, fill_price, guard_reason, targets
from etf_research.observation_experiment import CAPITAL, HORIZON
from etf_research.policy_events import instant


def entry_orders(data, anchor, entry, opening, weight, costs):
    weights = dict(zip(SYMBOLS, (weight, 1-weight), strict=True))
    previous = {symbol: data.bars[symbol][anchor].close for symbol in SYMBOLS}
    requested = targets(weights, CAPITAL, previous)
    cash = CAPITAL
    orders = {}
    for symbol, target in requested.items():
        if not target:
            continue
        bar = data.bars[symbol][entry]
        fill = fill_price(bar.open, 'buy', costs)
        status = opening[symbol]
        reason = ('opening_blocked' if status == 'blocked' else
                  guard_reason(bar.open, previous[symbol], fill, ex_day=status == 'known_ex_dividend_day'))
        if reason is None and fill > bar.high:
            reason = 'outside_daily_range'
        units, fee = 0, Decimal(0)
        if reason is None:
            lot = RULES[symbol].lot_size
            units = min(target, int(cash/(fill*lot))*lot)
            while units and debit(units, fill, costs) > cash:
                units -= lot
            charge = debit(units, fill, costs) if units else Decimal(0)
            fee = charge-units*fill
            cash -= charge
            reason = 'filled' if units == target else 'cash_limited'
        orders[symbol] = dict(requested=target, filled=units, reason=reason, openCny=str(bar.open),
                              proposedFillCny=str(fill), dailyHighCny=str(bar.high),
                              fillCny=str(fill) if units else None, commissionCny=str(fee),
                              slippageCny=str(units*(fill-bar.open)))
    return cash, orders


def audit_book(data, anchor, sessions, opening, weight, costs):
    cash_at_entry, orders = entry_orders(data, anchor, sessions[0], opening, weight, costs)
    holdings = {symbol: order['filled'] for symbol, order in orders.items()}
    distributions = [(event, Decimal(holdings.get(event.symbol, 0))*event.per_share) for event in data.dividends
                     if sessions[0] <= event.record_date <= sessions[-1]]
    rows = []
    for day in sessions:
        cash = cash_at_entry + sum(amount for event,amount in distributions if event.pay_date <= day)
        receivable = sum(amount for event,amount in distributions if event.ex_date <= day < event.pay_date)
        withheld = sum(amount for event,amount in distributions if event.pay_date == day)
        market_values = {symbol: holdings.get(symbol, 0)*data.bars[symbol][day].close for symbol in SYMBOLS}
        equity = cash + receivable + sum(market_values.values())
        rows.append(dict(day=str(day), cashCny=str(cash), availableCashCny=str(cash-withheld),
                         dividendReceivableCny=str(receivable), equityCny=str(equity),
                         marketValuesCny={symbol:str(value) for symbol,value in market_values.items()}))
    return dict(orders=orders, daily=rows,
                commissionCny=str(sum(Decimal(order['commissionCny']) for order in orders.values())),
                slippageCny=str(sum(Decimal(order['slippageCny']) for order in orders.values())))


def match_sealed_book(book, expected):
    marks = [CAPITAL, *[Decimal(row['equityCny']) for row in book['daily']]]
    end = book['daily'][-1]
    orders = {symbol:{key:row[key] for key in ('requested', 'filled', 'reason')}
              for symbol,row in book['orders'].items()}
    peak = CAPITAL
    drawdown = Decimal(0)
    for mark in marks:
        peak = max(peak, mark)
        drawdown = max(drawdown, 1-mark/peak)
    calculated = dict(terminalReturn=marks[-1]/CAPITAL-1, maxDrawdown=drawdown,
                      endingCash=Decimal(end['cashCny']), availableCash=Decimal(end['availableCashCny']),
                      dividendReceivable=Decimal(end['dividendReceivableCny']),
                      commission=Decimal(book['commissionCny']), slippage=Decimal(book['slippageCny']))
    if (marks != list(map(Decimal, expected['marks'])) or orders != expected['orders']
            or any(value != Decimal(expected[name]) for name,value in calculated.items())):
        raise ValueError('Independent cash and price marks disagree with the sealed label')


def accounting_cases(dataset, anchor, sessions, opening):
    return {name:{scenario:audit_book(dataset, anchor, sessions, opening, weight, cost)
                  for scenario,cost in SCENARIOS.items()}
            for name,weight in (('stock_bond_50_50', Decimal('.5')), ('bond_100', Decimal(0)))}


def match_sealed_cases(cases, sealed):
    if set(cases) != set(sealed):
        raise ValueError('Independent accounting and the label use different allocations')
    for name, books in cases.items():
        if set(books) != set(sealed[name]):
            raise ValueError('Independent accounting and the label use different fee scenarios')
        for scenario,book in books.items():
            match_sealed_book(book, sealed[name][scenario])
    return dict(matchedCases=sum(map(len,cases.values())), marksPerCase=HORIZON+1)


def compare_preseal(expectation, label, observed, code_hashes):
    """Compare the earlier diagnostic with a replayed formal label at the public cutoff."""
    version = expectation['schemaVersion']
    if (version not in (1, 2) or expectation['status'] != 'verified_preseal_comparison'
            or expectation['scheduledLabelArchiveSha256'] is not None):
        raise ValueError('Expected an independent pre-seal comparison without a formal label')
    entry = expectation['entryDay']
    available = instant(expectation['marketEvidenceAvailableAt'])
    market_cutoff = instant(expectation['marketAsOf']) if version == 2 else available
    fields_to_compare = (('terminalReturn', 'terminalReturn'), ('maxDrawdown', 'maxDrawdown'),
                         ('commission', 'commissionCny'), ('slippage', 'slippageCny'))
    if version == 2:
        prices = expectation['marketEvidence']
        if (not prices or available != max(instant(source['readyAt']) for source in prices.values())
                or available > market_cutoff
                or instant(expectation['independentPublicCutoff']) > market_cutoff):
            raise ValueError('Pre-seal evidence readiness does not match the recorded market cutoff')
        fields_to_compare += (('endingCash', 'endingCashCny'), ('availableCash', 'availableCashCny'),
                              ('dividendReceivable', 'dividendReceivableCny'))
    summary = dict(entryDay=entry, expectationEvidenceAvailableAt=available.isoformat(),
                   labelArchiveSha256=None, inputDifferences=[], resultDifferences=[],
                   matchedCases=0, matchedMarks=0)
    if version == 2:
        summary['expectationMarketCutoff'] = market_cutoff.isoformat()
    if market_cutoff > observed:
        return dict(summary, status='preseal_evidence_after_cutoff')

    receipt = label['receipt']
    if receipt is None:
        return dict(summary, status='awaiting_formal_label')
    summary['labelArchiveSha256'] = receipt['archiveSha256']
    window = label['reproducedPayload']
    if window['entryDay'] != entry:
        raise ValueError('Pre-seal comparison and official label refer to different decisions')
    if window['labels'] is None:
        return dict(summary, status='formal_label_missing_inputs', gaps=window['gaps'])
    if version == 2:
        formal_cutoff = instant(window['observedAt'])
        summary['formalEvidenceCutoff'] = formal_cutoff.isoformat()
        if market_cutoff >= formal_cutoff:
            return dict(summary, status='preseal_cutoff_not_before_formal')

    differences = summary['inputDifferences']
    days = expectation['holdingDays']
    anchor = expectation['anchorDay']
    if anchor != window['anchorDay'] or days != window['sessions']:
        differences.append('holding_window')
    if not (window['decision']['path'] == expectation['decision']['decisionPath']
            and window['decision']['archiveSha256'] == expectation['decision']['archiveSha256']):
        differences.append('decision')
    if sorted(expectation['openingReceipts'], key=lambda item: item['receipt']) != sorted(
            window['openingEvidence'], key=lambda item: item['receipt']):
        differences.append('opening_receipts')
    if (expectation['protocolSha256'] != code_hashes.get('PROTOCOL_OBSERVATION_V1.md')
            or expectation['ledgerEngineSha256'] != code_hashes.get('src/etf_research/observation_experiment.py')):
        differences.append('protocol_or_engine')
    expected_prices = expectation['marketEvidence']
    actual_prices = window['prices']
    price_days = (anchor, *days)
    if set(expected_prices) != set(price_days):
        raise ValueError('Pre-seal comparison has missing or unexpected price evidence dates')
    for day in price_days:
        if expected_prices.get(day) != actual_prices.get(day):
            differences.append(f'price_evidence:{day}')
    if differences:
        return dict(summary, status='different_input_versions')

    comparisons = expectation['cases']
    if set(comparisons) != set(window['labels']):
        raise ValueError('Pre-seal comparison and official label use different allocations')
    mark_dates = ('initial_cash', *days)
    for allocation, group in comparisons.items():
        sealed = window['labels'][allocation]
        if set(group) != set(sealed):
            raise ValueError('Pre-seal comparison and official label use different fee scenarios')
        for scenario, expected in group.items():
            actual = sealed[scenario]
            if set(expected['marks']) != set(mark_dates) or len(actual['marks']) != len(mark_dates):
                raise ValueError('Pre-seal comparison has missing or unexpected value dates')
            fields = [f'marks:{day}' for day, value in zip(mark_dates, actual['marks'], strict=True)
                      if Decimal(expected['marks'][day]) != Decimal(value)]
            summary['matchedMarks'] += len(mark_dates) - len(fields)
            for key, source in fields_to_compare:
                if Decimal(actual[key]) != Decimal(expected[source]):
                    fields.append(key)
            orders = {symbol: {key: row[key] for key in ('requested', 'filled', 'reason')}
                      for symbol, row in expected['orders'].items()}
            if actual['orders'] != orders:
                fields.append('orders')
            if fields:
                summary['resultDifferences'].append(dict(allocation=allocation, scenario=scenario, fields=fields))
            else:
                summary['matchedCases'] += 1
    return dict(summary, status='different_results' if summary['resultDifferences'] else 'matched')


def reconcile_complete_payload(project, payload):
    """Cross-audit a complete label after the original-cutoff engine replay has passed."""
    sessions = tuple(map(date.fromisoformat, payload['sessions']))
    anchor = date.fromisoformat(payload['anchorDay'])
    if len(sessions) != HORIZON or str(sessions[-1]) != payload['lastSession']:
        raise ValueError('Independent accounting requires the full recorded window')
    bound = payload['prices'][payload['lastSession']]
    ready_at = instant(bound['readyAt'])
    if ready_at > instant(payload['observedAt']):
        raise ValueError('Final close became available after the original label cutoff')
    final = admitted_prices(project, sessions[-1], ready_at,
                            allow_catchup=payload.get('priceEvidenceVersion')==2)
    if (final is None or final['evidence'] != bound['evidence']
            or final.get('publicationThrough') != bound.get('publicationThrough')
            or instant(final['availableAt']) != ready_at):
        raise ValueError('Independent accounting could not bind the final close to the sealed label')
    cases = accounting_cases(final['data'], anchor, sessions, payload['opening'])
    return dict(match_sealed_cases(cases, payload['labels']), verifiedAtCutoff=payload['observedAt'])


def audit_label_accounting(project, root, store, entry, observed, decision, label):
    sealed = label['reproducedPayload']
    cutoff = instant(sealed['observedAt']) if sealed is not None else observed
    result = dict(entryDay=str(entry), asOf=observed.isoformat(), accountingCutoff=cutoff.isoformat(),
                  labelStatus=label['status'], labelArchiveSha256=(label['receipt'] or {}).get('archiveSha256'))
    allow_catchup = sealed is None or sealed.get('priceEvidenceVersion')==2
    readiness = input_readiness(project, root, store, entry, cutoff, decision, label,
                                allow_catchup=allow_catchup)
    complete = sealed is not None and sealed['labels'] is not None
    if not readiness or readiness.get('opening', {}).get('status') != 'opening_matched':
        if complete:
            raise ValueError('Sealed label is complete but its opening or price evidence did not verify')
        return dict(result, status='opening_or_prices_unverified', verifiedPrefix=[], cases={})

    prices = readiness['prices']
    source_days = []
    datasets = {}
    for source in prices:
        if source['status'] != 'verified':
            break
        day = date.fromisoformat(source['day'])
        found = admitted_prices(project, day, instant(source['readyAt']),
                                allow_catchup=allow_catchup and source['role']=='holding')
        if found is None or found['evidence'] != source['evidence']:
            raise ValueError(f'Price evidence changed during the label accounting audit for {day}')
        datasets[day] = found['data']
        source_days.append(day)
    anchor, *sessions = source_days
    result.update(anchorDay=str(anchor), verifiedPrefix=list(map(str, sessions)),
                  priceEvidence=prices[:len(source_days)], openingReceipts=readiness['opening']['receipts'],
                  missingOrUnverifiedCloses=[source for source in prices[1:] if source['status'] != 'verified'])
    dataset = datasets[sessions[-1]]
    consistency = window_consistency(datasets,sessions[0],sessions[-1])
    reasons = {reason for issues in consistency['conflicts'].values() for reason in issues}
    if 'published_price_revision_or_missing_day' in reasons:
        if complete:
            raise ValueError('Sealed label is complete but admitted price versions conflict')
        return dict(result, status='price_versions_conflict', cases={})

    if 'published_dividend_version_conflict' in reasons:
        if complete:
            raise ValueError('Sealed label is complete but admitted dividend versions conflict')
        return dict(result, status='dividend_versions_conflict', cases={})

    opening = readiness['opening']['matched']
    cases = accounting_cases(dataset, anchor, sessions, opening)
    if not complete:
        return dict(result, status='diagnostic_marks_only', cases=cases)
    match_sealed_cases(cases, sealed['labels'])
    return dict(result, status='sealed_label_reconciled', cases=cases)
