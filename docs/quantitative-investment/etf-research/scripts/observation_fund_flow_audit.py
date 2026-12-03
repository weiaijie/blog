"""Reproduce the ETF flow inputs and their source clocks from public archives."""
from datetime import date
from decimal import Decimal

from observation_archive import archive_for_day, open_attempt, request_groups
from observation_decision_status import FIRST_DECISION, decision_row
from observation_inputs import feature
from observation_status import expected_days
from etf_research.baselines import SYMBOLS
from etf_research.evidence_archive import safe_path
from etf_research.observation_decision_receipt import DECISIONS
from etf_research.observation_experiment import GROUPS
from etf_research.policy_events import TZ, instant
from etf_research.publication import read


def audit_fund_cell(root, store, config, anchor, current, symbol, name, cell):
    source = current
    row = next(item for item in source['policyEtf']['etf'] if item['symbol']==symbol)
    recovered = None
    if row['status'] != 'verified_estimate':
        recovered = current.get('transportRecoveries', {}).get(symbol)
        if recovered is None:
            raise ValueError(f'Sealed {name} lacks verified inputs for {anchor}')
        source = open_attempt(root, store, safe_path(root, recovered['usedAttempt']), config)
        row = next(item for item in source['policyEtf']['etf'] if item['symbol']==symbol)

    prior_units, units, prior_nav, nav = (
        Decimal(row[key]) for key in ('previousShares','totalShares','previousUnitNav','unitNav'))
    difference = units-prior_units
    total = difference*nav
    assets = prior_units*prior_nav
    relative = total/assets
    if (row['status']!='verified_estimate' or total!=Decimal(row['estimatedNetSubscriptionCny'])
            or relative!=Decimal(row['relativeIntensity'])):
        raise ValueError(f'Sealed estimate does not reconcile for {symbol} on {anchor}')

    value, received, computed, requests, folder = request_groups(
        root, safe_path(root, source['id']), source, missing_only=False)[symbol]
    evidence = recovered['refs'] if recovered else source['refs']
    dependencies = recovered['dependencyReadyAt'] if recovered else [source['readyAt'], computed]
    expected = feature(anchor, value, received, dependencies, evidence)
    actual = {key: cell.get(key) for key in expected}
    latest = max((record['receivedAt'] for record in requests.values()), key=instant)
    if (Decimal(value) != relative or actual != expected or instant(latest) > instant(received)
            or max(map(instant, dependencies)) > instant(cell['readyAt'])):
        raise ValueError(f'Input value or source clocks differ from the decision for {name} on {anchor}')
    run = read(folder/'run.json')
    return dict(symbol=symbol, feature=name, status='reproduced', sourceMode='transport_recovery' if recovered else 'direct',
                previousShares=row['previousShares'], totalShares=row['totalShares'], shareChange=str(difference),
                previousUnitNav=row['previousUnitNav'], unitNav=row['unitNav'],
                previousAssetsCny=str(assets), estimatedNetSubscriptionCny=str(total), relativeIntensity=str(relative),
                navValuationOn=str(anchor), navPcfEffectiveOn=run['followingDate'] if symbol=='511010' else None,
                latestComponentReceivedAt=latest,
                decisionInputReceivedAt=cell['receivedAt'], dependencyReadyAt=cell['dependencyReadyAt'],
                decisionInputReadyAt=cell['readyAt'], sourceArchive=source['refs'][1]['sha256'],
                sources=[dict(name=key, sha256=record['sha256'], receivedAt=record['receivedAt'],
                              path=(folder/(key+'.body')).relative_to(root).as_posix())
                         for key, record in requests.items()])


def audit_fund_flows(destination, observed):
    root, store = destination/'ledger', destination/'pack/archive'
    config = read(root/'config/research_observation.json')
    end = observed.astimezone(TZ).date()
    days, unknown = (expected_days(root, FIRST_DECISION, end, observed=observed)
                     if end >= FIRST_DECISION else ([], None))
    rows = []
    for day in days:
        decision = decision_row(root, store, day, observed, planned=True)
        output = dict(entryDay=str(day), decisionStatus=decision['status'], funds=[])
        rows.append(output)
        if decision['status'] != 'eligible_inputs':
            continue
        selected = decision['latest']
        folder = safe_path(root, f'{DECISIONS}/{day}/{selected["id"]}')
        inputs = read(folder/'records/inputs.json')
        anchor = date.fromisoformat(inputs['anchorDay'])
        cutoff = instant(inputs['evidenceCutoff'])
        output.update(anchorDay=str(anchor), cutoff=cutoff.isoformat(), decisionArchive=selected['archiveSha256'])
        current = None
        if any(inputs['cells'].get(name) for name in GROUPS['etf']):
            current, issue = archive_for_day(root, store, anchor, cutoff, config,
                                             recover_transport=inputs.get('transportRecoveryVersion')==1)
            if current is None:
                raise ValueError(f'Archived ETF source for {day} does not reproduce: {issue}')
        for symbol, name in zip(SYMBOLS, GROUPS['etf'], strict=True):
            cell = inputs['cells'].get(name)
            funds = output['funds']
            if cell is None:
                funds.append(dict(symbol=symbol, feature=name, status='missing_at_decision',
                                  gap=inputs['gaps'].get(name)))
            else:
                funds.append(audit_fund_cell(root, store, config, anchor, current, symbol, name, cell))
    return dict(asOf=observed.isoformat(), calendarUnknownYear=unknown, decisions=rows)
