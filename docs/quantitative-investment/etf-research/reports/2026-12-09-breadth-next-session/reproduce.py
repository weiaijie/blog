"""Pair verified Shanghai breadth with the following session, without scoring a model."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
import json
from pathlib import Path

from observation_breadth_status import REFERENCE_VISIBLE, breadth_view, production_paths
from observation_price_inputs import admitted_prices
from etf_research.admission import sessions_between
from etf_research.baselines import SYMBOLS
from etf_research.exchange_calendar import calendar_at
from etf_research.policy_events import TZ, instant


PROJECT = Path(__file__).resolve().parents[2]
CUTOFF = instant('2026-12-09T01:08:27+08:00')
DATES = tuple(date(2026, 12, day) for day in (3, 4, 7, 8))


def following_returns(next_day, previous_day):
    publication = admitted_prices(PROJECT, next_day, CUTOFF)
    if publication is None:
        return dict(state='awaiting_admitted_close')
    data = publication['data']
    values = {}
    for symbol in SYMBOLS:
        before = data.bars[symbol][previous_day].close
        after = data.bars[symbol][next_day].close
        dividends = sum((event.per_share for event in data.dividends
                         if event.symbol == symbol and event.ex_date == next_day), Decimal(0))
        values[symbol] = dict(previousClose=str(before), close=str(after), dividendPerShare=str(dividends),
                              returnWithDividend=str((after+dividends)/before-1))
    return dict(state='verified', availableAt=publication['availableAt'],
                evidence=publication['evidence'], etf=values)


def reproduce():
    calendars = calendar_at(PROJECT, CUTOFF).ranges
    paths = production_paths()
    rows = []
    for day in DATES:
        next_day = sessions_between(calendars, day+timedelta(days=1), day+timedelta(days=7))[0]
        prior_cutoff = datetime.combine(next_day, time(8,52), TZ)
        view = breadth_view(PROJECT, *paths, day, min(CUTOFF, prior_cutoff))
        scheduled = view['scheduledSample']
        if scheduled:
            sample = dict(scheduled['sample'], snapshot=scheduled['snapshot'],
                          mode='scheduled', readyAt=scheduled['readyAt'])
        else:
            sample = view['referenceSample']
        if sample is None or sample['day'] != str(day):
            raise ValueError(f'No verified breadth sample for {day}')
        availability = instant(sample['readyAt']) if sample.get('readyAt') else REFERENCE_VISIBLE
        if availability > min(CUTOFF, prior_cutoff):
            raise ValueError(f'Breadth sample is from after the available cutoff for {day}')
        rows.append(dict(day=str(day), nextSession=str(next_day), comparisonCutoff=prior_cutoff.isoformat(),
                         observedThrough=min(CUTOFF, prior_cutoff).isoformat(), breadthState=view['state'],
                         breadth=sample, earliestVerifiedOrKnownVisibleAt=availability.isoformat(),
                         knownVisibleOnly=sample.get('readyAt') is None,
                         outcome=following_returns(next_day,day)))
    return dict(schemaVersion=1, asOf=CUTOFF.isoformat(), researchOnly=True, preview=rows)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
