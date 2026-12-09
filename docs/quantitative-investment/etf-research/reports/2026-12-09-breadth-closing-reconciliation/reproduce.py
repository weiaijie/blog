"""Restore two Shanghai closes and independently reconcile stock eligibility and moves."""

import argparse
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from audit_sse_market_breadth import payload, replay
from collect_sse_research_day import requests, unavailable
from market_state_pilot import BOARDS as TURNOVER_BOARDS, HUNDRED_MILLION, result, turnover
from observation_breadth_status import breadth_view, production_paths
from etf_research.evidence_archive import restore
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha, verify_bundle


PROJECT = Path(__file__).resolve().parents[2]
PRIOR, DAY = date(2026, 12, 8), date(2026, 12, 9)
CODE = '603778'
DIRECTIONS = ('up', 'down', 'flat')
BOARDS = {'ashare': '1', 'kshare': '2'}


def saved_pages(folder, pattern):
    return [row for page in sorted(folder.glob(pattern)) if '_attempt_' not in page.name
            for row in payload(folder, page.stem)['result']]


def stock_panel(folder, day):
    proof = replay(folder)
    if proof['status'] != 'verified_pilot' or proof['day'] != str(day):
        raise ValueError(f'Expected a verified breadth capture for {day}')
    breadth = proof['breadth']
    date_key = day.strftime('%Y%m%d')
    inputs = {}
    quoted_amounts = {}
    selections = []
    terminated = saved_pages(folder, 'terminated_*.body')
    for board, board_id in BOARDS.items():
        quotes = [row for page in sorted(folder.glob(f'quotes_{board}_*.body'))
                  if '_attempt_' not in page.name for row in payload(folder, page.stem)['list']]
        quoted_amounts[board] = sum(Decimal(row[9]) for row in quotes)
        frame = pd.DataFrame([dict(code=row[0], name=row[1], close=row[5], previous=row[6],
                                  volume=row[8], phase=row[10]) for row in quotes]).set_index('code', verify_integrity=True)
        roster = [row for row in saved_pages(folder, f'roster_{board}_[0-9][0-9].body')
                  if row['LIST_BOARD'] == board_id]
        roster.extend(row for row in terminated if row['LIST_BOARD'] == board_id)
        listed = pd.DataFrame(roster).set_index('A_STOCK_CODE', verify_integrity=True)
        current = frame.join(listed[['LIST_DATE', 'DELIST_DATE']], how='inner', validate='one_to_one')
        eligible = current[(current['LIST_DATE'] < date_key) & (current['volume'] > 0) & (current['previous'] > 0)
                           & ((current['DELIST_DATE'] > date_key) | current['DELIST_DATE'].isin(('', '-')))
                           & ~current.index.str.startswith('689')].copy()
        eligible['direction'] = 'flat'
        eligible.loc[eligible['close'] > eligible['previous'], 'direction'] = 'up'
        eligible.loc[eligible['close'] < eligible['previous'], 'direction'] = 'down'
        existing = breadth['boards'][board]
        excluded = {code for codes in existing['excluded'].values() for code in codes}
        counted = eligible['direction'].value_counts().reindex(DIRECTIONS, fill_value=0).to_dict()
        if set(eligible.index) != set(frame.index)-excluded or counted != existing['movement']:
            raise ValueError(f'Independent stock eligibility or direction differs for {day} {board}')
        inputs[board] = frame
        selections.append(eligible[['direction']])
    selected = pd.concat(selections, verify_integrity=True).sort_index()
    if len(selected) != breadth['eligibleStocks']:
        raise ValueError(f'Independent total stock count differs for {day}')
    quote = inputs['ashare'].loc[CODE]
    control = dict(symbol=CODE, name=quote['name'], close=str(quote['close']), previousClose=str(quote['previous']),
                   volume=int(quote['volume']), phase=quote['phase'].strip(), inBreadth=CODE in selected.index)
    return proof, selected, control, quoted_amounts


def compare_directions(previous, current):
    joined = previous.join(current, how='outer', lsuffix='Before', rsuffix='After', validate='one_to_one')
    common = joined.dropna()
    counts = pd.crosstab(common['directionBefore'], common['directionAfter']).reindex(
        index=DIRECTIONS, columns=DIRECTIONS, fill_value=0)
    if int(counts.to_numpy().sum()) != len(common):
        raise ValueError('Direction transition total differs from the common universe')
    return dict(commonStocks=len(common), admittedToday=sorted(current.index.difference(previous.index)),
                absentToday=sorted(previous.index.difference(current.index)),
                transitions={before:{after:int(counts.loc[before,after]) for after in DIRECTIONS} for before in DIRECTIONS})


def scope_turnover(folder, amounts, observed):
    verify_bundle(folder)
    tag = DAY.strftime('%Y%m%d')
    name = 'market_'+tag
    receipt, = read(folder/'requests.json')
    if (receipt['name'] != name or receipt['url'] != requests(DAY, PRIOR)[name] or unavailable(receipt)
            or sha(folder/(name+'.body')) != receipt['sha256']
            or not instant(receipt['requested_at_utc']) <= instant(receipt['receivedAt']) <= observed):
        raise ValueError('Turnover comparison is not backed by the registered statistics endpoint')
    official = turnover(folder, tag)
    total = sum(amounts.values())
    statistics = result(folder, name, 'COMMON_SSE_SJ_SCGM_C')['result']
    by_name = {row['PRODUCT_NAME']: row for row in statistics}
    differences = {}
    for board, label in zip(BOARDS, TURNOVER_BOARDS, strict=True):
        official_board = Decimal(by_name[label]['TOTAL_TRADE_AMT'])*HUNDRED_MILLION
        differences[board] = dict(name=label, securities=int(by_name[label]['SECURITY_NUM']),
                                  officialCny=str(official_board), quoteSumCny=str(amounts[board]),
                                  officialMinusQuoteSumCny=str(official_board-amounts[board]))
    return dict(receivedAt=receipt['receivedAt'], responseSha256=receipt['sha256'], forwardEligible=False,
                manifestSha256=sha(folder/'manifest.json'), statisticsScope=list(TURNOVER_BOARDS),
                officialStatisticsCny=str(official), quotesCnyByBoard={name:str(value) for name,value in amounts.items()},
                quoteSumCny=str(total), officialMinusQuoteSumCny=str(official-total), boardDifferences=differences)


def reproduce(observed, *, preflight=None, turnover_snapshot=None):
    root, store, mirror = production_paths()
    previous = breadth_view(PROJECT, root, store, mirror, PRIOR, datetime.combine(DAY,time(8,52),TZ))['referenceSample']
    if previous is None or previous['day'] != str(PRIOR) or previous['mode'] != 'manual':
        raise ValueError('Expected the verified December 8 manual reference')
    previous_id = previous['snapshot']
    with TemporaryDirectory(prefix='etf-breadth-closing-') as temp:
        before = Path(temp)/'dec08'
        restoration = {'previous':restore(mirror, previous_id, before)}
        earlier, old_stocks, earlier_quote, _ = stock_panel(before/'evidence/collection', PRIOR)
        if earlier != read(before/'evidence/result.json'):
            raise ValueError('Previous restored evidence differs from its original result')
        activation = None
        if preflight is None:
            current = breadth_view(PROJECT, root, store, mirror, DAY, observed)
            sample = current['scheduledSample']
            if sample is None:
                raise ValueError(f"No verified scheduled sample at {observed.isoformat()}: {current['state']}")
            ready = instant(sample['readyAt'])
            prior_query = ready-timedelta(microseconds=1)
            before_ready = breadth_view(PROJECT, root, store, mirror, DAY, prior_query)
            at_ready = breadth_view(PROJECT, root, store, mirror, DAY, ready)
            if before_ready['scheduledSample'] or at_ready['scheduledSample']['snapshot'] != sample['snapshot']:
                raise ValueError('Scheduled sample visibility does not follow mirror verification')
            target = Path(temp)/'dec09'
            restoration['current'] = restore(mirror, sample['snapshot'], target)
            collection = target/'evidence/collection'
            activation = dict(run=sample['run'], snapshot=sample['snapshot'], scheduledAt=sample['slot'],
                              readyAt=sample['readyAt'], beforeReadyAt=prior_query.isoformat(),
                              beforeReadyState=before_ready['state'], readyState=at_ready['state'])
        else:
            collection = preflight
        latest, new_stocks, latest_quote, amounts = stock_panel(collection, DAY)
        if instant(latest['checkedAt']) > observed:
            raise ValueError('Closing capture is later than the requested audit cutoff')
        if preflight is None and latest != read(target/'evidence/result.json'):
            raise ValueError('Current restored evidence differs from its original result')
        result = dict(schemaVersion=1, asOf=observed.isoformat(), researchOnly=True, scheduled=activation,
                      previousSnapshot=previous_id, restoration=restoration,
                      currentCollectionManifestSha256=sha(collection/'manifest.json'),
                      previous=earlier, current=latest, control=dict(previous=earlier_quote, current=latest_quote),
                      comparison=compare_directions(old_stocks, new_stocks))
        if turnover_snapshot is not None:
            result['marketTurnoverDiagnostic'] = scope_turnover(turnover_snapshot, amounts, observed)
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', required=True, type=instant)
    parser.add_argument('--preflight', type=Path, help='Check a separate diagnostic capture')
    parser.add_argument('--turnover-snapshot', type=Path, help='Compare with the dated market statistics')
    args = parser.parse_args()
    result = reproduce(args.as_of, preflight=args.preflight, turnover_snapshot=args.turnover_snapshot)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
