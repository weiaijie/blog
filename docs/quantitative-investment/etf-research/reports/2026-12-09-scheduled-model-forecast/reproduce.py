"""Audit the absence of early forecasts against the original scheduler and public evidence."""

from collections import Counter
from datetime import datetime, time, timedelta
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from audit_observation_night_release import original_job
from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from observation_decision_status import decision_row
from observation_label_run_audit import journal_time, read_journal
from observation_sample_ledger import sample_ledger
from observation_training_coverage import training_coverage
from seal_observation_forecasts import LOG as FORECASTS, START as FORECAST_SLOT, TIMER as FORECAST_TIMER, current_slot
from train_observation_models import LOG as MODELS, TIMER as MODEL_TIMER, describe_fold
from etf_research.admission import sessions_between
from etf_research.exchange_calendar import calendar_at
from etf_research.observation_decision_receipt import deadline
from etf_research.observation_slots import manager_activation, trigger_instant
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'
MODEL_SLOT = time(7,45)
MODEL_SERVICE = MODEL_TIMER.replace('.timer','.service')
FORECAST_SERVICE = FORECAST_TIMER.replace('.timer','.service')


def original_schedule(service, slot, day, journal):
    result = original_job(service,journal)
    start = datetime.combine(day,slot,TZ)
    if (not start <= instant(result['startedAt']) <= instant(result['finishedAt']) < start+timedelta(minutes=1)
            or not re.fullmatch(r'[a-f0-9]{32}',result['invocationId'])):
        raise ValueError(f'Unexpected original service clock for {service} on {day}')
    return result


def audit_day(day, journal, root, store, origin):
    model = original_schedule(MODEL_SERVICE,MODEL_SLOT,day,journal)
    forecast = original_schedule(FORECAST_SERVICE,FORECAST_SLOT,day,journal)
    model_observed = instant(model['summary']['observedAt'])
    if not instant(model['startedAt']) <= model_observed <= instant(model['loggedAt']):
        raise ValueError(f'Model observation time disagrees with journal on {day}')
    status = describe_fold(origin,model_observed)
    if status['status']!='training_accumulation' or model['summary']!=dict(status,observedAt=model_observed.isoformat()):
        raise ValueError(f'Model status does not match the original pre-fold schedule on {day}')

    result = forecast['summary']
    started = instant(result['startedAt'])
    trigger = result['trigger']
    activation = manager_activation(trigger,FORECAST_TIMER,(FORECAST_SLOT,),started)
    if (activation is None or not current_slot(trigger,day,started) or trigger['id'] != forecast['invocationId']
            or result['entryDay']!=str(day) or not instant(forecast['startedAt']) <= started <= instant(forecast['loggedAt'])
            or instant(forecast['finishedAt']) > deadline(day)):
        raise ValueError(f'Forecast clock, invocation or cutoff does not reconcile on {day}')
    calendar = calendar_at(root,started)
    trading = bool(sessions_between(calendar.ranges,day,day))
    expected = status['status'] if trading else 'not_scheduled'
    if result['status'] != expected or set(result) != {'entryDay','startedAt','trigger','status'}:
        raise ValueError(f'Forecast result disagrees with the verified exchange session on {day}')

    decision = None
    if trading:
        at_start = decision_row(root,store,day,started,planned=True)
        at_cutoff = decision_row(root,store,day,deadline(day),planned=True)
        if at_cutoff['status']!='eligible_inputs':
            raise ValueError(f'No published eligible decision by the registered cutoff on {day}')
        latest = at_cutoff['latest']
        decision = dict(atForecastStart=at_start['status'],atDeadline=at_cutoff['status'],
                        archiveSha256=latest['archiveSha256'],archivedAt=latest['archivedAt'],
                        availableVariants=latest['availableVariants'])
    return dict(day=str(day), tradingDay=trading, decision=decision, model=model, forecast=forecast,
                managerForecastActivation=activation.isoformat(),
                forecastEnvironmentMatched=(trigger_instant(trigger['timerRealtimeUsec'])==activation))


def reproduce():
    capture = read(REPORT/'capture.json')
    journal_path = REPORT/'journal.jsonl'
    if (capture['schemaVersion'] != 1 or capture['source'] != 'systemd_user_journal'
            or capture['journalSha256'] != sha(journal_path)):
        raise ValueError('Original scheduler journal SHA256 differs')
    expected_units = {MODEL_SERVICE, MODEL_TIMER, FORECAST_SERVICE, FORECAST_TIMER}
    if set(capture['liveUnitSha256']) != expected_units or any(
            sha(PROJECT/'deploy'/name)!=digest for name,digest in capture['liveUnitSha256'].items()):
        raise ValueError('Current Git timer definitions differ from the captured Ubuntu definitions')
    since, cutoff = map(instant,(capture['since'],capture['through']))
    journal = read_journal(journal_path)
    if (not since <= cutoff <= instant(capture['capturedAt']) or len(journal)!=capture['journalRows']
            or any(not since<=journal_time(row)<=cutoff for row in journal)):
        raise ValueError('Scheduler journal extends beyond its evidence bounds')
    days = (cutoff.astimezone(TZ).date()-since.astimezone(TZ).date()).days+1
    if len(journal)!=days*6:
        raise ValueError('Expected a start, original result and terminal state for both services each day')

    catalog = publication_catalog_at(PROJECT,read(PROJECT/CATALOG),MANIFEST)
    with TemporaryDirectory(prefix='etf-model-forecast-audit-') as temporary:
        restored = Path(temporary)/'public'
        published = audit(PROJECT,catalog,destination=restored)
        if instant(published['publishedThrough'])!=cutoff:
            raise ValueError('Published evidence cutoff differs from the original journal cutoff')
        root, store = restored/'ledger', restored/'pack/archive'
        evidence = sample_ledger(root,store,cutoff)
        origin = evidence['studyOrigin']
        checks = []
        for offset in range(days):
            day = since.astimezone(TZ).date()+timedelta(days=offset)
            day_journal = [row for row in journal if journal_time(row).astimezone(TZ).date()==day]
            checks.append(audit_day(day,day_journal,root,store,origin))
        invocations = {row[kind]['invocationId'] for row in checks for kind in ('model','forecast')}
        if len(invocations)!=len(checks)*2:
            raise ValueError('Scheduler invocation was counted twice')
        trading_days = [row['day'] for row in checks if row['tradingDay']]
        if trading_days!=[row['day'] for row in evidence['rows'] if row['phase']=='initial_training']:
            raise ValueError('Live scheduler trading days differ from the initial-training ledger')
        model_receipts = len(list((root/MODELS).rglob('receipt.json')))
        forecast_receipts = len(list((root/FORECASTS).rglob('receipt.json')))
        if model_receipts or forecast_receipts or any(row['completedPairs'] for row in evidence['assessments'].values()):
            raise ValueError('A sealed prediction or model was present during the audited accumulation phase')
        preview = training_coverage(root,store,cutoff)

    return dict(schemaVersion=1, journalSha256=capture['journalSha256'], publishedManifestSha256=MANIFEST,
                asOf=cutoff.isoformat(), studyOrigin=origin, checkedNaturalDays=len(checks), checkedTradingDays=len(trading_days),
                retainedJournalRows=len(journal), uniqueServiceInvocations=len(invocations),
                checkedModelRuns=len(checks), forecastStates=dict(Counter(row['forecast']['summary']['status'] for row in checks)),
                forecastEnvironmentDisagreements=[row['day'] for row in checks if not row['forecastEnvironmentMatched']],
                publishedModelReceipts=model_receipts, publishedForecastReceipts=forecast_receipts,
                firstFoldStart=preview['firstFoldStart'], trainingCutoff=preview['trainingCutoff'],
                firstFoldComparisons=preview['comparisons'], pairCounts=evidence['assessments'], runs=checks)


if __name__ == '__main__':
    print(json.dumps(reproduce(),ensure_ascii=False,indent=2,allow_nan=False))
