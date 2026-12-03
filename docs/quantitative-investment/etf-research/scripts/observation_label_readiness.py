"""Show which inputs for a five-session outcome are already verifiable."""
from observation_labels import EVIDENCE_ERRORS, check_opens, label_window, match_opening
from observation_price_inputs import admitted_prices
from etf_research.admission import completed_date
from etf_research.evidence_archive import safe_path
from etf_research.observation_decision_receipt import DECISIONS
from etf_research.policy_events import instant
from etf_research.publication import read


def input_readiness(project, root, store, entry, observed, decision, label, *, allow_catchup=True):
    if decision['status'] != 'eligible_inputs' or not label['sessions']:
        return None
    try:
        window = label_window(project, entry, observed)
        if list(map(str, window.sessions)) != label['sessions']:
            raise ValueError('Price and observation calendars disagree')
        accepted = decision['latest']
        folder = safe_path(root, f'{DECISIONS}/{entry}/{accepted["id"]}/records')
        inputs = read(folder/'inputs.json')
        cutoff = instant(read(folder/'decision.json')['startedAt'])
        if inputs['anchorDay'] != str(window.anchor):
            raise ValueError('Price calendar differs from the sealed decision anchor')
        anchor_evidence = [inputs['cells'][key]['evidence'] for key in ('stockReturn5', 'bondReturn5')]
    except EVIDENCE_ERRORS:
        return dict(status='basis_unverified', prices=[])

    prices, data = [], {}
    for day in (window.anchor, *window.sessions):
        anchor = day == window.anchor
        row = dict(day=str(day), role='anchor' if anchor else 'holding', readyAt=None)
        prices.append(row)
        if day > completed_date(observed):
            row['status'] = 'before_close_check'
            continue
        try:
            found = admitted_prices(project, day, cutoff if anchor else observed,
                                    allow_catchup=allow_catchup and not anchor)
        except EVIDENCE_ERRORS:
            row['status'] = 'price_evidence_invalid'
            continue
        if found is None:
            row['status'] = 'awaiting_publication'
            continue
        if anchor and any(refs != found['evidence'] for refs in anchor_evidence):
            row['status'] = 'anchor_version_conflict'
            continue
        row.update(status='verified', readyAt=found['availableAt'], evidence=found['evidence'])
        if 'publicationThrough' in found:
            row['publicationThrough'] = found['publicationThrough']
        data[day] = found['data']

    quotes, receipts, issues = check_opens(root, store, entry, observed)
    captured = {symbol: len(rows) for symbol, rows in quotes.items()}
    missing = {symbol: 'opening_evidence_missing' for symbol, count in captured.items() if not count}
    opening = dict(status='awaiting_price_reconciliation', captured=captured,
                   receipts=receipts, issues=issues, matched={}, gaps=missing)
    if window.anchor in data and entry in data:
        try:
            if any(data[window.anchor].bars[symbol][window.anchor] !=
                   data[entry].bars[symbol].get(window.anchor) for symbol in quotes):
                raise ValueError('Opening comparison needs the sealed anchor close')
            matched, gaps = match_opening(quotes, data[entry], window)
        except EVIDENCE_ERRORS:
            opening['status'] = 'opening_basis_unverified'
        else:
            opening.update(status='opening_gaps' if gaps else 'opening_matched', matched=matched, gaps=gaps)
    elif missing:
        opening['status'] = 'waiting_opening_evidence'
    return dict(status='checked', prices=prices, opening=opening, asOf=observed.isoformat(),
                holdingClosesVerified=sum(day in data for day in window.sessions),
                holdingClosesExpected=len(window.sessions))
