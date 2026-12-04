"""Reproduce source availability from the original scheduled daily capture receipts."""
import argparse
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from check_session_transition import check_operation
from observation_label_run_audit import journal_time, read_journal
from observation_price_inputs import admitted_operation, admitted_prices
from prepare_forward_failures import matched_failures
from etf_research.admission import completed_date, parse_prices, sessions_between
from etf_research.baselines import SYMBOLS
from etf_research.evidence_archive import safe_path
from etf_research.exchange_calendar import calendar_at
from etf_research.official_history import parse_dayk
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha, verify_bundle


ROOT = Path(__file__).resolve().parents[1]
FIELDS = ('open', 'high', 'low', 'close')
DAILY_SERVICE = 'etf-research-daily.service'
START_REQUEST_BLOCKED = f'{DAILY_SERVICE}: Start request repeated too quickly.'
UNIT_STARTING = '7d4958e842da4a758f6c1cdc7b36dcc5'


def source_view(folder, day, provider, symbol, name, request, started, finished):
    path = folder/(name+'.body')
    requested = instant(request['requested_at_utc'])
    url = urlsplit(request['url'])
    params = parse_qs(url.query)
    if (sha(path) != request['sha256'] or not started <= requested <= finished
            or url.scheme!='https' or url.username or url.password):
        raise ValueError(f'Response is not bound to the operation: {folder.name}/{name}')
    if provider == 'sohu' and (url.hostname!='q.stock.sohu.com' or params.get('code')!=['cn_'+symbol]
                              or params.get('end')!=[day.strftime('%Y%m%d')] or params.get('period')!=['d']):
        raise ValueError(f'Sohu request date or instrument differs for {folder.name}/{name}')
    row = dict(provider=provider, symbol=symbol, requestedAt=requested.isoformat(), httpStatus=request['status'],
               requestUrl=request['url'], responseSha256=request['sha256'], requestName=name,
               targetOhlc=None, lastDate=None)
    if request['status'] != 200 or request['curl_exit'] or request.get('error'):
        return dict(row, status='response_unavailable', reason=request.get('error'))
    try:
        body = path.read_bytes()
        if provider == 'sse':
            bars = parse_dayk(body.decode('utf-8'), symbol)
        else:
            bars = {d: {field: getattr(bar, field) for field in FIELDS}
                    for d, bar in parse_prices(body, provider, day).items()}
    except (ValueError, KeyError, TypeError, ArithmeticError) as error:
        return dict(row, status='response_unverified', reason=str(error)[:240])
    bounded = [value for value in bars if value<=day]
    row['lastDate'] = str(max(bounded)) if bounded else None
    if day not in bars:
        return dict(row, status='target_date_absent')
    row['targetOhlc'] = {field: format(bars[day][field].normalize(), 'f') for field in FIELDS}
    return dict(row, status='target_date_present')


def capture_view(root, day, operation, bundle, receipt):
    started = instant(receipt['started_at_utc'])
    finished = instant(receipt['finished_at_utc'])
    sources, manifests = [], {}
    for kind in ('prices', 'official'):
        folder = safe_path(root, f'data/snapshots/{bundle.name}-{kind}')
        if not folder.exists():
            continue
        verify_bundle(folder)
        requests = {row['name']: row for row in read(folder/'requests.json')}
        if kind == 'prices':
            config = read(folder/'config.json')
            if config['through'] != str(day):
                raise ValueError(f'Wrong valuation date for {folder.name}')
            jobs = [(provider, symbol, config['prices'][symbol][provider])
                    for symbol in SYMBOLS for provider in ('sina','sohu')]
        else:
            jobs = [('sse', symbol, 'sse_dayk_'+symbol) for symbol in SYMBOLS]
        for provider, symbol, name in jobs:
            sources.append(source_view(folder, day, provider, symbol, name, requests[name], started, finished))
        manifests[(folder/'manifest.json').relative_to(root).as_posix()] = sha(folder/'manifest.json')
    return dict(operation=operation.relative_to(root).as_posix(), bundle=bundle.relative_to(root).as_posix(),
                finishedAt=finished.isoformat(), result=receipt['result']['status'],
                error=receipt['result'].get('error'), operationManifestSha256=sha(operation/'manifest.json'),
                sourceManifests=manifests, sources=sources)


def day_view(root, day, observed):
    attempts = [capture_view(root, day, operation, bundle, receipt)
                for operation, bundle, receipt, _, _ in matched_failures(root, day, observed)]
    published = admitted_operation(root, day, observed, require_account_binding=True, first=True)
    accepted = None
    if published:
        receipt, operation = published
        confirmed = check_operation(operation, root=root)
        if confirmed['status']=='timer_published_new_sessions' and str(day) in confirmed['sessions_appended']:
            bundle = safe_path(root, receipt['result']['bundle'])
            accepted = capture_view(root, day, operation, bundle, receipt)
            attempts.append(accepted)
            actual = {row['symbol']: row['targetOhlc'] for row in accepted['sources'] if row['provider']=='sse'}
            for attempt in attempts:
                for row in attempt['sources']:
                    if row['targetOhlc'] is not None:
                        row['matchesPublishedOhlc'] = row['targetOhlc']==actual.get(row['symbol'])
    ordered = sorted(attempts, key=lambda attempt: instant(attempt['finishedAt']))
    return dict(day=str(day), scheduledPublishAt=accepted['finishedAt'] if accepted else None,
                blockedAttempts=len(attempts)-int(accepted is not None), attempts=ordered)


def daily_source_view(root, observed, day=None):
    session_cutoff = completed_date(observed)
    calendar = calendar_at(root, observed).ranges
    if day is None:
        first = session_cutoff-timedelta(days=31)
        if any(str(year) not in calendar for year in range(first.year, session_cutoff.year+1)):
            return dict(asOf=observed.isoformat(), status='calendar_unverified', day=None, attempts=[])
        days = sessions_between(calendar, first, session_cutoff)
        if not days:
            return dict(asOf=observed.isoformat(), status='calendar_unverified', day=None, attempts=[])
        day = days[-1]
    base = dict(asOf=observed.isoformat(), day=str(day))
    if str(day.year) not in calendar:
        return dict(base, status='calendar_unverified', attempts=[])
    if not sessions_between(calendar, day, day):
        return dict(base, status='market_closed', attempts=[])
    if day > session_cutoff:
        return dict(base, status='waiting_close', attempts=[])
    view = day_view(root, day, observed)
    status = ('published' if view['scheduledPublishAt'] else 'blocked' if view['attempts'] else 'no_receipts')
    return dict(view, asOf=base['asOf'], status=status)


def close_readiness(root, days, observed, deadline):
    """Check the five-session label's close evidence at a separate daily cutoff."""
    rows = []
    for day in days:
        cutoff = datetime.combine(day, deadline, TZ)
        checked_at = min(observed, cutoff)
        row = dict(day=str(day), cutoffAt=cutoff.isoformat(), checkedAt=checked_at.isoformat(),
                   availableAt=None, publicationThrough=None, evidence=[])
        try:
            result = admitted_prices(root, day, checked_at, allow_catchup=True)
            if result is not None:
                status = 'verified_by_cutoff'
            elif observed < cutoff:
                status = 'awaiting_cutoff'
            else:
                result = admitted_prices(root, day, observed, allow_catchup=True) if observed > cutoff else None
                status = 'verified_later' if result is not None else 'publication_missing'
        except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as error:
            rows.append(dict(row, status='evidence_unverified', reason=str(error)[:240]))
            continue
        if result is not None:
            row.update(availableAt=result['availableAt'], publicationThrough=result.get('publicationThrough',str(day)),
                       evidence=result['evidence'])
        rows.append(dict(row,status=status))
    return dict(localTime=deadline.isoformat(), timezone='Asia/Shanghai',
                counts=dict(sorted(Counter(row['status'] for row in rows).items())), sessions=rows)


def audit_service_journal(root, view, observed, entries):
    """Match actual close jobs to original operation receipts and record manager refusals."""
    day = date.fromisoformat(view['day'])
    since = datetime.combine(day,time(16),TZ)
    expected = {row['operation'] for row in view['attempts']}
    matched, results, starts, refusals = set(), [], [], []
    for entry in entries:
        logged = journal_time(entry)
        if not since <= logged <= observed or logged.astimezone(TZ).date()!=day:
            continue
        message = entry.get('MESSAGE','')
        if entry.get('USER_UNIT')==DAILY_SERVICE and entry.get('_COMM')=='systemd':
            if entry.get('MESSAGE_ID')==UNIT_STARTING and entry.get('JOB_TYPE')=='start':
                starts.append(logged.isoformat())
            if message==START_REQUEST_BLOCKED:
                refusals.append(dict(at=logged.isoformat(),message=message))
        if (entry.get('_SYSTEMD_USER_UNIT')!=DAILY_SERVICE or entry.get('_TRANSPORT')!='stdout'
                or not isinstance(message,str) or not message.startswith('{')):
            continue
        record = json.loads(message)
        if not isinstance(record,dict) or not {'operation','started_at_utc','finished_at_utc','result'} <= record.keys():
            continue
        path = record.get('operation')
        trigger = record.get('systemd_trigger') or {}
        invocation = entry.get('_SYSTEMD_INVOCATION_ID')
        if (not path or not invocation or trigger.get('invocation_id')!=invocation
                or not since <= instant(record['started_at_utc']) <= instant(record['finished_at_utc']) <= logged):
            raise ValueError('Daily result does not match its journal invocation or service window')
        row = dict(operation=path, invocationId=invocation, loggedAt=logged.isoformat(),
                   result=(record.get('result') or {}).get('status'), archiveMatch='not_in_price_attempts')
        if path in expected:
            receipt = safe_path(root, path+'/result.json')
            row['archiveMatch'] = 'matched' if read(receipt)==record else 'different'
            if row['archiveMatch']=='matched':
                matched.add(path)
            row['receiptSha256'] = sha(receipt)
        results.append(row)
    return dict(day=str(day), fromAt=since.isoformat(), asOf=observed.isoformat(), managerStarts=starts,
                startRequestsRefused=refusals, processResults=results,
                verifiedPriceOperations=sorted(matched), withoutJournalMatch=sorted(expected-matched))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--from', dest='first', type=date.fromisoformat, required=True)
    parser.add_argument('--through', type=date.fromisoformat, required=True)
    parser.add_argument('--as-of', type=instant)
    parser.add_argument('--close-deadline', type=time.fromisoformat, metavar='HH:MM',
                        help='Compare each completed session with a Beijing close-evidence cutoff')
    parser.add_argument('--service-journal', type=Path, help='Reconcile the saved daily systemd JSON journal')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    observed = args.as_of or now.astimezone(TZ)
    if observed > now or not args.first <= args.through <= completed_date(observed):
        parser.error('Use an ordered range of completed Shanghai sessions at the evidence cutoff')
    if args.close_deadline is not None and args.close_deadline.tzinfo is not None:
        parser.error('The close deadline is a local Beijing time')
    days = sessions_between(calendar_at(ROOT, observed).ranges, args.first, args.through)
    report = dict(schemaVersion=1, asOf=observed.isoformat(), days=[day_view(ROOT, day, observed) for day in days])
    if args.close_deadline is not None:
        report['closeReadiness'] = close_readiness(ROOT, days, observed, args.close_deadline)
    if args.service_journal is not None:
        entries = read_journal(args.service_journal)
        report['serviceAudit'] = [audit_service_journal(ROOT, view, observed, entries) for view in report['days']]
    print(json.dumps(report, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
