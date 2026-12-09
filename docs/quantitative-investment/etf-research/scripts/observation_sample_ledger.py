"""Trace scheduled study days from source collection through the sealed assessment."""
from collections import Counter
from datetime import date, timedelta

from observation_decision_status import FIRST_DECISION, SEALED_INPUT, decision_row
from observation_evaluation_status import latest_evaluation
from observation_forecast_status import forecast_row
from observation_label_status import label_row
from observation_out_of_sample import UNVERIFIED_EVIDENCE, VARIANT_NAMES, WAITING_LABELS, calendar_plan
from observation_status import archive_index, day_row, expected_days, view_attempt
from seal_observation_decision import first_archive
from etf_research.admission import completed_date
from etf_research.evidence_archive import safe_path
from etf_research.observation_decision_receipt import DECISIONS, deadline
from etf_research.observation_experiment import (
    GROUPS, MIN_EVENTS, MIN_QUARTERS, MIN_TEST, PRIMARY, VARIANTS, label_floor, shifted_month,
)
from etf_research.policy_events import TZ, instant
from etf_research.publication import read


ANCHOR_INPUTS = dict(zip((*GROUPS['etf'], *GROUPS['margin']), ('510300', '511010', 'margin'), strict=True))


def assessment_by_day(report):
    """Check that unique coverage rows account for each published gate count."""
    indexed = {}
    counts = {}
    if report is None:
        return indexed, counts
    if set(report['comparisons']) != set(VARIANT_NAMES):
        raise ValueError('Assessment does not cover the registered comparisons')
    assessed_at = instant(report['asOf'])
    for variant, group in report['comparisons'].items():
        seen = set()
        included = []
        for item in group['coverage']:
            day = item['entryDay']
            if day in seen:
                raise ValueError(f'Duplicate {variant} assessment date: {day}')
            seen.add(day)
            if item['reason'] is None:
                if (item['labelStatus'] != 'evidence_complete' or not item.get('labelArchiveSha256')
                        or item['forecastStatus'] != 'sealed_predictions' or not item.get('forecastArchiveSha256')):
                    raise ValueError(f'Missing pair evidence for {variant} on {day}')
                forecast_at = instant(item['forecastSealedAt'])
                ready_at = instant(item['labelReadyAt'])
                if not forecast_at <= deadline(date.fromisoformat(day)) < ready_at <= assessed_at:
                    raise ValueError(f'Pair evidence falls outside the assessment clock for {variant} on {day}')
                included.append(item)
            indexed.setdefault(day, {})[variant] = item
        actual = dict(completedPairs=len(included), quarters=len({item['fold'] for item in included}),
                      independentEvents=len({event for item in included for event in item['eventIds']}))
        if any(group['score'][key] != value for key, value in actual.items()):
            raise ValueError(f'Daily assessment rows do not reconcile with the {variant} counts')
        uses_policy = 'policyActiveCount' in VARIANTS[variant]
        shortfall = dict(pairs=max(0, MIN_TEST-actual['completedPairs']),
                         folds=max(0, MIN_QUARTERS-actual['quarters']),
                         policyEvents=max(0, MIN_EVENTS-actual['independentEvents']) if uses_policy else 0)
        if group['shortfall'] != shortfall:
            raise ValueError(f'Daily assessment rows do not reconcile with the {variant} shortfall')
        counts[variant] = actual
    return indexed, counts


def audit_assessment_gates(report, schedule):
    """Reconcile publishable outcomes with the calendar and unique paired evidence."""
    if report['thresholds'] != dict(pairs=MIN_TEST, folds=MIN_QUARTERS, policyEvents=MIN_EVENTS):
        raise ValueError('Assessment thresholds differ from the registered experiment')
    origin = report['studyOrigin']
    if origin is None:
        if report['status'] != 'observation_origin_pending' or report['comparisons']:
            raise ValueError('Assessment published results without a study origin')
        return dict(status='observation_origin_pending', comparisons={})

    _, counts = assessment_by_day(report)
    observed = instant(report['asOf'])
    final_day = shifted_month(date.fromisoformat(origin['date']), 12)
    last_label = max((label_floor(window) for fold in schedule.values() for window in fold['windows']),
                     default=observed)
    if observed.astimezone(TZ).date() < final_day or observed < last_label:
        phase = 'observation_in_progress'
    elif any(fold['unknownYear'] is not None for fold in schedule.values()):
        phase = 'calendar_unverified'
    else:
        phase = 'evaluation_available'

    metrics = {'baselineMae', 'expandedMae', 'pairedImprovementInterval'}
    groups = {}
    for variant, group in report['comparisons'].items():
        score = group['score']
        reasons = {row['reason'] for row in group['coverage']}
        shortfall = group['shortfall']
        wanted = {phase}
        if phase == 'evaluation_available':
            if reasons & UNVERIFIED_EVIDENCE:
                wanted = {'final_evidence_unverified'}
            elif reasons & WAITING_LABELS:
                wanted = {'final_labels_pending'}
            elif any(shortfall.values()):
                wanted = {'insufficient_samples'}
            elif variant == PRIMARY:
                wanted = {'uncertain', 'improved', 'not_established'}
            else:
                wanted = {'exploratory'}
        status = score['status']
        if status not in wanted:
            raise ValueError(f'Assessment outcome does not follow the verified gates for {variant}')
        publishes_metrics = status in {'uncertain', 'improved', 'not_established', 'exploratory'}
        if metrics.intersection(score) != (metrics if publishes_metrics else set()):
            raise ValueError(f'Assessment metric presence does not follow the verified gates for {variant}')
        groups[variant] = dict(counts[variant], status=status, shortfall=shortfall,
                               publishesMetrics=publishes_metrics)

    states = {group['status'] for group in groups.values()}
    status = next((blocker for blocker in ('final_evidence_unverified', 'final_labels_pending')
                   if blocker in states), phase)
    if status != report['status']:
        raise ValueError('Assessment status does not reconcile with its comparison gates')
    return dict(status=status, comparisons=groups)


def collection_day(day, entries, issues, observed):
    key = day.isoformat()
    result = day_row(key, True, entries, issues)
    if result['status'] == 'missing' and day > completed_date(observed):
        result['status'] = 'awaiting_market_close'
    result['attempts'] = [view_attempt(receipt, record) for receipt, record in entries.get(key, ())]
    result['firstQualified'] = next((item for item in result['attempts'] if item['qualified']), None)
    return result


def decision_inputs(root, day, decision, observed):
    if decision['status'] not in SEALED_INPUT:
        return dict(anchorDay=None, evidenceCutoff=None), min(observed, instant(decision['deadline'])), None
    accepted = decision['latest']
    path = safe_path(root, f'{DECISIONS}/{day}/{accepted["id"]}/records/inputs.json')
    inputs = read(path)
    return ({key: inputs[key] for key in ('anchorDay', 'evidenceCutoff', 'computedAt')},
            instant(inputs['evidenceCutoff']), inputs)


def anchor_input_sources(inputs, records, cutoff):
    """Identify only source archives explicitly referenced by the sealed input."""
    if inputs is None:
        return {}
    eligible = {receipt['archive']: receipt for receipt, _ in records
                if instant(receipt['archiveVerifiedAt']) <= cutoff}
    anchor = inputs['anchorDay']
    evidence = {}
    for feature, group in ANCHOR_INPUTS.items():
        cell = inputs['cells'].get(feature)
        item = dict(status='missing_at_decision' if cell is None else 'unverified',
                    usedArchive=None, receivedAt=None, retryArchive=None)
        evidence[feature] = item
        if cell is None or cell['asOf'] != anchor or cell['verified'] is not True:
            continue
        refs = {(ref['root'], ref['path'], ref['sha256']) for ref in cell['evidence']}
        identities = {digest for kind, _, digest in refs if kind == 'archive'}
        matched = [eligible[digest] for digest in sorted(identities) if digest in eligible]
        clocks = {instant(clock) for clock in cell['dependencyReadyAt']}
        received = instant(cell['receivedAt'])
        if len(matched) != len(identities) or received > cutoff or any(
                ('archive', 'snapshots/'+receipt['archive']+'.json', receipt['archive']) not in refs or
                ('observations', receipt['attempt']+'/manifest.json', receipt['attemptManifestSha256']) not in refs or
                instant(receipt['archiveVerifiedAt']) not in clocks for receipt in matched):
            continue
        recovery = inputs.get('transportRecoveries', {}).get(anchor, {}).get(group)
        retry = None
        if recovery is None and len(matched) == 1:
            used, = matched
        elif recovery is not None and len(matched) == 2:
            attempts = {receipt['attempt']: receipt for receipt in matched}
            used = attempts.get(recovery['usedAttempt'])
            retry = attempts.get(recovery['retryAttempt'])
            if used is None or retry is None or instant(used['archiveVerifiedAt']) >= instant(retry['archiveVerifiedAt']):
                continue
        else:
            continue
        if received <= instant(used['archiveVerifiedAt']):
            item.update(status='verified', usedArchive=source_archive(used), receivedAt=cell['receivedAt'],
                        retryArchive=source_archive(retry) if retry else None)
    return evidence


def source_archive(receipt):
    return dict(archiveSha256=receipt['archive'], archivedAt=receipt['archiveVerifiedAt'])


def sample_ledger(root, store, observed, *, assessment=None, selected_day=None, include_fold_accounting=False):
    origin = first_archive(root, store, observed)
    result = dict(schemaVersion=1, asOf=observed.astimezone(TZ).isoformat(), studyOrigin=origin)
    if selected_day is not None:
        result.update(auditScope='selected_day', requestedDay=str(selected_day))
    if origin is None:
        return dict(result, status='observation_origin_pending', rows=[])

    start = date.fromisoformat(origin['date'])
    end = shifted_month(start, 12)
    last = min(end - timedelta(days=1), observed.astimezone(TZ).date())
    days, unknown = expected_days(root, start, last, observed=observed)
    before, _ = expected_days(root, start-timedelta(days=31), start-timedelta(days=1), observed=observed)
    opening_anchor = before[-1] if before else None
    calendar = ([opening_anchor] if opening_anchor else []) + list(days)
    anchors = dict(zip(calendar[1:], calendar))
    selected_days = days
    capture_days = calendar
    if selected_day is not None:
        if selected_day not in calendar:
            status = ('outside_study' if not start <= selected_day <= last else
                      'calendar_unverified' if unknown is not None and selected_day.year >= unknown else 'not_scheduled')
            return dict(result, status=status, finalOn=str(end), calendarUnknownYear=unknown, rows=[])
        selected_days = (selected_day,)
        capture_days = sorted({day for day in (selected_day, anchors.get(selected_day)) if day is not None})
    config = read(root/'config/research_observation.json')
    entries, issues = archive_index(root, store, config, observed, days=capture_days)
    collections = {day: collection_day(day, entries, issues, observed) for day in capture_days}

    if assessment is None:
        assessment, assessment_issues = latest_evaluation(root, store, observed)
    else:
        assessment_issues = dict(unverified=0, pending=0)
    receipt, report = assessment or (None, None)
    if report is not None and report['studyOrigin'] not in (None, origin):
        raise ValueError('Assessment belongs to a different study origin')
    assessments, pairs = assessment_by_day(report) if report and report['studyOrigin'] else ({}, {})
    phases = calendar_plan(root, start, observed)
    fold_days = {day: fold for fold, phase in phases.items() for day in phase['calendar']}
    eligible_windows = {window.entry for phase in phases.values() for window in phase['windows']}
    first_fold = min(phases)

    rows, model_cache = [], {}
    for day in selected_days:
        collection = collections[day]
        if day < FIRST_DECISION or day == opening_anchor:
            rows.append(dict(day=str(day), collection=collection, phase='prelaunch'))
            continue
        decision = decision_row(root, store, day, observed, planned=True, details=True)
        inputs, reference_time, sealed = decision_inputs(root, day, decision, observed)
        anchor = anchors.get(day)
        if inputs['anchorDay'] is not None and inputs['anchorDay'] != str(anchor):
            raise ValueError(f'Sealed decision anchor differs from the verified calendar on {day}')
        source = collections.get(anchor)
        first_good = source['firstQualified'] if source else None
        source_at_decision = (instant(first_good['archivedAt']) <= reference_time) if first_good else (
            False if source else None)
        label = label_row(root, store, day, observed, decision)
        forecast = forecast_row(root, store, day, observed, origin, decision, details=True, models=model_cache)
        comparison = assessments.get(str(day), {})
        fold = fold_days.get(day)
        phase = ('initial_training' if day < first_fold else 'calendar_unverified' if fold is None else
                 'out_of_sample' if day in eligible_windows else 'window_outside_fold')
        rows.append(dict(day=str(day), phase=phase, fold=str(fold) if fold else None, collection=collection,
                         decision=decision, inputClock=inputs, anchorDay=str(anchor) if anchor else None,
                         anchorQualification=dict(qualifiedByReferenceTime=source_at_decision,
                             referenceAt=reference_time.isoformat(), firstQualified=first_good),
                         anchorInputSources=anchor_input_sources(sealed, entries.get(str(anchor), ()), reference_time),
                         label=label, forecast=forecast, assessment=comparison))

    rows_by_day = {row['day']: row for row in rows}
    study_days = set(map(str, days))
    for day, comparisons in assessments.items():
        if day not in study_days:
            raise ValueError(f'Assessment date outside the verified study calendar: {day}')
        if day not in rows_by_day:
            continue
        row = rows_by_day[day]
        for variant, item in comparisons.items():
            if item['reason'] is not None:
                continue
            label, forecast = row['label'], row['forecast']
            if (row['phase'] != 'out_of_sample' or item['fold'] != row['fold']
                    or label['status'] != 'evidence_complete' or forecast['status'] != 'sealed_predictions'
                    or item['lastSession'] != label['sessions'][-1]
                    or item['labelArchiveSha256'] != label['latest']['archiveSha256']
                    or item['forecastArchiveSha256'] != forecast['latest']['archiveSha256']
                    or item['eventIds'] != forecast['latest']['comparisons'].get(variant,{}).get('eventIds')
                    or instant(item['labelReadyAt']) != instant(label['readyAt'])
                    or instant(item['forecastSealedAt']) != instant(forecast['readyAt'])):
                raise ValueError(f'Qualified pair proof differs for {variant} on {day}')
    if include_fold_accounting and report is not None and report['studyOrigin'] is not None:
        from observation_policy_event_accounting import audit_policy_events
        from observation_sample_accounting import fold_sample_accounting

        result['holdoutAccounting'] = fold_sample_accounting(root,report)
        result['policyEventAccounting'] = audit_policy_events(root,store,report)
    return dict(result, status='verified', finalOn=str(end), calendarUnknownYear=unknown,
                openingAnchor=collections.get(opening_anchor),
                phases=dict(Counter(row['phase'] for row in rows)), assessments=pairs,
                assessmentArchive=(dict(archiveSha256=receipt['archiveSha256'], archivedAt=receipt['archiveVerifiedAt'],
                                        cutoffAt=report['asOf'], status=report['status']) if receipt else None),
                assessmentIssues=assessment_issues, rows=rows)
