"""Reconcile all mature five-session labels and compare overlap and fee scenarios."""

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import urlopen

from audit_observation_repository import CATALOG, audit, verify_session_label
from build_observation_closeout import publication_catalog_at
from observation_decision_status import decision_row
from observation_label_accounting_audit import audit_label_accounting
from observation_label_pnl import label_pnl_attribution
from observation_label_status import label_row
from observation_sample_ledger import sample_ledger
from etf_research.baselines import SYMBOLS
from etf_research.policy_events import instant
from etf_research.publication import read


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'
PREVIOUS = REPORT.parent/'2026-12-09-sealed-label-pnl/verification.json'
BOOKS = ('stock_bond_50_50', 'bond_100')
FEES = ('low', 'base', 'high')


def compare_fees(scenarios):
    edges = {}
    for first_fee, second_fee in combinations(FEES, 2):
        first, second = scenarios[first_fee], scenarios[second_fee]
        components = {key:Decimal(second['totalComponentsCny'][key])-Decimal(value)
                      for key,value in first['totalComponentsCny'].items()}
        total = Decimal(second['netPnlDifferenceCny'])-Decimal(first['netPnlDifferenceCny'])
        if sum(components.values()) != total:
            raise ValueError('Fee comparison does not reconcile to the two recorded outcomes')
        edges[f'{second_fee}Minus{first_fee.title()}'] = dict(
            marketAndDividendsCny=str(sum(components[key] for key in (*SYMBOLS,'dividends'))),
            commissionAndSlippageCny=str(components['commission']+components['slippage']),
            netSpreadChangeCny=str(total), componentsCny={k:str(v) for k,v in components.items()})
    return edges


def scope_overlap(windows):
    sessions = {row['entryDay']:set(row['sessions']) for row in windows}
    references = defaultdict(list)
    for entry, days in sessions.items():
        for day in days:
            references[day].append(entry)
    pairs = [dict(first=first, second=second, sharedDays=sorted(sessions[first]&sessions[second]))
             for first, second in combinations(sessions, 2)]
    distinct = []
    for row in windows:
        day = row['entryDay']
        if not distinct or day > distinct[-1]['lastSession']:
            distinct.append(dict(entryDay=day, lastSession=max(sessions[day])))
    return dict(windowSessionCount=sum(map(len,sessions.values())), distinctSessions=len(references),
                windowsBySession=dict(sorted(references.items())), pairwise=pairs,
                firstChronologicalNonoverlappingWindows=distinct)


def check_orders(windows):
    counts = {fee:{book:Counter() for book in BOOKS} for fee in FEES}
    switches = []
    for window in windows:
        for fee in FEES:
            for book, orders in window['scenarios'][fee]['orders'].items():
                bond = orders['511010']
                counts[fee][book][bond['reason']] += 1
                headroom = Decimal(bond['dailyHighCny'])-Decimal(bond['proposedFillCny'])
                if bond['reason']=='outside_daily_range' and (headroom>=0 or bond['filled']!=0):
                    raise ValueError('Range-blocked treasury order does not match its recorded price or fill')
                if fee != 'low' and bond['reason']=='outside_daily_range':
                    low = window['scenarios']['low']['orders'][book]['511010']
                    if low['filled'] > 0:
                        switches.append(dict(entryDay=window['entryDay'], fee=fee, allocation=book,
                                             lowFilled=low['filled'], comparisonFilled=bond['filled'],
                                             lowPriceCny=low['proposedFillCny'], comparisonPriceCny=bond['proposedFillCny'],
                                             dailyHighCny=bond['dailyHighCny'], aboveHighCny=str(-headroom)))
    return dict(counts=counts, lowFillToRangeBlock=switches)


def reconcile_labels(root, store, observed, ledger):
    windows = []
    for row in ledger['rows']:
        if row.get('label', {}).get('status') != 'evidence_complete':
            continue
        entry = date.fromisoformat(row['day'])
        decision = decision_row(root, store, entry, observed, planned=True)
        label = verify_session_label(PROJECT, root, store, entry, observed, decision)
        accounting = audit_label_accounting(PROJECT, root, store, entry, observed, decision, label)
        attribution = label_pnl_attribution(accounting)
        ready = instant(label['readyAt'])
        previous_cutoff = ready-timedelta(microseconds=1)
        prior = label_row(root, store, entry, previous_cutoff, decision)
        at_seal = label_row(root, store, entry, ready, decision)
        if (label['receipt'] is None or prior['status']=='evidence_complete' or at_seal['status']!='evidence_complete'
                or attribution['status']!='reconciled'
                or accounting['labelArchiveSha256'] != at_seal['latest']['archiveSha256']
                or accounting['labelArchiveSha256'] != row['label']['latest']['archiveSha256']):
            raise ValueError(f'Label readiness or cash reconciliation differs from the sample ledger on {entry}')
        windows.append(dict(entryDay=row['day'], sessions=accounting['verifiedPrefix'], readyAt=label['readyAt'],
                            archiveSha256=accounting['labelArchiveSha256'], beforeSealStatus=prior['status'],
                            **attribution, feeComparisons=compare_fees(attribution['scenarios'])))
    return windows


def reproduce():
    original = {row['entryDay']:row for row in read(PREVIOUS)['windows']}
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), MANIFEST)
    with TemporaryDirectory(prefix='etf-label-overlap-') as temporary:
        destination = Path(temporary)/'evidence'
        publication = audit(PROJECT, catalog, destination=destination)
        root, store = destination/'ledger', destination/'pack/archive'
        observed = instant(publication['publishedThrough'])
        ledger = sample_ledger(root, store, observed)
        windows = reconcile_labels(root, store, observed, ledger)
    by_entry = {row['entryDay']:row for row in windows}
    for entry, expected in original.items():
        if {key:by_entry[entry][key] for key in expected} != expected:
            raise ValueError(f'Attribution changed for the previously published window on {entry}')
    return dict(schemaVersion=1, publishedThrough=publication['publishedThrough'], publishedManifestSha256=MANIFEST,
                priorPublishedWindowsMatched=len(original), verifiedWindows=len(windows),
                allocationFeeCases=len(windows)*len(BOOKS)*len(FEES),
                dailySpreadChecks=sum(len(row['sessions'])*len(FEES) for row in windows),
                overlap=scope_overlap(windows), bondOrders=check_orders(windows),
                outOfSamplePairs=ledger['assessments'], windows=windows)


def agent_label(base, entry, observed):
    target = '/api/v1/research/observation?' + urlencode(dict(day=entry, asOf=observed.isoformat()))
    with urlopen(base.rstrip('/')+target, timeout=40) as response:
        body = response.read()
    result = json.loads(body)
    if instant(result['reportedAt']) != observed or result['session']['day'] != entry:
        raise ValueError(f'Agent response differs from the requested date or clock for {entry}')
    label = result['session']['label']
    return label, dict(requestTarget=target, responseSha256=sha256(body).hexdigest(), status=label['status'])


def check_shared_api(base, windows):
    result = []
    for window in windows:
        entry, ready = window['entryDay'], instant(window['readyAt'])
        earlier, prior = agent_label(base, entry, ready-timedelta(microseconds=1))
        sealed, current = agent_label(base, entry, ready)
        if (earlier['status'] == 'evidence_complete' or sealed['status'] != 'evidence_complete'
                or sealed['latest']['archiveSha256'] != window['archiveSha256']
                or sealed['sessions'] != window['sessions']):
            raise ValueError(f'Agent label does not follow the actual seal time for {entry}')
        results = sealed['latest']['results']
        for fee, expected in window['scenarios'].items():
            mix, bond = (results[book][fee] for book in BOOKS)
            spread = [Decimal(pair[0])-Decimal(pair[1]) for pair in zip(mix['marks'], bond['marks'], strict=True)]
            if spread != [Decimal(0), *[Decimal(row['cumulativeDifferenceCny']) for row in expected['daily']]]:
                raise ValueError(f'Agent paired equity marks differ on {entry} at {fee}')
            for book, orders in expected['orders'].items():
                basic = {symbol:{key:order[key] for key in ('requested','filled','reason')}
                         for symbol,order in orders.items()}
                if basic != results[book][fee]['orders']:
                    raise ValueError(f'Agent orders differ on {entry} at {fee} for {book}')
        result.append(dict(entryDay=entry, archiveSha256=window['archiveSha256'], beforeSeal=prior, sealed=current))
    return dict(schemaVersion=1, checks=result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api-base')
    options = parser.parse_args()
    result = (check_shared_api(options.api_base, read(REPORT/'verification.json')['windows'])
              if options.api_base else reproduce())
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
