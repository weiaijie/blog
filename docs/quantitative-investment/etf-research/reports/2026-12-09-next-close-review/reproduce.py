"""Check the fourth breadth outcome and the 18-account risk update from published evidence."""

from datetime import date, datetime, time, timedelta
import json
from pathlib import Path
from runpy import run_path

from etf_research.admission import sessions_between
from etf_research.exchange_calendar import calendar_at
from etf_research.policy_events import TZ, instant
from etf_research.publication import read


REPORT = Path(__file__).resolve().parent
REPORTS = REPORT.parent
PROJECT = REPORTS.parent
OUTCOME_READY = instant('2026-12-09T17:10:15.281450+08:00')
BEFORE = OUTCOME_READY - timedelta(microseconds=1)
PREVIOUS_BREADTH = REPORTS / '2026-12-09-breadth-next-session'
PUBLIC_BREADTH = REPORTS / '2026-12-09-breadth-public-replay' / 'reproduce.py'
RISK = REPORTS / '2026-12-09-forward-risk-window'


def breadth_update():
    previous = read(PREVIOUS_BREADTH / 'verification.json')
    close_outcome = run_path(str(PREVIOUS_BREADTH / 'reproduce.py'))['following_returns']
    archive = run_path(str(PUBLIC_BREADTH))['reproduce']()
    *blocked, manual = archive['attempts']
    latest = previous['preview'][-1]
    evidence = latest['breadth']
    day = date.fromisoformat(latest['day'])
    next_day = date.fromisoformat(latest['nextSession'])
    decision_cutoff = datetime.combine(next_day, time(8, 52), TZ)
    if (len(blocked) != 2 or any(row['mode'] != 'scheduled' or row['originalStatus'] == 'verified_pilot'
                                 for row in blocked)
            or manual['mode'] != 'manual' or manual['originalStatus'] != 'verified_pilot'
            or manual['snapshot'] != evidence['snapshot'] or manual['readyAt'] != evidence['readyAt']
            or manual['sample'] != {key: evidence[key] for key in manual['sample']}
            or instant(manual['readyAt']) > decision_cutoff):
        raise ValueError('Original breadth evidence or its decision cutoff differs')

    calendars = calendar_at(PROJECT, OUTCOME_READY).ranges
    rows = []
    for row in previous['preview']:
        input_day = date.fromisoformat(row['day'])
        next_session = sessions_between(calendars, input_day + timedelta(days=1), input_day + timedelta(days=7))[0]
        if (str(next_session) != row['nextSession'] or instant(row['earliestVerifiedOrKnownVisibleAt'])
                > datetime.combine(next_session, time(8, 52), TZ)):
            raise ValueError(f'Next-session alignment differs for {input_day}')
        outcome = close_outcome(next_session, input_day, OUTCOME_READY)
        if input_day != day and outcome != row['outcome']:
            raise ValueError(f'Previously verified return changed for {input_day}')
        rows.append(dict(row, outcome=outcome))

    before = close_outcome(next_day, day, BEFORE)
    latest_outcome = rows[-1]['outcome']
    if (before != latest['outcome'] or before['state'] != 'awaiting_admitted_close'
            or latest_outcome['state'] != 'verified' or instant(latest_outcome['availableAt']) != OUTCOME_READY):
        raise ValueError('Fourth outcome differs from the verified publication boundary')
    return dict(previousPreviewAsOf=previous['asOf'], outcomeCheckedAt=OUTCOME_READY.isoformat(),
                latestBeforePublication=dict(asOf=BEFORE.isoformat(), outcome=before),
                publicRawEvidence=archive, preview=rows)


def risk_update():
    compute = run_path(str(RISK / 'reproduce.py'))['reproduce']
    previous = read(RISK / 'verification.json')
    current = compute(OUTCOME_READY)
    held_at_boundary = compute(BEFORE)
    if (held_at_boundary['checkpointSha256'] != previous['checkpointSha256']
            or held_at_boundary['accounts'] != previous['accounts']
            or set(current['accounts']) != set(previous['accounts'])
            or current['storedValuations'] != previous['storedValuations'] + 1
            or instant(current['publicationReadyAt']) != OUTCOME_READY):
        raise ValueError('Risk review is not based on consecutive verified checkpoints')
    changed_rules = []
    for name, account in current['accounts'].items():
        for rule, status in account['ruleEpisodes'].items():
            former = previous['accounts'][name]['ruleEpisodes'][rule]
            if former != status:
                changed_rules.append(dict(account=name, rule=rule, before=former, after=status))
    return dict(previousAccountThrough=previous['accountThrough'], previousCheckpointSha256=previous['checkpointSha256'],
                beforePublicationAsOf=BEFORE.isoformat(), changedRules=changed_rules, **current)


if __name__ == '__main__':
    print(json.dumps(dict(schemaVersion=1, researchOnly=True, breadth=breadth_update(), risk=risk_update()),
                     ensure_ascii=False, indent=2, allow_nan=False))
