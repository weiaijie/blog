"""Compare the same read-only range sensitivity at two published account cutoffs."""

from decimal import Decimal
import json
from pathlib import Path

from compare_forward_fill_range import compare
from etf_research.policy_events import instant


PROJECT = Path(__file__).resolve().parents[2]
PRIOR = instant('2026-12-03T22:20:00.673760+08:00')
LATEST = instant('2026-12-08T22:20:00.656876+08:00')


def reproduce():
    previous, latest = (compare(PROJECT, point, include_attribution=True) for point in (PRIOR, LATEST))
    if previous['accounts'].keys() != latest['accounts'].keys():
        raise ValueError('Published checkpoints differ in the set of frozen accounts')
    prefix = previous['valuationSessions']
    accounts = {}
    for name, account in latest['accounts'].items():
        before = previous['accounts'][name]
        prior_delta = Decimal(before['endingEquityDifferenceCny'])
        ending_delta = Decimal(account['endingEquityDifferenceCny'])
        if (account['days'][:prefix] != before['days']
                or account['attribution']['days'][:prefix] != before['attribution']['days']):
            raise ValueError(f'Latest replay does not reproduce the earlier frozen and restricted ledger for {name}')
        added_rows = account['attribution']['days'][prefix:]
        if sum(Decimal(row['netDifferenceCny']) for row in added_rows) != ending_delta - prior_delta:
            raise ValueError(f'Added daily attribution does not reconcile for {name}')
        balances = account['days'][-1]
        accounts[name] = dict(priorDifferenceCny=str(prior_delta), endingDifferenceCny=str(ending_delta),
                              differenceChangeCny=str(ending_delta-prior_delta),
                              frozenEndingCny=balances['frozenEquityCny'],
                              rangeCheckedEndingCny=balances['rangeCheckedEquityCny'],
                              frozenEndUnits=balances['frozenUnits'], rangeCheckedEndUnits=balances['rangeCheckedUnits'],
                              frozenFills=account['frozen']['tradeCount'],
                              rangeCheckedFills=account['rejectedOutOfRange']['tradeCount'],
                              frozenOutOfRangeFills=len(account['attribution']['originalOutsideRangeFills']),
                              addedBlockedOrders=len(account['blockedOrders'])-len(before['blockedOrders']),
                              addedAttribution=added_rows)
    changed_differences = sum(Decimal(item['differenceChangeCny']) != 0 for item in accounts.values())
    return dict(schemaVersion=1, priorThrough=previous['through'], through=latest['through'], asOf=latest['asOf'],
                priorCheckpointSha256=previous['checkpointSha256'], checkpointSha256=latest['checkpointSha256'],
                valuationSessions=latest['valuationSessions'], priorValuationSessions=prefix,
                backtraderVersion=latest['backtraderVersion'], quoteSource=latest['quoteSource'],
                blockedOrders=latest['blockedOrders'], priorBlockedOrders=previous['blockedOrders'],
                accountsWithChangeInDifference=changed_differences, accounts=accounts)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
