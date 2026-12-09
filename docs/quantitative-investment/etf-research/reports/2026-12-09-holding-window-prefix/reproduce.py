"""Reconcile verified five-session prefixes and check a later completed preview."""

import argparse
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import urlopen

from audit_observation_repository import CATALOG, audit, verify_session_label
from build_observation_closeout import publication_catalog_at
from observation_decision_status import decision_row
from observation_label_accounting_audit import audit_label_accounting
from observation_label_readiness import input_readiness
from observation_sample_ledger import sample_ledger
from etf_research.observation_experiment import CAPITAL
from etf_research.policy_events import instant
from etf_research.publication import read


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'


def summarize_cases(accounting):
    out = {}
    for allocation, fees in accounting['cases'].items():
        out[allocation] = {}
        for fee, book in fees.items():
            marks = book['daily']
            out[allocation][fee] = dict(marks=dict(initial_cash=str(CAPITAL),
                                                **{row['day']:row['equityCny'] for row in marks}),
                                        orders=book['orders'], commissionCny=book['commissionCny'],
                                        slippageCny=book['slippageCny'])
    return out


def reproduce(manifest=MANIFEST):
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), manifest)
    with TemporaryDirectory(prefix='etf-holding-prefix-') as directory:
        destination = Path(directory)/'restored'
        publication = audit(PROJECT, catalog, destination=destination)
        ledger, store = destination/'ledger', destination/'pack/archive'
        cutoff = instant(publication['publishedThrough'])
        records = sample_ledger(ledger,store,cutoff)
        windows = []
        for row in records['rows']:
            if row.get('label',{}).get('status')!='holding_period_incomplete':
                continue
            entry = date.fromisoformat(row['day'])
            decision = decision_row(ledger,store,entry,cutoff,planned=True,details=True)
            label = verify_session_label(PROJECT,ledger,store,entry,cutoff,decision)
            readiness = input_readiness(PROJECT,ledger,store,entry,cutoff,decision,label)
            account = audit_label_accounting(PROJECT,ledger,store,entry,cutoff,decision,label)
            if (label['receipt'] is not None or readiness['opening']['status']!='opening_matched'
                    or readiness['versionConsistency']['status']!='consistent'
                    or account['status']!='diagnostic_marks_only'
                    or readiness['holdingClosesVerified'] != len(account['verifiedPrefix'])):
                raise ValueError(f'Holding prefix and original evidence differ for {entry}')
            known = {mark['day']:mark for mark in readiness['prices'] if mark['status']=='verified'}
            windows.append(dict(entryDay=str(entry), anchorDay=account['anchorDay'], holdingDays=label['sessions'],
                                verifiedHoldingDays=account['verifiedPrefix'], notBefore=label['notBefore'],
                                decisionArchive=decision['latest']['archiveSha256'],
                                inputGroups=decision['latest']['availableVariants'],
                                openingReceipts=account['openingReceipts'], verifiedPrices=known,
                                outstandingPrices=[row for row in readiness['prices'] if row['status']!='verified'],
                                formalLabelArchive=None, prefixCases=summarize_cases(account)))
    return dict(schemaVersion=1, asOf=publication['publishedThrough'], manifestSha256=manifest,
                outOfSamplePairs=records['assessments'], holdingWindows=windows)


def compare_completed(prefix, candidate):
    """Compare only recorded prefix evidence against a fully verified later preview."""
    if candidate['status']!='verified_preseal_comparison' or candidate['scheduledLabelArchiveSha256'] is not None:
        raise ValueError('A complete, independently verified pre-seal preview is required')
    entry = candidate['entryDay']
    window, = [item for item in prefix['holdingWindows'] if item['entryDay']==entry]
    if instant(candidate['marketAsOf'])<=instant(prefix['asOf']):
        raise ValueError('Completed market cutoff must follow the prefix cutoff')
    differences = []
    if (candidate['holdingDays']!=window['holdingDays'] or candidate['anchorDay']!=window['anchorDay']
            or candidate['decision']['archiveSha256']!=window['decisionArchive']):
        differences.append('decision_or_calendar')
    if sorted(candidate['openingReceipts'], key=lambda row:row['receipt']) != sorted(
            window['openingReceipts'], key=lambda row:row['receipt']):
        differences.append('opening_evidence')
    for day, source in window['verifiedPrices'].items():
        current = candidate['marketEvidence'].get(day,{})
        if current.get('evidence') != source['evidence'] or current.get('readyAt') != source['readyAt']:
            differences.append(f'source:{day}')
    for allocation, fees in window['prefixCases'].items():
        for fee, case in fees.items():
            current = candidate['cases'][allocation][fee]
            for field in ('orders','commissionCny','slippageCny'):
                if current[field]!=case[field]:
                    differences.append(f'{allocation}:{fee}:{field}')
            for day, mark in case['marks'].items():
                if day not in current['marks'] or Decimal(current['marks'][day])!=Decimal(mark):
                    differences.append(f'{allocation}:{fee}:{day}')
    return dict(entryDay=entry, status='prefix_changed' if differences else 'prefix_matched',
                comparedHoldingDays=window['verifiedHoldingDays'], differences=differences)


def check_agent(base, proof):
    results = []
    for window in proof['holdingWindows']:
        path = '/api/v1/research/observation?' + urlencode(dict(day=window['entryDay'],asOf=proof['asOf']))
        with urlopen(base.rstrip('/')+path,timeout=30) as response:
            result = json.load(response)['session']
        label = result['label']
        if (label['status']!='holding_period_incomplete' or label['latest'] is not None
                or label['sessions']!=window['holdingDays'] or label['notBefore']!=window['notBefore']
                or label['inputReadiness']['holdingClosesVerified']!=len(window['verifiedHoldingDays'])):
            raise ValueError(f'Shared API differs from the original holding prefix for {window["entryDay"]}')
        results.append(dict(entryDay=window['entryDay'], target=path, status=label['status'],
                            verifiedCloses=label['inputReadiness']['holdingClosesVerified'],
                            expectedCloses=label['inputReadiness']['holdingClosesExpected']))
    return dict(asOf=proof['asOf'], windows=results)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--completed', type=Path)
    group.add_argument('--api-base')
    options=parser.parse_args()
    if options.completed is not None:
        result=compare_completed(read(REPORT/'verification.json'),read(options.completed))
    elif options.api_base:
        result=check_agent(options.api_base,read(REPORT/'verification.json'))
    else:
        result=reproduce()
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
