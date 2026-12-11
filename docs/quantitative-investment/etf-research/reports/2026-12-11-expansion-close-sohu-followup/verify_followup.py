"""Reconcile supplemental Sohu quotes against the original 17:30 close."""
from argparse import ArgumentParser
from datetime import date
from pathlib import Path
import runpy

from collect_etf_expansion import ROOT, quote_observation, response_body, sohu, successful
from etf_expansion_prices import quotes_for
from etf_research.admission import completed_date
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha, verify_bundle
from verify_etf_expansion_close import verify_close


DAY = date(2026, 12, 11)
CODES = ('511010', '512100', '513180', '511160', '518880')
CONTROLS = ('510300', '511010')
CLOSE = 'etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603'
CLOSE_SHA = '02434f694da922b5e76c3bd22b30a24ccda75f6e0e52f3ff32b8748c07315a09'
BATCHES = {
    '20261211T094048Z-expansion-close-sohu-followup':
        'a7017b9046191d77082daa1fd8f4ed878fcf132c5be3c99c57a6a9bb6bf9aad6',
    '20261211T094124Z-expansion-close-sohu-followup':
        '0ac59295ae19109923aa88b7cf2da88959ebe7c93e99ffdaef705c24b5fd372b',
}


def recheck(code, row, body, origin, path, official, close_time):
    when = instant(row['requested_at_utc'])
    if completed_date(when) != DAY:
        raise ValueError('Request is outside the target close session')
    after_receipt = when > close_time
    if (origin == '补采') != after_receipt:
        raise ValueError('Supplemental capture is on the wrong side of the original receipt')
    record = dict(code=code, origin=origin, requestTime=when.isoformat(), url=row['url'],
                  httpStatus=row['status'], responseSha256=row['sha256'], source=path,
                  includesTargetDay=False, matchesOriginalOfficialAndSina=None)
    if successful(row):
        bars = quotes_for(row, body, 'sohu', code, 'sh', DAY)
        record.update(firstDate=str(min(bars)), lastDate=str(max(bars)))
        if DAY in bars:
            record.update(includesTargetDay=True, matchesOriginalOfficialAndSina=bars[DAY] == official)
    return record


def original_daily(root):
    receipt = read(root / 'reports/2026-12-11-forward-after-close/source-timing.json')
    source = next(op['sources']['511010']['sohu'] for op in receipt['operations'] if op.get('sources'))
    relative = source['body']['path']
    path = root / relative
    verify_bundle(path.parent)
    selected, = [row for row in read(path.parent / 'requests.json') if row['name'] == 'sohu_511010']
    attempt, = [row for row in selected['attempts'] if row['name'] == selected['selected_attempt']]
    url = sohu('511010', DAY.replace(month=1, day=1), DAY)['url']
    if (attempt['url'] != url or attempt['final_url'] != url or sha(path) != attempt['sha256']
            or sha(path) != source['body']['sha256'] or path.stat().st_size != attempt['bytes']):
        raise ValueError('Original daily Sohu evidence differs')
    return '511010', dict(attempt, effective_url=attempt['final_url'], exit_code=attempt['curl_exit'],
                          error=attempt.get('error')), path.read_bytes(), '原户日更', relative


def prior_archive(root):
    report = root / 'reports/2026-12-11-expansion-close-source-controls'
    archived = runpy.run_path(str(report / 'verify_close_controls.py'))['archived_records']
    batch, row, body = next(item for item in archived(report) if item[1]['name'] == 'sohu_518880_20260912')
    path = str((report / 'captures.zip').relative_to(root).as_posix()) + '#' + batch + '/' + row['name'] + '.body'
    return '518880', row, body, '早批隔离取证', path


def followup_batches(root):
    for name, expected in BATCHES.items():
        folder = root / 'data/snapshots' / name
        if sha(folder / 'manifest.json') != expected:
            raise ValueError('Supplemental snapshot seal differs')
        verify_bundle(folder)
        names = set()
        for row in read(folder / 'requests.json'):
            source, code, start = row['name'].split('_')
            begin = date.fromisoformat(start)
            expected_job = sohu(code, begin, DAY, row['name'])
            if (source != 'sohu' or code not in {*CODES[1:], *CONTROLS} or row['name'] in names
                    or any(row.get(key) != value for key, value in expected_job.items())):
                raise ValueError('Unexpected supplemental request identity')
            names.add(row['name'])
            relative = (folder / (row['name'] + '.body')).relative_to(root).as_posix()
            yield code, row, response_body(folder, row), '补采', relative


def audit(root):
    close = root / 'data/snapshots' / CLOSE
    ledger = verify_close(root, close, require_scheduled=True)
    if ledger['receiptManifestSha256'] != CLOSE_SHA:
        raise ValueError('Scheduled close receipt differs')
    close_time = instant(ledger['readyAt'])
    checks = read(close / 'result.json')['checks']
    if set(CODES) != {code for code, check in checks.items() if not check['threeSourceOhlc']}:
        raise ValueError('Scheduled gap population differs')
    primary = close / 'primary'
    records = {row['name']: row for row in read(primary / 'requests.json')}
    official = {}
    for code in (*CODES, '510300'):
        reference, sina = [
            quote_observation(primary, records[f'{source}_{code}'], source, code, DAY)[1]
            for source in ('official', 'sina')
        ]
        if reference is None or reference != sina:
            raise ValueError('Official and Sina prices do not agree')
        official[code] = reference
    attempts = {code: [] for code in official}
    for code, row, body, origin, path in [original_daily(root), prior_archive(root), *followup_batches(root)]:
        attempts[code].append(recheck(code, row, body, origin, path, official[code], close_time))
    funds = {}
    for code in CODES:
        available = [item for item in attempts[code] if item['includesTargetDay']]
        conflict = any(item['matchesOriginalOfficialAndSina'] is False for item in available)
        bar = official[code]
        funds[code] = dict(
            state='blocked_conflict' if conflict else 'matched' if available else 'missing_sohu',
            officialAndSinaOhlcCny=[str(x) for x in (bar.open, bar.high, bar.low, bar.close)],
            officialVolumeAndAmount=checks[code]['volume'], attempts=attempts[code])
    new = [item for values in attempts.values() for item in values if item['origin'] == '补采']
    return dict(day=str(DAY), scheduledClose=ledger, supplementalSeals=BATCHES,
                supplementalRequests=len(new), supplementalHttp503=sum(item['httpStatus'] == 503 for item in new),
                supplementalMatches=sum(item['matchesOriginalOfficialAndSina'] is True for item in new),
                crossReceiptMatches=sum(item['state'] == 'matched' for item in funds.values()),
                funds=funds, control510300=attempts['510300'], researchAdmission=False)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    create(args.output, audit(args.root))
