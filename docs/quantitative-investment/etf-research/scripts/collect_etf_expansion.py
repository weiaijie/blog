"""Collect dated ETF expansion evidence without updating accounts or research versions."""
import argparse
from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
from shutil import copyfileobj
import sys
from urllib.parse import urlencode
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from capture_market_sources import capture
from etf_expansion_close_notices import catalog_check
from audit_suspensions import validate as validate_register
from etf_expansion_capture_fragments import write_fragment
from etf_research.admission import completed_date, parse_prices, sessions_between
from etf_research.data import RawBar
from etf_research.exchange_calendar import calendar_at
from etf_research.forward_timer import capture_service_clock, confirmed_service_activation
from etf_research.official_history import parse_dayk
from etf_research.policy_events import TZ
from etf_research.publication import atomic, create, lock, read, seal, sha, verify_bundle

TIMER = 'etf-research-expansion.timer'
SERVICE = 'etf-research-expansion.service'
SLOTS = {'close': time(17, 30), 'register': time(8, 15)}
CATALOG = 'https://query.sse.com.cn/commonQuery.do'
REGISTER = 'https://query.sse.com.cn/sseQuery/commonSoaQuery.do'
SSE = 'https://www.sse.com.cn/'
PAGE = {'pageHelp.pageSize': 1000, 'pageHelp.pageNo': 1, 'pageHelp.beginPage': 1,
        'pageHelp.endPage': 1, 'pageHelp.cacheSize': 1}
REGISTRATION_VERSION = 2
REGISTER_TARGETS = {1: ('513500',), 2: ('513500', '513100')}
CLOSE_PLAN_VERSION = 2
EXTRA_RETRY_STAGE = 'additional-sohu-capture'


def clock():
    return datetime.now(timezone.utc)


def fund_universe(root):
    config = read(root / 'config/etf_expansion.json')
    rows = config['benchmarkFunds'] + config['candidates']
    codes = [fund['code'] for fund in rows]
    if (config['mode'] != 'research_only' or not 12 <= len(codes) <= 16
            or len(set(codes)) != len(codes)
            or any(not re.fullmatch('[0-9]{6}', fund['code']) or fund['exchange'] not in ('sh', 'sz')
                   for fund in rows)):
        raise ValueError('Invalid ETF expansion universe')
    return rows


def request(name, url, referer=None, **fields):
    return dict(name=name, url=url, referer=referer or url, **fields)


def close_jobs(rows, day, notice_start):
    jobs = []
    for fund in rows:
        code, market = fund['code'], fund['exchange']
        jobs.extend([
            request('official_' + code,
                    f'https://yunhq.sse.com.cn:32042/v1/{market}1/dayk/{code}?begin=0&end=-1&period=day', SSE),
            request('sina_' + code, 'https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_data=/'
                    f'CN_MarketDataService.getKLineData?symbol={market}{code}&scale=240&ma=no&datalen=1970'),
            sohu(code, notice_start - timedelta(days=28), day),
        ])
        if market == 'sh':
            query = urlencode({'sqlId': 'COMMON_PL_JJXX_JJGG_NEW_L', 'isPagination': 'true', **PAGE,
                               'SECURITY_CODE': code, 'TITLE': '', 'START_DATE': notice_start, 'END_DATE': day})
            jobs.append(request('catalog_' + code, CATALOG + '?' + query, SSE))
        elif code == '159920':
            post = urlencode({'pageNum': 1, 'pageSize': 30, 'column': 'fund', 'tabName': 'fulltext',
                              'stock': '159920,jjjl0000031', 'seDate': f'{notice_start}~{day}',
                              'sortName': 'time', 'sortType': 'desc', 'isHLtitle': 'false'})
            jobs.append(request('catalog_' + code, 'https://www.cninfo.com.cn/new/hisAnnouncement/query',
                                'https://www.cninfo.com.cn/', post=post))
    return jobs


def sohu(code, start, day, name=None):
    return request(name or 'sohu_' + code, f'https://q.stock.sohu.com/hisHq?code=cn_{code}'
                   f'&start={start:%Y%m%d}&end={day:%Y%m%d}&stat=1&order=D&period=d&rt=json')


def register_jobs(day, from_day, version=REGISTRATION_VERSION):
    jobs = []
    for code in ('', *REGISTER_TARGETS[version]):
        params = {'isPagination': 'true', 'sqlId': 'SSE_PL_JYTS_TFPXX_JJ', 'secCode': code,
                  'stopReason': '', 'order': 'startStopDate|desc,secCode|asc',
                  'startDate': f'{from_day:%Y%m%d}', 'endDate': f'{day:%Y%m%d}', **PAGE}
        jobs.append(request('register_' + (code or 'all'), REGISTER + '?' + urlencode(params), SSE))
    return jobs


def successful(row):
    return (row['status'] == 200 and row['exit_code'] == 0 and not row['error']
            and row['url'] == row['effective_url'] and row['bytes'] > 0)


def response_body(folder, row):
    body = (folder / (row['name'] + '.body')).read_bytes()
    if len(body) != row['bytes'] or sha256(body).hexdigest() != row['sha256']:
        raise ValueError('Captured response identity differs')
    return body


def registration_intersects(row, stamp):
    return row['startStopDate'] <= stamp and (not row['endStopDate'] or stamp <= row['endStopDate'])


def registration_checks(folder, records, version, day):
    selected = {name: validate_register(dict(row, final_url=row['effective_url']),
                                       response_body(folder, row))[0] for name, row in records.items()}
    all_rows = selected['register_all']
    checks = dict(allRecords=len(all_rows), spRecords=len(selected['register_513500']))
    if version == 1:
        if [row for row in all_rows if row['secCode'] == '513500'] != selected['register_513500']:
            raise ValueError('Full and targeted register disagree')
        return checks, all_rows

    def encoded(rows):
        return sorted(json.dumps(row, sort_keys=True) for row in rows)

    stamp = day.strftime('%Y%m%d')
    targeted = {}
    for code in REGISTER_TARGETS[version]:
        full = [row for row in all_rows if row['secCode'] == code]
        direct = selected['register_' + code]
        # The endpoint orders by date and code. Equal keys can appear in either order.
        agrees = encoded(full) == encoded(direct)
        state = ('rows_agree' if direct else 'empty_agreement') if agrees else 'conflict'
        targeted[code] = dict(state=state, fullRows=len(full), targetedRows=len(direct),
                              fullRowsOnDay=sum(registration_intersects(row, stamp) for row in full),
                              targetedRowsOnDay=sum(registration_intersects(row, stamp) for row in direct))
    checks.update(registrationVersion=version, targetedFundChecks=targeted,
                  sseRegisterScope='shanghai_funds', szseRegisterState='unknown',
                  absenceProvesNoSuspensions=False)
    return checks, all_rows


def registration_scope(checks):
    if 'registrationVersion' in checks:
        return checks
    count = checks['spRecords']
    state = 'rows_agree' if count else 'empty_agreement'
    return dict(checks, registrationVersion=1,
                targetedFundChecks={'513500': dict(state=state, fullRows=count, targetedRows=count)},
                sseRegisterScope='shanghai_funds', szseRegisterState='unknown',
                absenceProvesNoSuspensions=False)


def quote_observation(folder, row, kind, code, day):
    observation = dict(name=row['name'], requestedAt=row['requested_at_utc'],
                       httpStatus=row['status'], state='transport_failed', latestDay=None)
    if not successful(row):
        return observation, None, None
    try:
        body = response_body(folder, row)
        if kind == 'official':
            bars = {date_: RawBar(date_, **values)
                    for date_, values in parse_dayk(body.decode('utf-8'), code).items() if date_ <= day}
        else:
            if kind == 'sohu':
                payload = json.loads(body.decode('gb18030'))
                if len(payload) != 1 or payload[0]['code'] != 'cn_' + code:
                    raise ValueError('Unexpected Sohu code')
            bars = parse_prices(body, kind, day)
        observation['latestDay'] = str(max(bars)) if bars else None
        if day not in bars:
            observation['state'] = 'missing_target_day'
            return observation, None, None
        observation['state'] = 'present'
        return observation, bars[day], body
    except (OSError, ValueError, KeyError, TypeError, IndexError, ArithmeticError) as error:
        observation.update(state='invalid_response', reason=str(error))
        return observation, None, None


def volume_result(code, day, sources, raw_quotes):
    official, sina = sources.get('official'), sources.get('sina')
    if official is None or sina is None:
        return dict(status='unknown', reason='Missing official or Sina target-day price')
    if official != sina:
        return dict(status='blocked', reason='Official and Sina target-day prices differ')
    from technical_factors import admit_volume

    try:
        official_series = json.loads(raw_quotes['official'], parse_float=Decimal)
        text = raw_quotes['sina'].decode('utf-8')
        sina_series = json.loads(text[text.index('([') + 1:text.rindex(')')])
        volumes, _ = admit_volume((day,), {code:{day:official}}, {code:official_series}, {code:sina_series},
                                  symbols=(code,))
        stamp = int(day.strftime('%Y%m%d'))
        amount = next(row[6] for row in official_series['kline'] if row[0] == stamp)
        return dict(status='confirmed', shares=volumes[code][day], tradedAmountCny=str(amount))
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError) as error:
        return dict(status='blocked', reason=str(error))


def sohu_retries(day, window_start, observations):
    last_month = window_start.replace(day=1) - timedelta(days=1)
    starts = (day, last_month.replace(day=1), day - timedelta(days=90), day - timedelta(days=180))
    return [sohu(code, start, day, f'sohu_{code}_{start:%Y%m%d}')
            for code, (observation, _, _) in observations.items() if observation['state'] != 'present'
            for start in dict.fromkeys(starts) if start != window_start - timedelta(days=28)]


def additional_sohu_retries(day, window_start, observations, retries, folder):
    previous_year = day.year - 3
    starts = {
        '511010': day.replace(month=1, day=1),
        '512100': day - timedelta(days=88),
        '513180': day.replace(day=1) - timedelta(days=1),
        '511160': day.replace(year=previous_year, day=min(day.day, monthrange(previous_year, day.month)[1])),
    }
    resolved = set()
    for name, row in retries.items():
        _, code, _ = name.split('_')
        if code in starts and quote_observation(folder, row, 'sohu', code, day)[0]['state'] == 'present':
            resolved.add(code)
    jobs = []
    primary_start = window_start - timedelta(days=28)
    for code, (observed, _, _) in observations.items():
        if code not in starts or code in resolved or observed['state'] == 'present':
            continue
        start = starts[code]
        name = f'sohu_{code}_{start:%Y%m%d}'
        if start != primary_start and name not in retries:
            jobs.append(sohu(code, start, day, name))
    return jobs


def capture_additional_sohu(retried, jobs, retries):
    # Stage the extra wave separately so a technical failure keeps both waves' raw evidence.
    staging = retried.parent / EXTRA_RETRY_STAGE
    capture(jobs, staging)
    verify_bundle(staging)
    verify_bundle(retried)
    extra_rows = read(staging / 'requests.json')
    for row in extra_rows:
        body = row['name'] + '.body'
        with (staging / body).open('rb') as source, (retried / body).open('xb') as target:
            copyfileobj(source, target)
    atomic(retried / 'requests.json', [*retries.values(), *extra_rows])
    atomic(retried / 'manifest.json', {
        path.name: sha(path) for path in sorted(retried.iterdir()) if path.name != 'manifest.json'
    })
    verify_bundle(retried)
    for path in staging.iterdir():
        path.unlink()
    staging.rmdir()
    return {row['name']: row for row in extra_rows}


def close_result(rows, day, window_start, raw, retry, primary, retries, primary_sohu):
    checks = {}
    for fund in rows:
        code = fund['code']
        sources, raw_quotes, errors, quote_checks = {}, {}, [], {}
        for kind in ('official', 'sina', 'sohu'):
            name = kind + '_' + code
            if kind == 'sohu':
                observations = [primary_sohu[code]]
                observations.extend(quote_observation(retry, value, kind, code, day)
                                    for key, value in retries.items() if key.startswith(name + '_'))
            else:
                observations = [quote_observation(raw, primary[name], kind, code, day)]
            quote_checks[kind] = [observation for observation, _, _ in observations]
            versions = {bar: body for _, bar, body in observations if bar is not None}
            if len(versions) == 1:
                sources[kind], raw_quotes[kind] = next(iter(versions.items()))
            elif versions:
                errors.append(kind + ': conflicting retry responses')
            else:
                errors.append(kind + ': missing completed quote')
        equal = len(sources) == 3 and len(set(sources.values())) == 1
        if len(sources) == 3 and not equal:
            errors.append('Cross-source OHLC conflict')
        catalog = primary.get('catalog_' + code)
        catalog_transport = bool(catalog and successful(catalog))
        catalog_proof = dict(status='unknown')
        if catalog_transport:
            try:
                catalog_proof = catalog_check(catalog, response_body(raw, catalog), code, window_start, day)
            except (OSError, ValueError) as error:
                catalog_proof = dict(status='blocked', reason=str(error))
                errors.append('catalog: unqualified content')
        else:
            errors.append('catalog: transport unavailable')
        volume = volume_result(code, day, sources, raw_quotes)
        market_ready = equal and volume['status'] == 'confirmed' and catalog_proof['status'] == 'complete'
        checks[code] = dict(threeSourceOhlc=equal, receivedSources=list(sources), issues=errors,
                            quoteChecks=quote_checks, volume=volume, catalogTransport=catalog_transport,
                            catalog=catalog_proof, marketEvidenceReady=market_ready)
    return checks

def scheduled_phase(environ, observed):
    invocation = environ.get('INVOCATION_ID')
    if environ.get('TRIGGER_UNIT') != TIMER or not invocation:
        raise ValueError('Scheduled run requires the expansion timer and its invocation ID')
    evidence = capture_service_clock(TIMER, SERVICE, invocation)
    started = clock()
    trigger = confirmed_service_activation(evidence, invocation, started.isoformat(),
                                           timer=TIMER, service=SERVICE)
    if trigger is None:
        raise ValueError('Unable to confirm this systemd invocation')
    local = trigger.astimezone(TZ)
    for name, slot in SLOTS.items():
        nominal = datetime.combine(local.date(), slot, TZ)
        if nominal <= local < nominal + timedelta(minutes=1) and observed <= started:
            return name, local.date() - timedelta(days=name == 'register'), evidence
    raise ValueError('Invocation was outside its scheduled minute')


def collect(root, out, day, phase, timer_evidence=None):
    observed = clock()
    calendar = calendar_at(root, observed)
    if day > completed_date(observed):
        raise ValueError('Target is not yet a completed Shanghai session')
    if phase == 'register' and day >= observed.date():
        raise ValueError('Register query must cross the target UTC date')
    if not sessions_between(calendar.ranges, day, day):
        return dict(day=str(day), phase=phase, state='exchange_closed')
    rows = fund_universe(root)
    prior = sessions_between(calendar.ranges, day - timedelta(days=14), day - timedelta(days=1))
    if not prior:
        raise ValueError('No previous domestic exchange session established')
    window_start = prior[-1] + timedelta(days=1)

    out.mkdir(parents=True, exist_ok=False)
    started = dict(day=str(day), phase=phase, startedAt=observed.isoformat(),
                   calendarSha256=calendar.digest, timerEvidence=timer_evidence)
    if phase == 'close':
        started['closePlanVersion'] = CLOSE_PLAN_VERSION
    create(out / 'started.json', started)
    try:
        result = collect_responses(out, rows, day, phase, prior[0], window_start, timer_evidence is None)
    except (OSError, ValueError, KeyError, TypeError) as failure:
        create(out / 'failure.json', dict(failedAt=clock().isoformat(), errorType=type(failure).__name__,
                                          reason=str(failure), researchAdmission=False))
        seal(out)
        raise
    create(out / 'result.json', result)
    seal(out)
    verify_bundle(out)
    return result


def collect_responses(out, rows, day, phase, first_day, window_start, manual):
    raw, retried = out / 'primary', out / 'retries'
    jobs = close_jobs(rows, day, window_start) if phase == 'close' else register_jobs(day, first_day)
    capture(jobs, raw)
    witnessed_attempt = (out / 'started.json').is_file()
    if witnessed_attempt:
        write_fragment(out, 'primary', clock=clock)
    primary = {row['name']: row for row in read(raw / 'requests.json')}
    retries = {}
    details = {}
    if phase == 'close':
        primary_sohu = {fund['code']: quote_observation(raw, primary['sohu_' + fund['code']],
                                                      'sohu', fund['code'], day) for fund in rows}
        fallback = sohu_retries(day, window_start, primary_sohu)
        if fallback:
            capture(fallback, retried)
            retries = {row['name']: row for row in read(retried / 'requests.json')}
        more = additional_sohu_retries(day, window_start, primary_sohu, retries, retried)
        if more:
            retries.update(capture_additional_sohu(retried, more, retries))
        if retries and witnessed_attempt:
            write_fragment(out, 'retries', clock=clock)
        checks = close_result(rows, day, window_start, raw, retried, primary, retries, primary_sohu)
        details.update(closePlanVersion=CLOSE_PLAN_VERSION, additionalSohuRequests=[job['name'] for job in more])
    else:
        checks, _ = registration_checks(raw, primary, REGISTRATION_VERSION, day)
    return dict(day=str(day), phase=phase, state='evidence_collected', checks=checks,
                readyAt=clock().isoformat(), manual=manual, tryCount=len(primary) + len(retries),
                failedAttempts=[row['name'] for row in [*primary.values(), *retries.values()] if not successful(row)],
                researchAdmission=False, **details)


def publish_ready_reviews(root):
    from etf_expansion_review import seal_ready_reviews

    for review in seal_ready_reviews(root, clock()):
        print(json.dumps(dict(state='review_sealed', **review), ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--day', type=date.fromisoformat)
    parser.add_argument('--phase', choices=SLOTS)
    args = parser.parse_args()
    if bool(args.day) != bool(args.phase):
        parser.error('Manual recovery needs both --day and --phase')
    if args.day:
        phase, day, evidence = args.phase, args.day, None
    else:
        phase, day, evidence = scheduled_phase(os.environ, clock())
    (ROOT / '.runtime').mkdir(exist_ok=True)
    suffix = clock().strftime('%Y%m%dT%H%M%SZ') + '-' + uuid4().hex[:8]
    out = ROOT / 'data' / 'snapshots' / f'etf-expansion-{day}-{phase}-{suffix}'
    with lock(ROOT / '.runtime' / 'expansion.lock'):
        try:
            result = collect(ROOT, out, day, phase, evidence)
        except Exception:
            # A sealed failure or an expired registration window can make a review ready.
            if evidence is not None:
                try:
                    publish_ready_reviews(ROOT)
                except Exception:
                    logging.getLogger(__name__).exception('ETF review failed after scheduled collection failed')
            raise
        print(json.dumps(result, ensure_ascii=False))
        if evidence is not None:
            publish_ready_reviews(ROOT)


if __name__ == '__main__':
    main()
