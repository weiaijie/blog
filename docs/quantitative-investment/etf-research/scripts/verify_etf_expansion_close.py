"""Rebuild a sealed expansion close receipt from its dated original responses."""
import argparse
from datetime import date, timedelta
import json
from pathlib import Path

from collect_etf_expansion import (ROOT, close_jobs, close_result, fund_universe, quote_observation,
                                  sohu_retries, successful)
from etf_expansion_status import scheduled
from etf_research.admission import completed_date, sessions_between
from etf_research.exchange_calendar import calendar_at
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle


def records_for(folder, jobs, start, ready):
    if not jobs:
        if folder.exists():
            raise ValueError('Unexpected retry archive')
        return {}
    verify_bundle(folder)
    rows = read(folder / 'requests.json')
    if len(rows) != len(jobs):
        raise ValueError('Unexpected close request count')
    records = {}
    for request, captured in zip(jobs, rows, strict=True):
        if (any(captured.get(k) != v for k, v in request.items())
                or not start <= instant(captured['requested_at_utc']) <= ready):
            raise ValueError('Close request identity or availability differs')
        original = folder / (captured['name'] + '.body')
        if sha(original) != captured['sha256'] or original.stat().st_size != captured['bytes']:
            raise ValueError('Close response hash or size differs')
        records[captured['name']] = captured
    return records


def verify_close(root, bundle, require_scheduled=False):
    verify_bundle(bundle)
    started, result = (read(bundle / name) for name in ('started.json', 'result.json'))
    day = date.fromisoformat(started['day'])
    start, ready = instant(started['startedAt']), instant(result['readyAt'])
    scheduled_source = scheduled(started)
    if (started['phase'] != 'close' or result['phase'] != 'close' or result['day'] != str(day)
            or result['state'] != 'evidence_collected' or result['researchAdmission'] is not False
            or result['manual'] != (started.get('timerEvidence') is None)
            or (not scheduled_source and (require_scheduled or not result['manual']))
            or ready < start or day > completed_date(start)):
        raise ValueError('Invalid close capture scope or clock')
    calendar = calendar_at(root, start, pinned=started['calendarSha256'])
    if not sessions_between(calendar.ranges, day, day):
        raise ValueError('Close receipt dates differ from the verified calendar')
    prior = sessions_between(calendar.ranges, day - timedelta(days=14), day - timedelta(days=1))
    if not prior:
        raise ValueError('Previous trading session is unknown')
    window_start = prior[-1] + timedelta(days=1)
    funds = fund_universe(root)
    raw, retry = bundle/'primary', bundle/'retries'
    primary = records_for(raw, close_jobs(funds, day, window_start), start, ready)
    first_sohu = {fund['code']: quote_observation(raw, primary['sohu_'+fund['code']],
                                                 'sohu', fund['code'], day) for fund in funds}
    retries = records_for(retry, sohu_retries(day, window_start, first_sohu), start, ready)
    checks = close_result(funds, day, window_start, raw, retry, primary, retries, first_sohu)
    requests = [*primary.values(), *retries.values()]
    if (checks != result['checks'] or len(requests) != result['tryCount']
            or [row['name'] for row in requests if not successful(row)] != result['failedAttempts']):
        raise ValueError('Close checks do not reproduce from sealed original sources')
    return dict(day=str(day), scheduled=scheduled_source, readyAt=result['readyAt'], sourceRequests=len(requests),
                sourceRetries=len(retries), funds=len(checks),
                priceAgreement=sum(row['threeSourceOhlc'] for row in checks.values()),
                volumeAgreement=sum(row['volume']['status']=='confirmed' for row in checks.values()),
                verifiedCatalogs=sum(row['catalog']['status']=='complete' for row in checks.values()),
                completeFundCount=sum(row['marketEvidenceReady'] for row in checks.values()),
                receiptManifestSha256=sha(bundle/'manifest.json'), researchAdmission=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--require-scheduled', action='store_true')
    args = parser.parse_args()
    print(json.dumps(verify_close(args.root, args.bundle, args.require_scheduled), ensure_ascii=False, indent=2))

