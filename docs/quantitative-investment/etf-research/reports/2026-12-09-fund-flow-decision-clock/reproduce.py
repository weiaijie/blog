"""Reconcile source receipt, processing, and seal clocks for the published fund inputs."""

from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, verified_cutoff
from build_observation_closeout import publication_catalog_at
from observation_decision_status import decision_row
from observation_fund_flow_audit import audit_fund_flows
from etf_research.observation_decision_receipt import deadline
from etf_research.policy_events import instant
from etf_research.publication import read


PROJECT = Path(__file__).resolve().parents[2]
BATCH = '97eb644e8ce2c6b6d6e847f3fbb5505b718d72e8a2d2192d6e4f1de2705055b6'
CUTOFF = instant('2026-12-08T22:20:00.656876+08:00')


def audit_decision(root, store, decision, observed, previous):
    day = date.fromisoformat(decision['entryDay'])
    sealed = decision_row(root, store, day, observed, planned=True)
    if sealed['status'] != 'eligible_inputs' or sealed['latest']['archiveSha256'] != decision['decisionArchive']:
        raise ValueError(f'Fund inputs are attached to a different decision on {day}')
    archived = instant(sealed['latest']['archivedAt'])
    source_cutoff = instant(decision['cutoff'])
    for fund in decision['funds']:
        clocks = [fund['decisionInputReceivedAt'], fund['latestComponentReceivedAt'], *fund['dependencyReadyAt']]
        ready = instant(fund['decisionInputReadyAt'])
        if max(map(instant, clocks)) > source_cutoff or not source_cutoff <= ready <= archived <= deadline(day):
            raise ValueError(f'Source or calculation clock violates the sealed decision on {day}')
        if fund['navValuationOn'] != decision['anchorDay']:
            raise ValueError(f'The manager NAV has the wrong valuation date on {day}')
        if fund['symbol'] == '511010' and fund['navPcfEffectiveOn'] != str(day):
            raise ValueError(f'The bond ETF basket has the wrong effective date on {day}')

        symbol = fund['symbol']
        preceding = tuple(Decimal(fund[key]) for key in ('previousShares', 'previousUnitNav'))
        if symbol in previous and previous[symbol] != preceding:
            raise ValueError(f'Published repeated valuation differs for {symbol} on {day}')
        previous[symbol] = tuple(Decimal(fund[key]) for key in ('totalShares', 'unitNav'))
    return dict(decision, archivedAt=archived.isoformat(), deadline=deadline(day).isoformat())


def reproduce():
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), BATCH)
    with TemporaryDirectory(prefix='etf-fund-clocks-') as directory:
        restored = Path(directory)/'restored'
        chain = audit(PROJECT, catalog, destination=restored)
        observed = verified_cutoff(instant(chain['publishedThrough']), CUTOFF)
        original = audit_fund_flows(restored, observed)
        root, store = restored/'ledger', restored/'pack/archive'
        previous = {}
        rows = [audit_decision(root,store,row,observed,previous) for row in original['decisions']]
    return dict(schemaVersion=1, publicManifestSha256=BATCH, asOf=observed.isoformat(),
                decisionDays=len(rows), fundInputs=sum(len(row['funds']) for row in rows), decisions=rows)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
