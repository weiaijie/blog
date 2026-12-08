"""Independently recompute the frozen price and turnover baseline after restoration."""
from collections import Counter
from decimal import Decimal, localcontext
from itertools import pairwise
from math import isclose

from observation_archive import archive_for_day
from observation_decision_status import FIRST_DECISION, SEALED_INPUT, decision_row
from observation_inputs import date_context, turnover_warmup
from observation_price_inputs import SYMBOLS, admitted_prices
from observation_status import expected_days
from etf_research.evidence_archive import safe_path
from etf_research.observation_decision_receipt import DECISIONS
from etf_research.observation_experiment import BASE
from etf_research.official_history import parse_dayk
from etf_research.policy_events import TZ, instant
from etf_research.publication import read


ABS_TOLERANCE = 1e-12


def price_statistics(closes, cash):
    """Compute the two compounded returns and the population daily standard deviation."""
    if len(closes) != 21 or len(cash) != 20:
        raise ValueError('Price audit requires 21 closes and 20 ex-date amounts')
    with localcontext() as ctx:
        ctx.prec = 44
        ratios = [(current + amount) / previous
                  for (previous, current), amount in zip(pairwise(closes), cash, strict=True)]

        def compound(values):
            product = Decimal(1)
            for ratio in values:
                product *= ratio
            return product - 1

        mean = sum(ratios) / 20
        deviation = (sum((ratio - mean)**2 for ratio in ratios) / 20).sqrt()
        return compound(ratios[-5:]), compound(ratios), deviation


def verify_input(inputs, key, value, received, dependencies, refs):
    cell = inputs['cells'][key]
    cutoff = instant(inputs['evidenceCutoff'])
    if (cell['asOf'] != inputs['anchorDay'] or cell['verified'] is not True
            or cell['receivedAt'] != received or cell['dependencyReadyAt'] != sorted(set(dependencies))
            or cell['evidence'] != refs or cell['readyAt'] != inputs['computedAt']
            or max(instant(received), *map(instant, dependencies)) > cutoff
            or cutoff > instant(cell['readyAt'])
            or not isclose(float(cell['value']), float(value), rel_tol=0, abs_tol=ABS_TOLERANCE)):
        raise ValueError(f"Baseline value, source proof or time differs for {key} on {inputs['entryDay']}")
    return dict(status='reproduced', sealedValue=cell['value'], recomputedValue=str(value),
                receivedAt=received, dependencyReadyAt=cell['dependencyReadyAt'],
                readyAt=cell['readyAt'], evidence=refs)


def price_inputs(project, inputs, dates, cutoff, cells):
    source = admitted_prices(project, dates[-1], cutoff)
    if source is None:
        raise ValueError(f"No verified close publication for {dates[-1]}")
    data = source['data']
    outputs = []
    for symbol, names in zip(SYMBOLS, (BASE[:3], BASE[3:6]), strict=True):
        if all(inputs['cells'].get(name) is None for name in names):
            continue
        exchange = parse_dayk((source['official']/f'sse_dayk_{symbol}.body').read_text(), symbol)
        bars = [data.bars[symbol][day] for day in dates]
        if any(bar.price_mode != 'unadjusted' or bar.day not in exchange
               or bar.close != exchange[bar.day]['close'] for bar in bars):
            raise ValueError(f"Unverified, adjusted, or conflicting close in the {symbol} lookback")
        closes = [bar.close for bar in bars]
        events = [event for event in data.dividends if event.symbol == symbol
                  and event.ex_date in dates[1:] and event.announcement_date <= dates[-1]]
        cash = [sum((event.per_share for event in events if event.ex_date == day), Decimal(0))
                for day in dates[1:]]
        for key, value in zip(names, price_statistics(closes, cash), strict=True):
            if inputs['cells'].get(key) is not None:
                received = source['availableAt']
                cells[key] = verify_input(inputs, key, value, received, [received], source['evidence'])
        outputs.append(dict(symbol=symbol, marks=[dict(day=str(bar.day), admittedClose=str(bar.close),
                                                        exchangeClose=str(exchange[bar.day]['close']))
                                                   for bar in bars],
            dividendEvents=[dict(exDate=str(event.ex_date), announcedOn=str(event.announcement_date),
                                 perShareCny=str(event.per_share)) for event in events]))
    return outputs


def turnover_inputs(project, root, store, config, inputs, dates, cutoff):
    warmup = turnover_warmup(project, cutoff)
    sources = []
    for day in dates:
        current, _ = archive_for_day(root, store, day, cutoff, config,
                                      recover_transport=inputs.get('transportRecoveryVersion') == 1)
        if current and current['sse']['turnoverCny'] is not None:
            amount = current['sse']['turnoverCny']
            received, ready, refs = current['sse']['receivedAt'], [current['readyAt']], current['refs']
            mode = 'observation_archive'
        elif current and (retry := current.get('transportRecoveries', {}).get('turnover')):
            amount, received, ready, refs = (retry[k] for k in ('value', 'receivedAt', 'dependencyReadyAt', 'refs'))
            mode = 'verified_transport_recovery'
        elif day != dates[-1] and (prior := warmup.get(str(day))):
            amount, received, ready, refs = prior['amount'], prior['receivedAt'], [prior['readyAt']], prior['refs']
            mode = 'verified_warmup'
        else:
            raise ValueError(f'Sealed turnover input lacks a verified source for {day}')
        if max(instant(received), *map(instant, ready)) > cutoff:
            raise ValueError(f'Turnover source for {day} was unavailable at the evidence cutoff')
        sources.append(dict(day=str(day), amountCny=str(amount), sourceMode=mode, receivedAt=received,
                            dependencyReadyAt=ready, evidence=refs))
    amounts = [Decimal(row['amountCny']) for row in sources]
    mean = sum(amounts[:-1]) / 20
    refs = list({tuple(ref.items()): ref for row in sources for ref in row['evidence']}.values())
    received = max((row['receivedAt'] for row in sources), key=instant)
    ready = [time for row in sources for time in row['dependencyReadyAt']]
    cell = verify_input(inputs, 'turnover20', amounts[-1] / mean, received, ready, refs)
    return dict(cell, prior20MeanCny=str(mean), anchorAmountCny=str(amounts[-1]), sessions=sources)


def audit_baseline(project, destination, observed):
    root, store = destination/'ledger', destination/'pack/archive'
    config = read(root/'config/research_observation.json')
    end = observed.astimezone(TZ).date()
    days, unknown = (expected_days(root, FIRST_DECISION, end, observed=observed)
                     if end >= FIRST_DECISION else ([], None))
    decisions = []
    for day in days:
        decision = decision_row(root, store, day, observed, planned=True)
        row = dict(entryDay=str(day), decisionStatus=decision['status'])
        decisions.append(row)
        if decision['status'] not in SEALED_INPUT:
            continue
        selected = decision['latest']
        folder = safe_path(root, f'{DECISIONS}/{day}/{selected["id"]}')
        inputs = read(folder/'records/inputs.json')
        cutoff = instant(inputs['evidenceCutoff'])
        dates = date_context(project, day, cutoff)
        if inputs['lookbackSessions'] != list(map(str, dates)) or inputs['anchorDay'] != str(dates[-1]):
            raise ValueError(f'Lookback differs from the known exchange calendar for {day}')
        cells = {name: dict(status='missing_at_decision', gap=inputs['gaps'].get(name))
                 for name in BASE if inputs['cells'].get(name) is None}
        row.update(anchorDay=str(dates[-1]), lookbackSessions=inputs['lookbackSessions'],
                   evidenceCutoff=inputs['evidenceCutoff'], archivedAt=selected['archivedAt'],
                   decisionArchive=selected['archiveSha256'], cells=cells, prices=[])
        if any(name not in cells for name in BASE[:6]):
            row['prices'] = price_inputs(project, inputs, dates, cutoff, cells)
        if inputs['cells'].get('turnover20') is not None:
            cells['turnover20'] = turnover_inputs(project, root, store, config, inputs, dates, cutoff)
    counts = Counter(cell['status'] for row in decisions for cell in row.get('cells', {}).values())
    return dict(asOf=observed.isoformat(), calendarUnknownYear=unknown, absoluteTolerance=ABS_TOLERANCE,
                featureCounts=dict(counts), decisions=decisions)
