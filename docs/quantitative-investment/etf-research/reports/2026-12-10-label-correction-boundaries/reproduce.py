"""Exercise evidence conflicts on a restored real label with synthetic revisions in memory."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from audit_observation_repository import CATALOG, audit, reproduce_training_labels, verify_session_label
from build_observation_closeout import publication_catalog_at
import observation_labels as labels
import observation_label_readiness as readiness
from observation_decision_status import decision_row
from observation_price_inputs import admitted_prices
from seal_observation_decision import first_archive
from seal_observation_labels import pending_windows
from train_observation_models import admitted_row
from etf_research.accounting import Dividend
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import encoded, read


PROJECT = Path(__file__).resolve().parents[2]
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'
ENTRY = date(2026,12,3)
EPSILON = timedelta(microseconds=1)
SYMBOL = '510300'
PRICE_GAP = 'published_price_revision_or_missing_day'
DIVIDEND_GAP = 'published_dividend_version_conflict'
ANCHOR_GAP = 'anchor_price_version_differs_from_sealed_decision'


def local(clock):
    return clock.astimezone(TZ).isoformat()


@lru_cache(maxsize=18)
def source(day, ceiling, allow_catchup):
    return admitted_prices(PROJECT,day,ceiling,allow_catchup=allow_catchup)


def one_tick(dataset, day):
    bar = dataset.bars[SYMBOL][day]
    tick = Decimal('0.001')
    close = bar.close+tick if bar.close+tick <= bar.high else bar.close-tick
    if not bar.low <= close <= bar.high or close == bar.close:
        raise ValueError('A different one-tick close does not fit the original OHLC range')
    series = dict(dataset.bars[SYMBOL])
    series[day] = replace(bar,close=close)
    return replace(dataset,bars=dict(dataset.bars,**{SYMBOL:series})), bar.close, close


def synthetic_proof(packet, name, clock, data):
    marker = sha256(f'offline-revision-test:{name}'.encode()).hexdigest()
    return dict(packet,data=data,availableAt=clock.isoformat(),
                evidence=[dict(root='synthetic',path=name,sha256=marker)])


def visible_override(overrides):
    def choose(project, day, ceiling, *, allow_catchup=False):
        if project != PROJECT:
            raise ValueError('Unexpected price project in the offline verification')
        row = source(day,ceiling,allow_catchup)
        alternative = overrides.get(day)
        if row is None or alternative is None:
            return row
        ready, packet = alternative
        return packet if ceiling >= ready else row
    return choose


def block_reason(payload, day, reason):
    if (payload['status'] != 'evidence_missing' or payload['labels'] is not None
            or payload['gaps'].get(str(day),{}).get('reason') != reason):
        raise ValueError(f'Synthetic conflict did not block the label on {day}: {reason}')


def audit_window(restored, public_cutoff):
    root, store = restored/'ledger', restored/'pack/archive'
    decision = decision_row(root,store,ENTRY,public_cutoff,planned=True)
    if decision['status']!='eligible_inputs':
        raise ValueError('The selected public window has no verified decision')
    verified = verify_session_label(PROJECT,root,store,ENTRY,public_cutoff,decision)
    archived = verified['reproducedPayload']
    if verified['status']!='evidence_complete' or archived is None:
        raise ValueError('The selected public window has no verified five-day label')
    label_observed = instant(archived['observedAt'])
    decision_folder = safe_path(root,archived['decision']['path'])
    inputs = read(decision_folder/'records/inputs.json')
    cutoff = instant(inputs['evidenceCutoff'])
    if instant(read(decision_folder/'records/decision.json')['startedAt']) != cutoff:
        raise ValueError('The archived input cutoff differs from the actual decision start')
    window = labels.label_window(PROJECT,ENTRY,label_observed)
    use_catchup = archived.get('priceEvidenceVersion') == 2
    anchor, day, last = window.anchor, window.sessions[1], window.last
    origin = first_archive(root,store,public_cutoff)

    def assemble(clock):
        return labels.assemble_label(PROJECT,root,store,ENTRY,clock,decision_folder=decision_folder,
                                     allow_catchup=use_catchup)

    def simulate(overrides, when=label_observed):
        with patch.object(labels,'admitted_prices',side_effect=visible_override(overrides)):
            return assemble(when)

    original_candidate, failure = admitted_row(root,store,ENTRY,window,origin,public_cutoff,public_cutoff)
    if failure or original_candidate['labelArchiveSha256']!=verified['receipt']['archiveSha256']:
        raise ValueError('The real window did not provide a verified initial training row')
    training_sample = dict(trainingCutoff=public_cutoff.isoformat(), rows=[original_candidate])
    original_training = reproduce_training_labels(PROJECT,root,store,training_sample,{},decision_features={})
    ready = instant(verified['readyAt'])
    training_bounds = {}
    for name, when in (('beforeReady',ready-EPSILON),('atReady',ready),('afterReady',ready+EPSILON)):
        available, reason = admitted_row(root,store,ENTRY,window,origin,when,public_cutoff)
        if ((available is not None) != (name=='afterReady') or
                (reason is not None and reason['reason']!='label_ready_after_fold_cutoff')):
            raise ValueError('Direct training evidence did not respect its strict fold cutoff')
        training_bounds[name] = dict(cutoff=local(when), admitted=available is not None,
                                     reason=reason['reason'] if reason else None)

    saved_anchor = source(anchor,cutoff,False)
    changed_anchor, previous_anchor_close, synthetic_anchor_close = one_tick(saved_anchor['data'],anchor)
    just_after = cutoff+EPSILON
    later_anchor = synthetic_proof(saved_anchor,'anchor_after_original_cutoff',just_after,changed_anchor)
    if visible_override({anchor:(just_after,later_anchor)})(PROJECT,anchor,just_after) != later_anchor:
        raise ValueError('Synthetic correction was not actually visible at the later cutoff')
    if simulate({anchor:(just_after,later_anchor)}) != archived:
        raise ValueError('Late anchor revision was applied to the sealed decision')
    mismatched = synthetic_proof(saved_anchor,'anchor_references_disagree',cutoff,changed_anchor)
    wrong_anchor = simulate({anchor:(cutoff,mismatched)})
    block_reason(wrong_anchor,anchor,ANCHOR_GAP)

    final = source(last,label_observed,use_catchup)
    day_packet = source(day,label_observed,use_catchup)
    price_delta, previous_close, synthetic_close = one_tick(final['data'],day)
    same_delta, earlier_close, repeated_close = one_tick(day_packet['data'],day)
    if (previous_close,synthetic_close)!=(earlier_close,repeated_close):
        raise ValueError('The two original price copies did not agree')
    synthetic_time = instant(final['availableAt'])
    conflict = synthetic_proof(final,'middle_close_only_in_final',synthetic_time,price_delta)
    price_case = simulate({last:(synthetic_time,conflict)})
    block_reason(price_case,day,PRICE_GAP)
    both_price = simulate({last:(synthetic_time,conflict),
                           day:(synthetic_time,synthetic_proof(day_packet,'middle_close_also_in_day',
                                                              synthetic_time,same_delta))})
    original_result = archived['labels']['stock_bond_50_50']['base']
    if (both_price['status']!='evidence_complete' or
            both_price['labels']['stock_bond_50_50']['base']['marks']==original_result['marks']):
        raise ValueError('Matching revised prices did not reach the valuation control case')

    declaration = Dividend(SYMBOL, day, day, window.sessions[2], window.sessions[3], Decimal('0.01'))
    if declaration.key in {event.key for event in final['data'].dividends}:
        raise ValueError('Synthetic distribution overlaps a real dividend')
    def with_dividend(dataset):
        return replace(dataset,dividends=(*dataset.dividends,declaration))

    dividend_case = simulate({last:(synthetic_time,synthetic_proof(final,'dividend_only_in_final',
                                                                   synthetic_time,with_dividend(final['data'])))})
    block_reason(dividend_case,day,DIVIDEND_GAP)
    combined = synthetic_proof(final,'both_conflicts_only_in_final',synthetic_time,with_dividend(price_delta))
    overlap_case = simulate({last:(synthetic_time,combined)})
    block_reason(overlap_case,day,DIVIDEND_GAP)
    with patch.object(readiness,'admitted_prices',side_effect=visible_override({last:(synthetic_time,combined)})):
        details = readiness.input_readiness(PROJECT,root,store,ENTRY,label_observed,decision,verified,
                                            allow_catchup=use_catchup)
    reasons = details['versionConsistency']['conflicts'].get(str(day))
    if reasons != [PRICE_GAP,DIVIDEND_GAP]:
        raise ValueError('The readiness audit omitted an overlapping conflict')

    after = label_observed+EPSILON
    late = synthetic_proof(final,'both_conflicts_after_original_label_observation',after,with_dividend(price_delta))
    with patch.object(labels,'admitted_prices',side_effect=visible_override({last:(after,late)})):
        new_attempt = assemble(public_cutoff)
        block_reason(new_attempt,day,DIVIDEND_GAP)
        again = verify_session_label(PROJECT,root,store,ENTRY,public_cutoff,decision)
        waiting, issues = pending_windows(root,PROJECT,store,public_cutoff)
        candidate, error = admitted_row(root,store,ENTRY,window,origin,public_cutoff,public_cutoff)
        reviewed_training = reproduce_training_labels(PROJECT,root,store,training_sample,{},decision_features={})
    if (again != verified or error or candidate != original_candidate or reviewed_training != original_training
            or ENTRY in {entry for _,entry,_ in waiting} or issues):
        raise ValueError('Late simulated evidence changed a formal archive or its training row')

    return dict(entryDay=str(ENTRY), holdingSessions=archived['sessions'], originalCutoff=local(cutoff),
                originalLabelObservedAt=local(label_observed),
                originalLabelReadyAt=local(instant(verified['readyAt'])),
                decisionArchiveSha256=decision['latest']['archiveSha256'],
                labelArchiveSha256=verified['receipt']['archiveSha256'],
                sourceAnchor=dict(day=str(anchor), originalClose=str(previous_anchor_close),
                                  hypotheticalClose=str(synthetic_anchor_close), introducedAt=local(just_after),
                                  originalLabelReproduced=True, cutoffProofMismatch=wrong_anchor['gaps']),
                sourceHolding=dict(day=str(day), originalClose=str(previous_close), hypotheticalClose=str(synthetic_close),
                                   priceConflict=price_case['gaps'], dividendConflict=dividend_case['gaps'],
                                   jointLabelGaps=overlap_case['gaps'], jointReadinessConflicts=reasons,
                                   consistentPriceControlMarks=both_price['labels']['stock_bond_50_50']['base']['marks']),
                sourceDividend=dict(symbol=declaration.symbol, announcement=str(declaration.announcement_date),
                                    registration=str(declaration.record_date), exDate=str(declaration.ex_date),
                                    payDate=str(declaration.pay_date), amountPerUnit=str(declaration.per_share)),
                afterOriginalLabel=dict(simulatedLaterAttempt=new_attempt['status'], blocked=new_attempt['gaps'],
                                        originalLabelAndAuditIdentical=True, didNotRequeueSealedWindow=True,
                                        originalTrainingRowIdentical=True, originalFeaturesAndTargetsReplayed=True,
                                        trainingRowSha256=sha256(encoded(original_candidate)).hexdigest()),
                strictTrainingCutoff=training_bounds,
                originalBaseFee=dict(terminalReturn=original_result['terminalReturn'],
                                     maxDrawdown=original_result['maxDrawdown'], marks=original_result['marks']))


def reproduce():
    catalog = publication_catalog_at(PROJECT,read(PROJECT/CATALOG),MANIFEST)
    with TemporaryDirectory(prefix='etf-label-corrections-') as directory:
        restored=Path(directory)/'verified'
        chain=audit(PROJECT,catalog,destination=restored)
        case=audit_window(restored,instant(chain['publishedThrough']))
    return dict(schemaVersion=1, publishedManifestSha256=MANIFEST, publishedThrough=chain['publishedThrough'],
                hypotheticalChangesWereOnlyInMemory=True, audit=case)


if __name__=='__main__':
    print(json.dumps(reproduce(),ensure_ascii=False,indent=2,allow_nan=False))
