"""Check opening receipts against the admitted daily prices at a public cutoff."""
from observation_decision_status import FIRST_DECISION
from observation_labels import EVIDENCE_ERRORS, check_opens, label_window, match_opening
from observation_price_inputs import admitted_prices
from observation_status import expected_days
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ
from etf_research.publication import read


def opening_attempts(root, receipts):
    attempts = []
    for reference in receipts:
        folder = safe_path(root, reference['receipt']).parent/'records'
        record = read(folder/'capture.json')
        responses = {row['name']: row['sha256'] for row in read(folder/'requests.json')}
        attempts.append(dict(**reference, startedAt=record['startedAt'], finishedAt=record['finishedAt'],
                             quotes=record['quotes'], responseSha256=responses))
    return sorted(attempts, key=lambda attempt: attempt['startedAt'])


def compare_opening(project, day, observed, quotes):
    try:
        admitted = admitted_prices(project, day, observed)
    except EVIDENCE_ERRORS as error:
        return dict(status='admitted_close_invalid', reason=str(error)[:240])
    if admitted is None:
        return dict(status='awaiting_admitted_close')
    try:
        window = label_window(project, day, observed)
    except EVIDENCE_ERRORS as error:
        return dict(status='calendar_unverified', reason=str(error)[:240])
    data = admitted['data']
    matched, gaps = match_opening(quotes, data, window)
    prices = {symbol: dict(open=str(data.bars[symbol][day].open),
                           previousClose=str(data.bars[symbol][window.anchor].close))
              for symbol in quotes}
    return dict(status='opening_gaps' if gaps else 'opening_matched', readyAt=admitted['availableAt'],
                previousSession=str(window.anchor), prices=prices, matched=matched, gaps=gaps,
                evidence=admitted['evidence'])


def audit_openings(project, destination, observed):
    root, store = destination/'ledger', destination/'pack/archive'
    end = observed.astimezone(TZ).date()
    days, unknown = (expected_days(root, FIRST_DECISION, end, observed=observed)
                     if end >= FIRST_DECISION else ([], None))
    output = []
    for day in days:
        quotes, receipts, issues = check_opens(root, store, day, observed)
        output.append(dict(day=str(day), attempts=opening_attempts(root, receipts), issues=issues,
                           closeCrosscheck=compare_opening(project, day, observed, quotes)))
    return dict(asOf=observed.isoformat(), calendarUnknownYear=unknown, days=output)
