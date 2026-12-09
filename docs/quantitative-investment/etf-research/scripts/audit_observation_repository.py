"""Verify and restore the off-host record of scheduled ETF evidence exports."""
import argparse
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from observation_public_readback import public_readback_selection
from etf_research.evidence_archive import restore, safe_path
from etf_research.forward_timer import confirmed_service_activation
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha
from pack_observation_evidence import merge_packs, restore_ledger, verify
from run_observation_export import BATCH, SERVICE, TIMER, chain, verify_batch, verify_export_link

ROOT = Path(__file__).resolve().parents[1]
CATALOG = 'reports/research-observation-publication/catalog.json'
PROTOCOL = 'PROTOCOL_OBSERVATION_V1.md'
EXPERIMENT = 'src/etf_research/observation_experiment.py'


def verified_cutoff(published, requested):
    if requested is None:
        return published
    if requested > published:
        raise ValueError('Requested cutoff is later than verified public evidence: ' + published.isoformat())
    return requested


def batch_timeline_row(receipt, receipt_sha256):
    trigger = receipt['trigger']
    cutoff, sealed = map(instant, (receipt['asOf'], receipt['sealedAt']))
    activation = confirmed_service_activation(trigger, trigger['invocationId'], receipt['asOf'],
                                               timer=TIMER, service=SERVICE, checked_through=receipt['sealedAt'])
    if activation is not None:
        clock_state = 'manager_verified'
    elif 'manager_clock' in trigger:
        clock_state = 'manager_unverified'
    else:
        clock_state = 'legacy_unrecorded'
    return dict(batchId=receipt['batchId'], receiptSha256=receipt_sha256, clockState=clock_state,
                managerActivatedAt=activation.isoformat() if activation is not None else None,
                previousCutoffAt=receipt['after'], evidenceCutoffAt=receipt['asOf'],
                sealedAt=receipt['sealedAt'], sealDelayUsec=(sealed-cutoff)//timedelta(microseconds=1),
                packManifestSha256=receipt['packManifestSha256'], receipts=receipt['receipts'],
                archiveCount=receipt['archives'])


def audit(root, catalog, *, live_spool=None, destination=None, audit_as_of=None, include_batch_timeline=False):
    if catalog['schemaVersion'] != 1:
        raise ValueError('Unknown public observation catalog version')
    seed = safe_path(root,catalog['seed']['pack'])
    seed_sha = catalog['seed']['manifestSha256']
    if sha(safe_path(seed,'manifest.json')) != seed_sha:
        raise ValueError('Pinned public seed archive manifest changed')
    ceiling = instant(verify(seed)['asOf'])
    previous = seed_sha
    exported = []
    timeline = []
    packs = [seed]
    for row in catalog['batches']:
        batch = row['batchId']
        if not BATCH.fullmatch(batch) or (exported and batch <= exported[-1][0]):
            raise ValueError('Public batch IDs must be unique and in chronological order')
        receipt_path = safe_path(root,row['receipt'])
        checksum = sha(receipt_path)
        if checksum != row['receiptSha256']:
            raise ValueError('Public batch receipt changed: '+batch)
        receipt = read(receipt_path)
        pack = safe_path(root,row['pack'])
        previous,ceiling = verify_export_link(pack,receipt,batch,previous,ceiling)
        verify_batch(pack,receipt)
        exported.append((batch,checksum))
        if include_batch_timeline:
            timeline.append(batch_timeline_row(receipt, checksum))
        packs.append(pack)
    if catalog['head'] != dict(batchId=exported[-1][0] if exported else None,manifestSha256=previous):
        raise ValueError('Public catalog head does not match the verified chain')
    verified_cutoff(ceiling, audit_as_of)
    result = dict(schemaVersion=1,publishedBatchCount=len(exported),publishedThrough=ceiling.isoformat(),
                  publishedManifestSha256=previous,liveComparison=None)
    if include_batch_timeline:
        result['batchTimeline'] = timeline
    if live_spool is not None:
        live = chain(seed,seed_sha,live_spool,full=True)
        batches = live_spool/'batches'
        actual = sorted((path.name,sha(path/'receipt.json')) for path in batches.iterdir()) if batches.exists() else []
        if len(actual) != live['batchCount']:
            raise ValueError('Production export spool advanced during audit; retry after sealing')
        if actual[:len(exported)] != exported:
            raise ValueError('Public evidence is not the exact prefix of the production export chain')
        result['liveComparison'] = dict(sealedBatchCount=live['batchCount'], sealedThrough=live['through'],
                                        registeredBatchCount=live['registeredBatchCount'],
                                        stagingEntries=live['stagedAttempts'],
                                        unpublishedBatchIds=[batch for batch,_ in actual[len(exported):]])
    if destination is not None:
        directory = destination.resolve()
        if any(directory.is_relative_to(pack.resolve()) for pack in packs):
            raise ValueError('Restore outside public evidence packs')
        directory.mkdir(parents=True,exist_ok=False)
        merged = directory/'pack'
        if len(packs) == 1:
            copytree(seed,merged)
        else:
            merge_packs(packs,merged)
        result['restored'] = restore_ledger(merged,directory/'ledger')
    return result


def verify_session(project, destination, day, through, *, as_of=None):
    """Recompute the session's decision and outcome from evidence visible at the cutoff."""
    observed = verified_cutoff(instant(through), as_of)
    result = dict(session=str(day), asOf=observed.isoformat(), decision=None, opening=None, label=None)
    if day > observed.astimezone(TZ).date():
        status = 'after_requested_cutoff' if as_of is not None else 'after_publication_cutoff'
        return dict(result, status=status)

    from observation_decision_status import FIRST_DECISION, SEALED_INPUT, decision_row
    from observation_labels import check_opens
    from seal_observation_decision import reproduce_decision
    from etf_research.admission import sessions_between
    from etf_research.exchange_calendar import calendar_at
    from etf_research.observation_decision_receipt import DECISIONS

    if day < FIRST_DECISION:
        return dict(result, status='prelaunch')
    root = destination / 'ledger'
    store = destination / 'pack/archive'
    calendar = calendar_at(root, observed)
    if not sessions_between(calendar.ranges, day, day):
        return dict(result, status='not_scheduled')
    decision = decision_row(root, store, day, observed, planned=True, details=True)
    if decision['status'] in SEALED_INPUT:
        latest = decision['latest']
        folder = root / DECISIONS / str(day) / latest['id']
        result['decision'] = reproduce_decision(root, project, store, folder)
        if 'policyCoverage' in latest:
            result['policyCoverage'] = latest['policyCoverage']
    quotes, references, issues = check_opens(root, store, day, observed)
    result['opening'] = dict(quotes=quotes, receipts=references, issues=issues)
    result['label'] = verify_session_label(project, root, store, day, observed, decision)
    return dict(result, status=decision['status'])


def reproduce_label_attempt(project, root, store, folder, observed):
    """Rebuild this exact attempt from its admitted price and opening evidence."""
    from observation_labels import assemble_label
    from seal_observation_labels import verified_label

    receipt, saved = verified_label(root, store, folder, observed=observed)
    record = read(folder/'records/label.json')
    if record['codeSha256'].get(PROTOCOL) != sha(project/PROTOCOL):
        raise ValueError('Research protocol differs from the sealed label')
    decision_folder = safe_path(root, saved['decision']['path'])
    version = saved.get('priceEvidenceVersion')
    if version not in (None, 2):
        raise ValueError('Unknown sealed label price evidence version')
    options = {'allow_catchup': True} if version == 2 else {}
    replay = assemble_label(project, root, store, date.fromisoformat(saved['entryDay']),
                            instant(saved['observedAt']), decision_folder=decision_folder, **options)
    if replay != saved:
        raise ValueError('The published label does not reproduce at its original cutoff')
    accounting = None
    if receipt['status'] == 'evidence_complete':
        from observation_label_accounting_audit import reconcile_complete_payload

        accounting = reconcile_complete_payload(project, replay)
    return receipt, replay, accounting


def verify_session_label(project, root, store, day, observed, decision):
    from observation_label_status import label_row
    from seal_observation_labels import LOG

    state = label_row(root, store, day, observed, decision)
    latest = state['latest']
    if latest is None or 'archivedAt' not in latest:
        return dict(state, receipt=None, reproducedPayload=None)

    folder = safe_path(root, f"{LOG}/{day}/{latest['id']}")
    receipt, replay, accounting = reproduce_label_attempt(project, root, store, folder, observed)
    return dict(state, receipt=receipt, reproducedPayload=replay, accountingAudit=accounting)


def compare_verified_preseal(root, expected, label, observed):
    from observation_label_accounting_audit import compare_preseal

    hashes = {}
    if label['receipt'] is not None:
        packet = safe_path(root, label['receipt']['path']+'/records/label.json')
        hashes = read(packet)['codeSha256']
    return compare_preseal(expected, label, observed, hashes)


def label_batch_coverage(root, store, cutoff, after, views):
    from observation_decision_status import FIRST_DECISION, decision_row
    from observation_label_status import label_counts, label_row
    from observation_status import expected_days

    through = cutoff.astimezone(TZ).date()
    days, unknown = (expected_days(root, FIRST_DECISION, through, observed=cutoff)
                     if through >= FIRST_DECISION else ([], None))
    eligible = {}
    for day in days:
        view = views.get(day)
        if view is None:
            decision = decision_row(root, store, day, cutoff, planned=True)
            if decision['status'] != 'eligible_inputs':
                continue
            view = label_row(root, store, day, cutoff, decision)
        eligible[day] = view

    unresolved, matured, no_attempt = [], [], []
    for day, view in eligible.items():
        if not view['notBefore']:
            continue
        floor = instant(view['notBefore'])
        if floor > cutoff:
            continue
        entry = str(day)
        if after is None or floor > after:
            matured.append(entry)
        if view['status'] == 'evidence_complete':
            continue
        latest = view['latest'] or {}
        archive = latest.get('archiveSha256')
        unresolved.append(dict(entryDay=entry, notBefore=view['notBefore'], status=view['status'],
                               latestVerifiedArchiveSha256=archive))
        if archive is None:
            no_attempt.append(entry)
    return dict(after=after.isoformat() if after else None, unknownEntryCalendarYear=unknown,
                counts=label_counts(eligible.values(), cutoff), newlyMatured=matured,
                dueWithoutVerifiedAttempt=no_attempt, unresolved=unresolved)


def verify_label_batch(project, destination, catalog, batch_id):
    """Replay exported attempts and audit label maturity at the batch cutoff."""
    from observation_decision_status import decision_row
    from observation_label_status import label_row
    from observation_labels import EVIDENCE_ERRORS, label_window
    from seal_observation_labels import check_label_binding

    batch = next((item for item in catalog['batches'] if item['batchId'] == batch_id), None)
    if batch is None:
        raise ValueError(f'Label export batch is not present in the verified catalog: {batch_id}')
    pack = safe_path(project, batch['pack'])
    index = read(pack/'index.json')
    cutoff = instant(index['asOf'])
    after = instant(index['after']) if index['after'] else None
    root, store = destination/'ledger', destination/'pack/archive'
    attempts, views = [], {}
    for row in index['receipts']:
        if row['kind'] != 'labels':
            continue
        name = row['receipt']
        try:
            path = safe_path(root, name)
            if sha(path) != row['sha256']:
                raise ValueError('Restored label receipt differs from the export index')
            receipt, payload, accounting = reproduce_label_attempt(project, root, store, path.parent, cutoff)
            if (receipt['archiveSha256'] != row['archive']
                    or instant(receipt['archiveVerifiedAt']) != instant(row['verifiedAt'])):
                raise ValueError('Label archive or ready time differs from the export index')
            day = date.fromisoformat(receipt['entryDay'])
            seen = instant(payload['observedAt'])
            original = decision_row(root, store, day, seen, planned=True)
            if original['status'] != 'eligible_inputs':
                raise ValueError('Label did not have an eligible decision at its original cutoff')
            check_label_binding(payload, label_window(root, day, seen), original['latest'])
            if day not in views:
                selected = decision_row(root, store, day, cutoff, planned=True)
                views[day] = label_row(root, store, day, cutoff, selected)
            view = views[day]
            matching = next((a for a in view['attempts'] if a['id'] == path.parent.name), None)
            if (not matching or matching['status'] != receipt['status']
                    or matching.get('archiveSha256') != receipt['archiveSha256']):
                raise ValueError('Label attempt does not match the observation status at export time')
            attempts.append(dict(entryDay=str(day), receipt=name, receiptSha256=row['sha256'],
                                 archiveSha256=receipt['archiveSha256'], status=receipt['status'],
                                 archivedAt=receipt['archiveVerifiedAt'],
                                 evidenceCutoff=payload['observedAt'], gaps=payload['gaps'],
                                 timerEvidence=receipt.get('timerEvidence'), accountingAudit=accounting))
        except EVIDENCE_ERRORS as error:
            raise ValueError(f'Label batch attempt did not reproduce ({name}): {error}') from error
    return dict(batchId=batch_id, exportCutoff=index['asOf'], packManifestSha256=sha(pack/'manifest.json'),
                reproduced=len(attempts), complete=sum(a['status']=='evidence_complete' for a in attempts),
                missing=sum(a['status']=='evidence_missing' for a in attempts), attempts=attempts,
                windowCoverage=label_batch_coverage(root, store, cutoff, after, views),
                visible=[dict(entryDay=str(day), status=view['status'], readyAt=view['readyAt'],
                              selectedArchiveSha256=view['latest']['archiveSha256'])
                         for day, view in sorted(views.items())])


def reproduce_evaluation_labels(project, root, store, report, *, include_outcomes=False, economic_days=()):
    """Replay each distinct label cited by the sealed coverage or economic results."""
    from observation_decision_status import decision_row
    from observation_labels import EVIDENCE_ERRORS

    references = {}
    for group in report['comparisons'].values():
        economics = group['economics']
        windows = economics.get('windows', ())
        citations = [*group['coverage'], *windows]
        for row in citations:
            archive = row.get('labelArchiveSha256')
            if archive is None:
                continue
            day = date.fromisoformat(row['entryDay'])
            candidate = (archive, row.get('labelStatus', 'evidence_complete'))
            if references.setdefault(day, candidate) != candidate:
                raise ValueError(f'Conflicting evaluation label references for {day}')

    cutoff = instant(report['asOf'])
    verified = []
    for day, (archive, expected_status) in sorted(references.items()):
        try:
            decision = decision_row(root, store, day, cutoff, planned=True)
            proof = verify_session_label(project, root, store, day, cutoff, decision)
        except EVIDENCE_ERRORS as error:
            raise ValueError(f'Evaluation label could not be reproduced for {day} ({archive}): {error}') from error
        replay, receipt = proof['reproducedPayload'], proof['receipt']
        if (replay is None or receipt is None or receipt['archiveSha256'] != archive
                or proof['status'] != expected_status):
            raise ValueError(f'Evaluation label did not match the restored evidence for {day} ({archive})')
        summary = dict(entryDay=str(day), archiveSha256=archive, status=expected_status,
                       evidenceCutoff=replay['observedAt'], accountingAudit=proof.get('accountingAudit'))
        if include_outcomes and expected_status == 'evidence_complete':
            outcome = replay['labels']['stock_bond_50_50']['base']
            summary['outcome'] = [outcome['terminalReturn'], outcome['maxDrawdown']]
        if str(day) in economic_days and expected_status == 'evidence_complete':
            summary['economicOutcomes'] = replay['labels']
        verified.append(summary)
    return dict(reproduced=len(verified), complete=sum(row['status']=='evidence_complete' for row in verified),
                missing=sum(row['status']=='evidence_missing' for row in verified), windows=verified)



def reproduce_feature_decision(project, root, store, reference, checked):
    """Rebuild an archived decision from raw inputs and check its use in the cited operation."""
    from seal_observation_decision import reproduce_decision

    archive = reference['archiveSha256']
    proof = checked.get(archive)
    if proof is None:
        folder = safe_path(root, reference['path'])
        checked_decision = reproduce_decision(root, project, store, folder)
        manifest = (folder/'records/manifest.json').read_bytes()
        raw = (folder/'records/inputs.json').read_bytes()
        if (sha256(manifest).hexdigest() != checked_decision['recordManifestSha256']
                or sha256(raw).hexdigest() != json.loads(manifest)['inputs.json']):
            raise ValueError('Decision input bytes changed during the raw replay')
        inputs = json.loads(raw)
        proof = dict(status=checked_decision['status'], entryDay=checked_decision['entryDay'],
                     path=checked_decision['decisionPath'], archiveSha256=checked_decision['archiveSha256'],
                     receiptSha256=sha(folder/'receipt.json'), sealedAt=checked_decision['archiveVerifiedAt'],
                     evidenceCutoff=checked_decision['reproducedAtCutoff'],
                     reproducedFeatures=checked_decision['reproducedFeatures'],
                     availableVariants=checked_decision['availableVariants'], cells=inputs['cells'])
    if (proof['status'] != 'eligible_inputs'
            or any(proof[key] != reference[key] for key in ('entryDay', 'path', 'archiveSha256', 'receiptSha256'))
            or instant(proof['sealedAt']) != instant(reference['sealedAt'])
            or instant(proof['sealedAt']) > instant(reference['usedAt'])):
        raise ValueError(f"Replayed features do not match the cited decision for {reference['entryDay']}")
    checked[archive] = proof
    return proof


def training_feature_evidence(project, root, store, row, cutoff, replay, checked):
    from observation_labels import label_window
    from etf_research.observation_experiment import VARIANTS, feature_vector

    reference = dict(replay['decision'], entryDay=row['entryDay'],
                     sealedAt=row['inputSealedAt'], usedAt=cutoff.isoformat())
    proof = reproduce_feature_decision(project, root, store, reference, checked)
    window = label_window(root, date.fromisoformat(row['entryDay']), cutoff)
    features = {name: feature_vector(proof['cells'], columns, window, sealed=instant(proof['sealedAt']))
                for name, columns in VARIANTS.items()}
    vectors = {name: list(values) if values is not None else None for name, values in features.items()}
    policy = proof['cells'].get('policyActiveCount')
    events = sorted(set(policy['eventIds'])) if vectors['policy'] is not None else []
    if vectors != row['vectors'] or events != row['eventIds']:
        raise ValueError('Training feature values or policy IDs differ from the original decision evidence')
    return dict(receiptPath=proof['path']+'/receipt.json', receiptSha256=proof['receiptSha256'],
                evidenceCutoff=proof['evidenceCutoff'], sealedAt=proof['sealedAt'],
                reproducedFeatures=proof['reproducedFeatures'], availableVariants=proof['availableVariants'])


def reproduce_training_labels(project, root, store, cohort, checked, *, decision_features=None):
    """Independently rebuild the labels used by a sealed model at their original evidence cutoffs."""
    from observation_decision_status import decision_row
    from observation_labels import EVIDENCE_ERRORS
    from etf_research.observation_experiment import label_vector

    cutoff = instant(cohort['trainingCutoff'])
    windows = []
    for row in cohort['rows']:
        day = date.fromisoformat(row['entryDay'])
        archive = row['labelArchiveSha256']
        key = day, archive
        try:
            if instant(row['labelReadyAt']) >= cutoff:
                raise ValueError('Training label was not ready before the fold cutoff')
            proof = checked.get(key)
            if proof is None:
                decision = decision_row(root, store, day, cutoff, planned=True)
                proof = verify_session_label(project, root, store, day, cutoff, decision)
            receipt, replay = proof['receipt'], proof['reproducedPayload']
            accounting = proof.get('accountingAudit')
            if (proof['status'] != 'evidence_complete' or receipt is None or replay is None or accounting is None
                    or receipt['archiveSha256'] != archive or receipt['entryDay'] != str(day)
                    or instant(receipt['labelReadyAt']) != instant(row['labelReadyAt'])
                    or replay['entryDay'] != str(day) or replay['anchorDay'] != row['anchorDay']
                    or replay['lastSession'] != row['lastSession']
                    or replay['decision']['archiveSha256'] != row['decisionArchiveSha256']
                    or replay['decision']['receiptSha256'] != row['decisionReceiptSha256']):
                raise ValueError('Training label differs from its sealed evidence')
            targets = list(label_vector(replay['labels']['stock_bond_50_50']['base']))
            if targets != row['targets']:
                raise ValueError('Training targets differ from the original five-day accounting')
            checked[key] = proof
            summary = dict(entryDay=str(day), archiveSha256=archive, receiptPath=receipt['path']+'/receipt.json',
                           decisionArchiveSha256=row['decisionArchiveSha256'], readyAt=receipt['labelReadyAt'],
                           evidenceCutoff=replay['observedAt'], lastSession=replay['lastSession'], targets=targets,
                           timerEvidence=receipt.get('timerEvidence'), accountingAudit=accounting)
            if decision_features is not None:
                summary['decisionFeatureAudit'] = training_feature_evidence(project, root, store, row, cutoff,
                                                                           replay, decision_features)
            windows.append(summary)
        except EVIDENCE_ERRORS as error:
            raise ValueError(f'Training label could not be reproduced for {day} ({archive}): {error}') from error
    return dict(verified=len(windows), windows=windows)


def reproduce_model_cohort(project, root, store, model, observed, *, training_labels=None, decision_features=None):
    from train_observation_models import build_cohort, verify_model

    receipt, packet = verify_model(root, store, safe_path(root, model['path']), observed=observed)
    if (receipt['archiveSha256'] != model['archiveSha256']
            or receipt['modelSealedAt'] != model['sealedAt']):
        raise ValueError('Forecast does not cite the restored model')
    if packet['codeSha256'].get(PROTOCOL) != sha(project/PROTOCOL):
        raise ValueError('Research protocol differs from the sealed model')
    if packet['codeSha256'].get(EXPERIMENT) != sha(project/EXPERIMENT):
        raise ValueError('Frozen experiment implementation differs from the sealed model')
    saved = packet['cohort']
    start, end = (date.fromisoformat(saved['fold'][key]) for key in ('start', 'end'))
    original_observed = instant(saved['observedAt'])
    rebuilt = build_cohort(root, store, saved['studyOrigin'], start, end, original_observed)
    if rebuilt != saved:
        raise ValueError(f'Model cohort does not reproduce for the fold starting {start}')
    denominator = audit_training_denominator(root,rebuilt)
    checked = {} if training_labels is None else training_labels
    feature_checks = {} if decision_features is None else decision_features
    label_audit = reproduce_training_labels(project, root, store, rebuilt, checked, decision_features=feature_checks)
    return dict(archiveSha256=receipt['archiveSha256'], path=receipt['path'], fold=saved['fold'],
                studyOrigin=saved['studyOrigin'], sealedAt=receipt['modelSealedAt'],
                trainingCutoff=saved['trainingCutoff'], observedAt=saved['observedAt'],
                admittedDays=len(rebuilt['rows']), excludedDays=len(rebuilt['exclusions']),
                trainingDays={name: fit['trainingDays'] for name, fit in packet['comparisons'].items()},
                fitStatus={name: fit['status'] for name,fit in packet['comparisons'].items()},
                trainingCalendar=denominator, trainingLabelAudit=label_audit)


def audit_training_denominator(root, cohort):
    from collections import Counter
    from datetime import timedelta

    from etf_research.admission import sessions_between
    from etf_research.exchange_calendar import calendar_at
    from etf_research.observation_experiment import HORIZON

    cutoff = instant(cohort['trainingCutoff'])
    start = date.fromisoformat(cohort['studyOrigin']['date'])
    fold = date.fromisoformat(cohort['fold']['start'])
    verified = calendar_at(root,cutoff)
    sessions = sessions_between(verified.ranges,start,fold-timedelta(days=1))
    included = {row['entryDay']:row['lastSession'] for row in cohort['rows']}
    excluded = cohort['exclusions']
    crossing = {day for day,row in excluded.items() if row['reason']=='holding_window_crosses_fold'}
    allowed = {str(entry):str(last) for entry,last in zip(sessions,sessions[HORIZON-1:])}
    registered = set(map(str,sessions))
    if (cohort['expectedTradingDays']!=len(sessions) or len(included)!=len(cohort['rows'])
            or included.keys()&excluded.keys() or (included.keys()|excluded.keys())!=registered
            or crossing!=registered-allowed.keys()
            or any(allowed.get(day)!=last for day,last in included.items())):
        raise ValueError('Sealed cohort does not cover the registered training calendar')
    return dict(calendarSha256=verified.digest,expectedTradingDays=len(sessions),
                includedDays=sorted(included),crossingDays=sorted(crossing),
                exclusionsByReason=dict(sorted(Counter(row['reason'] for row in excluded.values()).items())))


def audit_archived_training_models(project, root, store, report, *, models, training_labels, decision_features):
    """Verify each sealed fold, including those that produced no usable forecast."""
    from train_observation_models import LOG, fold_cutoff
    from etf_research.observation_experiment import holdouts

    observed = instant(report['asOf'])
    origin = report['studyOrigin']
    if origin is None:
        return dict(asOf=report['asOf'],folds=[],verifiedModels=0)
    replayed = {model['archiveSha256']:model for model in models}
    folds = []
    for start,end in holdouts(date.fromisoformat(origin['date'])):
        cutoff = fold_cutoff(start)
        archive_rows = []
        for pointer in sorted(safe_path(root,f'{LOG}/{start}').glob('*/receipt.json')):
            receipt = read(pointer)
            sealed = instant(receipt['modelSealedAt'])
            if sealed>observed:
                continue
            path = pointer.parent.relative_to(root).as_posix()
            archive = receipt['archiveSha256']
            if sealed<cutoff or receipt['path']!=path:
                raise ValueError('Model receipt lies outside the registered fold or its archive path')
            proof = replayed.get(archive)
            if proof is None:
                model = dict(path=path,archiveSha256=archive,sealedAt=receipt['modelSealedAt'])
                proof = reproduce_model_cohort(project,root,store,model,observed,training_labels=training_labels,
                                               decision_features=decision_features)
            if (proof['studyOrigin']!=origin or proof['fold']!=dict(start=str(start),end=str(end))
                    or instant(proof['trainingCutoff'])!=cutoff or proof['path']!=path
                    or instant(proof['sealedAt'])!=sealed):
                raise ValueError('Restored model does not belong to the registered training fold')
            archive_rows.append(proof)
        state = 'verified' if archive_rows else 'awaiting_cutoff' if observed<cutoff else 'no_verified_model'
        folds.append(dict(start=str(start),end=str(end),trainingCutoff=cutoff.isoformat(),status=state,
                          models=sorted(archive_rows,key=lambda row:(instant(row['sealedAt']),row['path']))))
    return dict(asOf=report['asOf'],folds=folds,verifiedModels=sum(len(row['models']) for row in folds))


def reproduce_evaluation_forecasts(project, root, store, report, *, include_predictions=False,
                                   training_labels=None, decision_features=None):
    """Verify cited predictions and rebuild each model from the restored pre-fold ledger."""
    from observation_labels import EVIDENCE_ERRORS
    from seal_observation_forecasts import LOG, reproduce_forecast

    references, variants_by_day = {}, {}
    economic_days = set()
    for variant, group in report['comparisons'].items():
        economics = group.get('economics', {})
        if 'averages' in economics:
            economic_days.update((row['entryDay'],variant) for row in economics['windows'])
        for row in group['coverage']:
            if 'forecastArchiveSha256' not in row:
                continue
            day = date.fromisoformat(row['entryDay'])
            candidate = (row['forecastArchiveSha256'], row['forecastSealedAt'],
                         row['modelArchiveSha256'], row['fold'])
            if references.setdefault(day, candidate) != candidate:
                raise ValueError(f'Conflicting evaluation forecast references for {day}')
            variants = variants_by_day.setdefault(day,{})
            if variant in variants:
                raise ValueError(f'Duplicate {variant} forecast citation for {day}')
            variants[variant] = row['eventIds']

    cutoff = instant(report['asOf'])
    protocol_hash = sha(project/PROTOCOL) if references else None
    predictions, models = [], {}
    checked = {} if training_labels is None else training_labels
    feature_checks = {} if decision_features is None else decision_features
    for day, (archive, sealed_at, model_archive, fold) in sorted(references.items()):
        try:
            if instant(sealed_at) > cutoff:
                raise ValueError('Forecast was sealed after the evaluation cutoff')
            receipts = safe_path(root, f'{LOG}/{day}').glob('*/receipt.json')
            matches = []
            for path in receipts:
                path = safe_path(root, path.relative_to(root).as_posix())
                if read(path)['archiveSha256'] == archive:
                    matches.append(path.parent)
            if len(matches) != 1:
                raise ValueError('Expected exactly one receipt for the forecast archive')
            folder = matches[0]
            receipt = reproduce_forecast(root, store, folder)
            packet = read(folder/'records/forecast.json')
            if packet['codeSha256'].get(PROTOCOL) != protocol_hash:
                raise ValueError('Research protocol differs from the sealed forecast')
            model = packet['model']
            if (receipt['status'] != 'sealed_predictions' or receipt['archiveSha256'] != archive
                    or receipt['forecastSealedAt'] != sealed_at or packet['fold']['start'] != fold
                    or model['archiveSha256'] != model_archive):
                raise ValueError('Restored forecast differs from its citation')
            variants = variants_by_day[day]
            for variant, events in variants.items():
                prediction = packet['comparisons'].get(variant,{})
                if prediction.get('status') != 'predicted' or prediction['eventIds'] != events:
                    raise ValueError(f'{variant} prediction or event IDs differ from the evaluation citation')
            reference = dict(packet['decision'], entryDay=str(day), usedAt=packet['computedAt'])
            decision_input = reproduce_feature_decision(project, root, store, reference, feature_checks)
            if model_archive not in models:
                models[model_archive] = reproduce_model_cohort(
                    project, root, store, model, instant(packet['computedAt']),
                    training_labels=checked, decision_features=feature_checks)
            summary = dict(entryDay=str(day), archiveSha256=archive, sealedAt=sealed_at,
                           modelArchiveSha256=model_archive, citedVariants=variants,
                           decisionFeatureArchiveSha256=decision_input['archiveSha256'])
            if include_predictions or economic_days:
                summary['predictions'] = {
                    variant: {name: packet['comparisons'][variant][name] for name in ('baseline','expanded')}
                    for variant in variants if (str(day),variant) in economic_days
                    or (include_predictions and 'baselineMae' in report['comparisons'][variant]['score'])
                }
            predictions.append(summary)
        except EVIDENCE_ERRORS as error:
            raise ValueError(f'Evaluation forecast could not be reproduced for {day} ({archive}): {error}') from error
    return dict(reproducedForecasts=len(predictions), reproducedModels=len(models),
                forecasts=predictions, models=list(models.values()))


def reproduce_policy_exclusions(project, root, store, report, *, training_labels=None, decision_features=None):
    """Verify the archived predictions behind the named policy exclusions."""
    from seal_observation_forecasts import LOG, reproduce_forecast
    from train_observation_models import verify_model

    checked, models = {}, {}

    def source(day, digest, observed):
        key = day, digest
        if key not in checked:
            matches = [receipt.parent for receipt in safe_path(root, f'{LOG}/{day}').glob('*/receipt.json')
                       if read(receipt)['archiveSha256'] == digest]
            if len(matches) != 1:
                raise ValueError(f'Expected one policy exclusion forecast archive for {day}')
            folder = matches[0]
            receipt = reproduce_forecast(root, store, folder)
            packet = read(folder/'records/forecast.json')
            if (instant(receipt['forecastSealedAt'])>observed or
                    packet['codeSha256'].get(PROTOCOL)!=sha(project/PROTOCOL)):
                raise ValueError(f'Policy exclusion forecast is outside the sealed research evidence for {day}')
            if decision_features is not None:
                reference = dict(packet['decision'], entryDay=day, usedAt=packet['computedAt'])
                reproduce_feature_decision(project, root, store, reference, decision_features)
            if training_labels is not None:
                model = packet['model']
                archive = model['archiveSha256']
                if archive not in models:
                    models[archive] = reproduce_model_cohort(project, root, store, model, instant(packet['computedAt']),
                                                             training_labels=training_labels, decision_features=decision_features)
            checked[key] = receipt, packet
        receipt, packet = checked[key]
        if instant(receipt['forecastSealedAt'])>observed:
            raise ValueError(f'Policy exclusion forecast was not yet sealed for {day}')
        return receipt, packet

    cutoff = instant(report['asOf'])
    exclusions = []
    for variant, group in report['comparisons'].items():
        for row in group['coverage']:
            if row.get('reason') != 'policy_event_previously_seen':
                continue
            proof = row['policyExclusion']
            day = row['entryDay']
            events = proof['eventIds']
            receipt, packet = source(day, proof['forecastArchiveSha256'], cutoff)
            comparison = packet['comparisons'][variant]
            if (receipt['forecastSealedAt'] != proof['forecastSealedAt'] or
                    packet['fold']['start'] != row['fold'] or not events or events != sorted(set(events))):
                raise ValueError(f'Policy exclusion identity or clock differs for {variant} on {day}')
            if proof['source'] == 'forecast':
                if comparison['status']!='policy_event_previously_seen' or comparison['eventIds']!=events:
                    raise ValueError(f'Policy exclusion differs from the sealed forecast for {variant} on {day}')
                _, model = verify_model(root, store, safe_path(root,packet['model']['path']),
                                        observed=instant(packet['computedAt']))
                training = set(model['comparisons'][variant]['trainingEventIds'])
                training_events = [event for event in events if event in training]
            elif proof['source']=='earlier_validation_fold':
                if comparison['status']!='predicted' or not set(events)<=set(comparison['eventIds']):
                    raise ValueError(f'Excluded policy prediction differs for {variant} on {day}')
                if set(proof['firstSeen'])!=set(events):
                    raise ValueError(f'Prior fold policy event identities differ for {variant} on {day}')
                for event, earlier in proof['firstSeen'].items():
                    _, past = source(earlier['entryDay'], earlier['forecastArchiveSha256'],
                                     instant(receipt['forecastSealedAt']))
                    prior = past['comparisons'][variant]
                    if (past['studyOrigin']!=packet['studyOrigin'] or
                            past['fold']['start']!=earlier['fold'] or earlier['fold']>=row['fold'] or
                            prior['status']!='predicted' or event not in prior['eventIds']):
                        raise ValueError(f'Prior fold policy exclusion does not reproduce for {variant} on {day}')
                training_events = []
            else:
                raise ValueError(f'Unknown policy exclusion source for {variant} on {day}')
            exclusions.append(dict(entryDay=day, variant=variant, **proof, trainingEventIds=training_events,
                                   priorValidationEventIds=[event for event in events if event not in training_events]))
    result = dict(verified=len(exclusions), exclusions=exclusions)
    if training_labels is not None:
        result['models'] = list(models.values())
    return result


def reproduce_evaluation(project, root, store, receipt, report):
    """Check the registered protocol and rebuild the sealed report at its original cutoff."""
    from observation_economic_audit import audit_economic_coverage, selected_windows
    from observation_out_of_sample import calendar_plan, evaluate, midterm_review
    from observation_sample_ledger import audit_assessment_gates

    folder = safe_path(root, receipt['path'])
    binding = read(safe_path(folder, 'records/evaluation.json'))
    source_hashes = binding['codeSha256']
    sources = []
    for name, archived in sorted(source_hashes.items()):
        path = safe_path(project, name)
        current = sha(path) if path.is_file() else None
        sources.append(dict(path=name, archivedSha256=archived, checkoutSha256=current,
                            matchesCheckout=archived == current))
    matching = {row['path'] for row in sources if row['matchesCheckout']}
    if PROTOCOL not in matching:
        raise ValueError('Research protocol differs from the sealed evaluation')
    if EXPERIMENT not in matching:
        raise ValueError('Frozen experiment implementation differs from the sealed evaluation')
    replay = evaluate(root, store, instant(report['asOf']))
    if 'midtermReview' in report:
        replay['midtermReview'] = midterm_review(root, store, replay)
    if replay != report:
        raise ValueError('The published evaluation does not reproduce at its original cutoff')
    origin = report['studyOrigin']
    observed = instant(report['asOf'])
    schedule = calendar_plan(root, date.fromisoformat(origin['date']), observed) if origin else {}
    gates = audit_assessment_gates(report, schedule)
    include_errors = any(group['publishesMetrics'] for group in gates['comparisons'].values())
    selected = selected_windows(schedule, observed)
    labels = reproduce_evaluation_labels(project, root, store, report, include_outcomes=include_errors,
                                         economic_days=selected)
    economic_coverage = audit_economic_coverage(report, labels, selected, gates)
    include_economics = any(group['publishesEconomics'] for group in economic_coverage['comparisons'].values())
    training_labels, decision_features = {}, {}
    forecasts = reproduce_evaluation_forecasts(project, root, store, report, include_predictions=include_errors,
                                               training_labels=training_labels, decision_features=decision_features)
    exclusions = reproduce_policy_exclusions(project, root, store, report, training_labels=training_labels,
                                             decision_features=decision_features)
    cohorts = audit_archived_training_models(project,root,store,report,models=[*forecasts.get('models',()),*exclusions['models']],
                                            training_labels=training_labels,decision_features=decision_features)
    result = dict(protocolSha256=source_hashes[PROTOCOL],
                  evaluationSourceAudit=dict(files=sources, matchingFiles=len(matching),
                                             changedOrMissingFiles=len(sources)-len(matching)),
                  assessmentGateAudit=gates, economicCoverageAudit=economic_coverage,
                  labelAudit=labels, forecastAudit=forecasts,
                  trainingLabelAudit=dict(verified=len(training_labels)),
                  decisionFeatureAudit=dict(verified=len(decision_features), decisions=[
                      {key: value for key, value in proof.items() if key != 'cells'}
                      for proof in sorted(decision_features.values(), key=lambda item: (item['entryDay'],item['sealedAt']))
                  ]), policyExclusionAudit=exclusions, trainingCohortAudit=cohorts)
    if include_errors:
        from observation_fold_errors import audit_block_intervals, audit_fold_errors

        result['foldErrorAudit'] = audit_fold_errors(report, labels, forecasts)
        calendars = {str(fold): tuple(map(str, phase['calendar'])) for fold,phase in schedule.items()}
        result['blockIntervalAudit'] = audit_block_intervals(report, labels, forecasts, calendars)
    if include_economics:
        from observation_economic_audit import audit_economic_windows

        result['economicAudit'] = audit_economic_windows(report, labels, forecasts, schedule)
    return result


def verify_midterm_review(project, root, store, observed):
    """Rebuild the first published six-month review and check its later copies."""
    from datetime import datetime, time

    from observation_continuity import audit as audit_continuity
    from observation_out_of_sample import evaluate, midterm_review
    from observation_policy_event_accounting import audit_policy_events
    from observation_sample_accounting import fold_sample_accounting, verify_midterm_denominator
    from run_research_observation import first_archive
    from seal_observation_evaluation import LOG, verify_evaluation
    from etf_research.observation_experiment import shifted_month

    origin = first_archive(root, store, observed)
    view = dict(asOf=observed.astimezone(TZ).isoformat(), studyOrigin=origin, cutoffAt=None,
                review=None, firstReceipt=None, verifiedCopies=0, missingReviewArchives=[])
    if origin is None:
        return dict(view, status='observation_origin_pending')
    due = shifted_month(date.fromisoformat(origin['date']), 6)
    cutoff = datetime.combine(due, time.min, TZ)
    view['cutoffAt'] = cutoff.isoformat()
    if observed<cutoff:
        return dict(view, status='awaiting_midterm')

    sealed = []
    through = str(observed.astimezone(TZ).date())
    for path in sorted((root/LOG).glob('*/*/receipt.json')):
        if not str(due)<=path.parent.parent.name<=through:
            continue
        if instant(read(path)['archiveVerifiedAt'])>observed:
            continue
        folder = safe_path(root, path.parent.relative_to(root).as_posix())
        receipt, report = verify_evaluation(root, store, folder, observed=observed)
        if report['studyOrigin']!=origin or instant(report['asOf'])<cutoff:
            continue
        review = report.get('midtermReview')
        if review is None:
            view['missingReviewArchives'].append(receipt['archiveSha256'])
            continue
        if review['studyOrigin']!=origin or instant(review['cutoffAt'])!=cutoff:
            raise ValueError('Published midterm review uses a different origin or cutoff')
        sealed.append((receipt, report, folder))
    if not sealed:
        return dict(view, status='awaiting_midterm_publication')

    first, report, folder = min(sealed, key=lambda row:instant(row[0]['archiveVerifiedAt']))
    saved = report['midtermReview']
    bound = read(folder/'records/evaluation.json')['codeSha256']
    for name in (PROTOCOL, EXPERIMENT):
        if bound[name]!=sha(safe_path(project,name)):
            raise ValueError('Midterm review differs from the registered research code')
    if midterm_review(root, store, report)!=saved:
        raise ValueError('Published midterm review does not reproduce at its frozen cutoff')
    for receipt, copy, _ in sealed:
        if copy['midtermReview']!=saved:
            raise ValueError(f'Published midterm review changed in {receipt["archiveSha256"]}')
    at_midterm = evaluate(root,store,cutoff)
    accounting = fold_sample_accounting(root,at_midterm)
    verify_midterm_denominator(accounting,saved)
    policy = audit_policy_events(root,store,at_midterm) if saved['policy']['status']=='verified' else None
    if policy is not None and policy['reviewedDuringStudy'] != saved['policy']['independentEventIds']:
        raise ValueError('Midterm policy event inventory differs from its source receipts')
    continuity = audit_continuity(root,store,cutoff,include_decision_timing=True,study_origin=origin)
    if continuity['acquisition'] != saved['acquisition']:
        raise ValueError('Midterm acquisition differs from the daily evidence inventory')
    return dict(view, status='reproduced', review=saved, firstReceipt=first, verifiedCopies=len(sealed),
                holdoutAccounting=accounting, policyEventAccounting=policy,
                collectionContinuity=continuity)


def verify_published_evaluation(project, destination, through, *, as_of=None, archive=None, restore_to=None):
    from observation_evaluation_status import latest_evaluation

    observed = verified_cutoff(instant(through), as_of)
    root, store = destination/'ledger', destination/'pack/archive'
    selected, issues = latest_evaluation(root, store, observed, archive=archive)
    result = dict(asOf=observed.isoformat(), requestedArchiveSha256=archive, archiveIssues=issues)
    if issues['unverified']:
        raise ValueError('Published evaluation archive did not verify')
    if selected is None:
        return dict(result, status='awaiting_evaluation', receipt=None, report=None)
    receipt, report = selected
    if restore_to is not None:
        result['evaluationRestore'] = restore(store, receipt['archiveSha256'], restore_to)
    replay = reproduce_evaluation(project, root, store, receipt, report)
    return dict(result, status='reproduced', receipt=receipt, report=report, **replay)


def margin_timing(destination, through, *, as_of=None):
    """Rebuild the observed financing-data window for each exchange session."""
    from observation_monthly import availability
    from observation_status import archive_index, expected_days, latest_source_evidence, view_attempt
    from etf_research.admission import completed_date
    from etf_research.observation_decision_receipt import deadline

    observed = verified_cutoff(instant(through), as_of)
    root, store = destination/'ledger', destination/'pack/archive'
    config = read(root/'config/research_observation.json')
    start = date.fromisoformat(config['observationEarliestDate'])
    completed = completed_date(observed)
    calendar, unknown = expected_days(root, start, completed+timedelta(days=31), observed=observed)
    days = [day for day in calendar if day<=completed]
    following = dict(zip(calendar, calendar[1:]))
    entries, issues = archive_index(root, store, config, observed, days=days) if days else ({}, {})
    results = []
    for day in days:
        key = day.isoformat()
        records = entries.get(key, ())
        attempts = [view_attempt(receipt, record) for receipt, record in records]
        scheduled = [attempt for attempt in attempts
                     if attempt['qualificationEvidence']['timer']['state']=='scheduled_slot_verified']
        cutoff = deadline(following[day]) if day in following else None
        first = availability(scheduled, 'margin', cutoff, observed)
        if first['readyAt'] is not None:
            matched = next(attempt for attempt in scheduled if attempt['archiveSha256']==first['archiveSha256'])
            first['plannedAt'] = matched['qualificationEvidence']['timer']['plannedAt']
        first_time = instant(first['readyAt']) if first['readyAt'] else None
        missing = {}
        for (receipt, original), view in zip(records, attempts):
            for row in latest_source_evidence(store, receipt)['requests']:
                family = row['source']
                if family not in ('margin','margin_detail') or row['httpStatus']!=200 or row['state'] not in (
                        'empty_response','date_mismatch') or key not in row['expectedDates'] or key in row['returnedDates']:
                    continue
                response = instant(row['receivedAt'])
                if (not instant(original['startedAt'])<=response<=instant(receipt['archiveVerifiedAt'])
                        or (first_time is not None and response>=first_time)):
                    continue
                if family not in missing or response>instant(missing[family]['receivedAt']):
                    missing[family] = dict(request=row['request'], receivedAt=row['receivedAt'],
                                           returnedDates=row['returnedDates'], rowCount=row['rowCount'],
                                           sha256=row['sha256'], archiveSha256=receipt['archive'],
                                           scheduled=view['scheduled'])
        results.append(dict(day=key, firstScheduledVerified=first, lastResponseMissingDate=missing,
                            nextDecisionCutoffAt=cutoff.isoformat() if cutoff else None,
                            archiveIssues=issues.get(key,[])))
    return dict(asOf=observed.isoformat(), calendarUnknownYear=unknown, days=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-spool',type=Path,help='Compare with the Ubuntu production export spool')
    parser.add_argument('--restore-to',type=Path,help='Recover a combined pack and ledger in a new directory')
    parser.add_argument('--label-journal', type=Path,
                        help='Reconcile a saved systemd JSON journal with --label-batch')
    parser.add_argument('--batch-timeline',action='store_true',
                        help='List verified public batches with activation, cutoff, seal time and receipt counts')
    parser.add_argument('--preseal-expectation', type=Path,
                        help='Compare an earlier accounting diagnostic with a verified formal label')
    parser.add_argument('--label-pnl', action='store_true',
                        help='Attribute sealed paired P&L to ETF prices, dividends, commissions and slippage')
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument('--decision-day', type=date.fromisoformat,
                        help='Recompute a session decision and five-session outcome from public evidence')
    checks.add_argument('--label-batch', help='Recompute every label attempt in a verified export batch')
    checks.add_argument('--label-accounting', type=date.fromisoformat,
                        help='Independently reconcile entry orders and available close marks for a label window')
    checks.add_argument('--opening-audit', action='store_true',
                        help='Check archived opening receipts against admitted daily prices')
    checks.add_argument('--baseline-audit', action='store_true',
                        help='Independently recompute the frozen price and turnover decision inputs')
    checks.add_argument('--monthly-coverage', metavar='YYYY-MM',
                        help='Reproduce a month and count study stages at the archived cutoff')
    checks.add_argument('--continuity', action='store_true',
                        help='Reproduce coverage of the first 20 scheduled sessions from public evidence')
    parser.add_argument('--since-study-origin', action='store_true',
                        help='With --continuity, check every due session from the verified study origin')
    checks.add_argument('--calendar-window-audit', action='store_true',
                        help='Reconcile the calendar and boundary exclusions of registered five-session windows')
    checks.add_argument('--sample-ledger', action='store_true',
                        help='Trace study sessions from source receipt to the sealed assessment')
    parser.add_argument('--sample-ledger-day', type=date.fromisoformat,
                        help='Select one trading day from the sample ledger')
    checks.add_argument('--policy-input-audit', type=date.fromisoformat,
                        help='Verify a decision or preview its required policy evidence by scheduled poll')
    checks.add_argument('--fund-flow-audit', action='store_true',
                        help='Reconcile sealed ETF shares, unit NAV and decision inputs')
    checks.add_argument('--margin-timing', action='store_true',
                        help='Rebuild when archived exchange financing data first became verifiable')
    checks.add_argument('--margin-reconciliation', action='store_true',
                        help='Reconcile financing balances and verify the frozen buy-share input')
    checks.add_argument('--source-versions', action='store_true',
                        help='Compare same-date numeric versions across verified source receipts')
    checks.add_argument('--variant-readiness', type=date.fromisoformat,
                        help='Replay feature groups around verified anchor archives for a decision date')
    checks.add_argument('--midterm', action='store_true',
                        help='Reproduce the first published six-month review and verify later copies')
    checks.add_argument('--evaluation', action='store_true',
                        help='Recompute the latest published evaluation available at the requested cutoff')
    checks.add_argument('--evaluation-archive', help='Recompute a specific published evaluation by its SHA256')
    parser.add_argument('--restore-evaluation-to', type=Path,
                        help='Restore the selected sealed evaluation and its bound sources into a new directory')
    parser.add_argument('--as-of', type=instant,
                        help='Use an explicit research cutoff within the verified public evidence chain')
    parser.add_argument('--public-readback-as-of', type=instant,
                        help='Use only the GitHub catalog with a verified read-back by this time')
    args = parser.parse_args()
    if args.sample_ledger_day is not None and not args.sample_ledger:
        parser.error('--sample-ledger-day requires --sample-ledger')
    if args.since_study_origin and not args.continuity:
        parser.error('--since-study-origin requires --continuity')
    if args.label_journal is not None and args.label_batch is None:
        parser.error('--label-journal requires --label-batch')
    if args.preseal_expectation is not None and args.label_accounting is None:
        parser.error('--preseal-expectation requires --label-accounting')
    if args.label_pnl and args.label_accounting is None:
        parser.error('--label-pnl requires --label-accounting')
    wants_evaluation = args.evaluation or args.evaluation_archive is not None
    if args.restore_evaluation_to is not None and not wants_evaluation:
        parser.error('--restore-evaluation-to requires an evaluation query')
    wants_margin = args.margin_timing or args.margin_reconciliation
    wants_restore = (args.decision_day is not None or args.label_batch is not None or args.label_accounting
                     or args.opening_audit
                     or args.baseline_audit or args.sample_ledger or args.continuity or args.calendar_window_audit or args.monthly_coverage is not None
                     or args.policy_input_audit is not None
                     or args.fund_flow_audit or args.source_versions or args.variant_readiness is not None
                     or args.midterm or wants_margin or wants_evaluation)
    if args.label_batch is not None and not BATCH.fullmatch(args.label_batch):
        parser.error('--label-batch expects a scheduled export batch ID')
    if args.as_of is not None and not (args.decision_day or args.label_accounting or args.opening_audit or args.baseline_audit
                                       or args.sample_ledger or args.continuity or args.calendar_window_audit or args.monthly_coverage is not None
                                       or args.policy_input_audit is not None or args.fund_flow_audit
                                       or args.source_versions or args.variant_readiness or args.midterm or wants_margin
                                       or wants_evaluation):
        parser.error('--as-of requires a decision or feature evidence query')
    if args.evaluation_archive is not None:
        from observation_evaluation_status import ARCHIVE_ID

        if not ARCHIVE_ID.fullmatch(args.evaluation_archive):
            parser.error('--evaluation-archive expects a 64-character evaluation SHA256')
    if args.monthly_coverage is not None:
        from observation_monthly import parse_month

        try:
            parse_month(args.monthly_coverage)
        except ValueError as error:
            parser.error(str(error))
    public_clock = {}
    if args.public_readback_as_of is not None:
        if args.public_readback_as_of > datetime.now(timezone.utc):
            parser.error('Public read-back time cannot be in the future')
        proof, catalog = public_readback_selection(ROOT,args.public_readback_as_of)
        public_clock = dict(publicReadbackAsOf=args.public_readback_as_of.isoformat(),publicReadback=proof)
        if catalog is None:
            print(json.dumps(dict(status='public_evidence_'+proof['status'],**public_clock),ensure_ascii=False))
            return
    else:
        catalog = read(ROOT/CATALOG)

    def run(destination):
        result = audit(ROOT, catalog, live_spool=args.live_spool, destination=destination, audit_as_of=args.as_of,
                       include_batch_timeline=args.batch_timeline)
        result.update(public_clock)
        if public_clock and result['liveComparison'] is not None:
            result['liveComparison']['scope'] = 'live_spool_at_run'
        if args.decision_day is not None:
            result['sessionEvidence'] = verify_session(ROOT, destination, args.decision_day,
                                                       result['publishedThrough'], as_of=args.as_of)
        if args.label_batch is not None:
            result['labelBatchEvidence'] = verify_label_batch(ROOT, destination, catalog, args.label_batch)
            if args.label_journal is not None:
                from observation_label_run_audit import audit_run, read_journal

                journal = read_journal(args.label_journal)
                result['labelRunAudit'] = audit_run(result['labelBatchEvidence'], journal)
        if args.label_accounting is not None:
            from observation_decision_status import decision_row
            from observation_label_accounting_audit import audit_label_accounting

            entry = args.label_accounting
            root, store = destination/'ledger', destination/'pack/archive'
            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            decision = decision_row(root, store, entry, observed, planned=True)
            label = verify_session_label(ROOT, root, store, entry, observed, decision)
            result['labelAccounting'] = audit_label_accounting(ROOT, root, store, entry, observed, decision, label)
            if args.label_pnl:
                from observation_label_pnl import label_pnl_attribution

                result['labelPnlAttribution'] = label_pnl_attribution(result['labelAccounting'])
            if args.preseal_expectation is not None:
                body = args.preseal_expectation.read_bytes()
                expected = json.loads(body)
                if expected['entryDay'] != str(entry):
                    raise ValueError('Requested day differs from the pre-seal comparison')
                result['presealComparison'] = compare_verified_preseal(root, expected, label, observed)
                result['presealComparison']['expectationSha256'] = sha256(body).hexdigest()
        if args.opening_audit:
            from observation_opening_audit import audit_openings
            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            result['openingAudit'] = audit_openings(ROOT, destination, observed)
        if args.baseline_audit:
            from observation_baseline_audit import audit_baseline
            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            result['baselineAudit'] = audit_baseline(ROOT, destination, observed)
        if args.monthly_coverage is not None:
            from seal_observation_monthly import monthly_research_view

            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            result['monthlyCoverage'] = monthly_research_view(
                destination/'ledger', destination/'pack/archive', args.monthly_coverage, observed)
        if args.continuity:
            from observation_continuity import audit as audit_continuity
            from run_research_observation import first_archive

            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            ledger, store = destination/'ledger', destination/'pack/archive'
            origin = first_archive(ledger,store,observed) if args.since_study_origin else None
            if args.since_study_origin and origin is None:
                result['continuity'] = dict(status='observation_origin_pending',asOf=observed.isoformat())
            else:
                result['continuity'] = audit_continuity(ledger,store,observed,include_decision_timing=True,
                                                        study_origin=origin)
        if args.calendar_window_audit:
            from observation_calendar_window_audit import audit as audit_calendar_windows

            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            result['calendarWindows'] = audit_calendar_windows(destination/'ledger', destination/'pack/archive', observed)
        if args.sample_ledger:
            from observation_sample_ledger import sample_ledger
            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            result['sampleLedger'] = sample_ledger(destination/'ledger', destination/'pack/archive', observed,
                                                   selected_day=args.sample_ledger_day,
                                                   include_fold_accounting=args.sample_ledger_day is None)
        if args.policy_input_audit is not None:
            from observation_policy_input_audit import audit_policy_input
            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            result['policyInputAudit'] = audit_policy_input(ROOT, destination, args.policy_input_audit, observed)
        if args.fund_flow_audit:
            from observation_fund_flow_audit import audit_fund_flows
            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            result['fundFlowAudit'] = audit_fund_flows(destination, observed)
        if args.margin_timing:
            result['marginTiming'] = margin_timing(destination, result['publishedThrough'], as_of=args.as_of)
        if args.margin_reconciliation:
            from observation_margin_reconciliation import margin_reconciliation
            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            result['marginReconciliation'] = margin_reconciliation(destination, observed)
        if args.source_versions:
            from observation_source_versions import audit_source_versions
            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            result['sourceVersions'] = audit_source_versions(destination, observed)
        if args.variant_readiness is not None:
            from observation_source_timing import variant_readiness
            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            result['variantReadiness'] = variant_readiness(
                ROOT, destination/'ledger', destination/'pack/archive', args.variant_readiness, observed)
        if args.midterm:
            observed = verified_cutoff(instant(result['publishedThrough']), args.as_of)
            result['midtermEvidence'] = verify_midterm_review(
                ROOT, destination/'ledger', destination/'pack/archive', observed)
        if wants_evaluation:
            result['evaluationEvidence'] = verify_published_evaluation(
                ROOT, destination, result['publishedThrough'], as_of=args.as_of, archive=args.evaluation_archive,
                restore_to=args.restore_evaluation_to)
        return result

    try:
        if wants_restore and args.restore_to is None:
            with TemporaryDirectory(prefix='etf-session-evidence-') as working:
                result = run(Path(working) / 'evidence')
        else:
            result = run(args.restore_to)
    except ValueError as error:
        parser.exit(2, str(error) + '\n')
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
