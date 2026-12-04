"""Rebuild pre-seal expectations for the first independent five-session window."""
import argparse
from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit, verify_session
from etf_research.observation_experiment import CAPITAL
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha
from observation_label_accounting_audit import audit_label_accounting, match_sealed_cases
from observation_label_readiness import input_readiness
from observation_label_status import label_row
from observation_labels import assemble_label
from observation_decision_status import decision_row

ENTRY = date(2026, 11, 30)
LAST = '2026-12-04'
MARKET_AT = instant('2026-12-04T17:10:15.545438+08:00')
INDEPENDENT_AT = instant('2026-12-03T22:20:00.673760+08:00')
INDEPENDENT_HEAD = '42ca8d181cce99bcf5080f61abf0241c631214a7b4fda306446c0813265ce4d1'


def case_summary(engine_result, book):
    daily = book['daily']
    terminal = daily[-1]
    prior = daily[-2]
    dates = ['initial_cash', *[row['day'] for row in daily]]
    marks = list(map(Decimal, engine_result['marks']))
    peak_index = trough_index = best_peak = 0
    max_loss = Decimal(0)
    for index, mark in enumerate(marks):
        if mark > marks[peak_index]:
            peak_index = index
        loss = 1-mark/marks[peak_index]
        if loss > max_loss:
            best_peak, trough_index, max_loss = peak_index, index, loss
    if max_loss != Decimal(engine_result['maxDrawdown']):
        raise ValueError('Peak and trough calculation differs from the frozen engine')
    final_day_pnl = {symbol: str(Decimal(value) - Decimal(prior['marketValuesCny'][symbol]))
                     for symbol,value in terminal['marketValuesCny'].items()}
    cash_delta = Decimal(terminal['cashCny'])-Decimal(prior['cashCny'])
    receivable_delta = Decimal(terminal['dividendReceivableCny'])-Decimal(prior['dividendReceivableCny'])
    delta = marks[-1]-marks[-2]
    if sum(map(Decimal,final_day_pnl.values()))+cash_delta+receivable_delta != delta:
        raise ValueError('Final day price and cash PnL do not reconcile')
    return dict(marks={day:str(mark) for day,mark in zip(dates,marks,strict=True)}, endingEquityCny=str(marks[-1]),
                netPnlCny=str(marks[-1]-CAPITAL), terminalReturn=engine_result['terminalReturn'],
                maxDrawdown=engine_result['maxDrawdown'],
                drawdownPeak=dates[best_peak] if max_loss else None,
                drawdownTrough=dates[trough_index] if max_loss else None,
                finalDayPnlCny=str(delta), finalDayPricePnlCny=final_day_pnl,
                finalDayCashDeltaCny=str(cash_delta), finalDayReceivableDeltaCny=str(receivable_delta),
                commissionCny=book['commissionCny'], slippageCny=book['slippageCny'], orders=book['orders'])


def run(project):
    catalog = read(project/CATALOG)
    with TemporaryDirectory(prefix='etf-first-window-preseal-') as temporary:
        destination=Path(temporary)/'verified'
        export=audit(project,catalog,destination=destination,audit_as_of=INDEPENDENT_AT)
        if instant(export['publishedThrough'])!=INDEPENDENT_AT or export['publishedManifestSha256']!=INDEPENDENT_HEAD:
            raise ValueError('Use the pinned public independent chain through 12/03 22:20')
        proven=verify_session(project,destination,ENTRY,export['publishedThrough'],as_of=INDEPENDENT_AT)
        if proven['status']!='eligible_inputs' or proven['decision']['reproducedFeatures']!=10:
            raise ValueError('Published entry decision did not reproduce')
        if len(proven['opening']['receipts'])!=2 or proven['opening']['issues']:
            raise ValueError('Both public opening records must be verified')
        root=destination/'ledger'
        store=destination/'pack/archive'
        options=dict(decision_folder=root/proven['decision']['decisionPath'],allow_catchup=True)
        before=assemble_label(project,root,store,ENTRY,MARKET_AT-timedelta(microseconds=1),**options)
        after=assemble_label(project,root,store,ENTRY,MARKET_AT,**options)
        if before['status']!='evidence_missing' or before['labels'] is not None or before['gaps']!={LAST:{'reason':'price_evidence_not_ready'}}:
            raise ValueError('The last close must be missing one microsecond before publication')
        if after['status']!='evidence_complete' or after['gaps'] or not after['labels']:
            raise ValueError('Expected all five close marks after publication')
        if instant(after['prices'][LAST]['readyAt'])!=MARKET_AT:
            raise ValueError('Last close evidence is not bound to the actual account publication')
        decision=decision_row(root,store,ENTRY,INDEPENDENT_AT,planned=True)
        label=label_row(root,store,ENTRY,MARKET_AT,decision)
        if label['status']!='mature_unsealed' or label['latest'] is not None:
            raise ValueError('This comparison requires a window awaiting its scheduled label')
        readiness=input_readiness(project,root,store,ENTRY,MARKET_AT,decision,label)
        if readiness['versionConsistency']['status']!='consistent' or readiness['holdingClosesVerified']!=5:
            raise ValueError('All held price and dividend versions must reconcile')
        independent=audit_label_accounting(project,root,store,ENTRY,MARKET_AT,decision,
                                           dict(label,receipt=None,reproducedPayload=None))
        matched=match_sealed_cases(independent['cases'],after['labels'])
        cases={weight:{fee:case_summary(values,independent['cases'][weight][fee]) for fee,values in rows.items()}
               for weight,rows in after['labels'].items()}
        return dict(schemaVersion=1,status='verified_preseal_comparison',
                    entryDay=str(ENTRY),anchorDay=after['anchorDay'],holdingDays=after['sessions'],
                    marketEvidenceAvailableAt=MARKET_AT.astimezone(TZ).isoformat(),
                    independentPublicCutoff=INDEPENDENT_AT.astimezone(TZ).isoformat(),
                    independentPublicManifestSha256=export['publishedManifestSha256'],
                    protocolSha256=sha(project/'PROTOCOL_OBSERVATION_V1.md'),
                    ledgerEngineSha256=sha(project/'src/etf_research/observation_experiment.py'),
                    decision=proven['decision'],openingReceipts=proven['opening']['receipts'],
                    beforePublication=dict(status=before['status'],gaps=before['gaps'],asOf=before['observedAt']),
                    marketEvidence=after['prices'],versionConsistency=readiness['versionConsistency'],
                    scheduledLabelArchiveSha256=None,matched=matched,cases=cases)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',type=Path,default=Path.cwd())
    args=parser.parse_args()
    print(json.dumps(run(args.project.resolve()),ensure_ascii=False,allow_nan=False,indent=2))
