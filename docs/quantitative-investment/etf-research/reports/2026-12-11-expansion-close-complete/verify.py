"""Reconcile the last missing Sohu quote against the sealed expansion close."""
from argparse import ArgumentParser
from pathlib import Path
import runpy

from collect_etf_expansion import ROOT, quote_observation, request, response_body, sohu
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha, verify_bundle


CODE = '513180'
REPORT = 'reports/2026-12-11-expansion-close-sohu-followup'
PRIOR_SHA = 'f793fea4a150784906f642d68a27a3784855def932fd52f7de11fe807c32e814'
SOURCE = 'data/snapshots/20261211T102506Z-sohu-513180-source-diagnostic'
SOURCE_SHA = 'e9bbd31f532cb5371d23db93244a62495db175aeba5449f547f4ab77ab6549d4'


def audit(root):
    earlier = root / REPORT
    if sha(earlier / 'followup.json') != PRIOR_SHA:
        raise ValueError('Earlier cross-receipt reconciliation differs')
    verifier = runpy.run_path(str(earlier / 'verify_followup.py'))
    result = verifier['audit'](root)
    if result != read(earlier / 'followup.json') or result['funds'][CODE]['state'] != 'missing_sohu':
        raise ValueError('Earlier quote gap does not reproduce')

    day = verifier['DAY']
    close = root / 'data/snapshots' / verifier['CLOSE'] / 'primary'
    rows = {row['name']: row for row in read(close / 'requests.json')}
    official, sina = [
        quote_observation(close, rows[provider+'_'+CODE], provider, CODE, day)[1]
        for provider in ('official', 'sina')
    ]
    if official is None or official != sina:
        raise ValueError('Scheduled official and Sina quotes differ')

    source = root / SOURCE
    if sha(source / 'manifest.json') != SOURCE_SHA:
        raise ValueError('Late source reconciliation digest differs')
    verify_bundle(source)
    jobs = [
        request('sohu_fund_513180_overview', 'https://q.stock.sohu.com/cn/513180/index.shtml'),
        request('sohu_fund_513180_daily', 'https://q.stock.sohu.com/cn/513180/lshq.shtml'),
        request('sohu_fund_513130_daily_control', 'https://q.stock.sohu.com/cn/513130/lshq.shtml'),
        sohu(CODE, day.replace(month=6, day=15), day, 'sohu_513180_20260615'),
        sohu(CODE, day.replace(month=11, day=30), day, 'sohu_513180_20261130'),
    ]
    raw = read(source / 'requests.json')
    for row, job in zip(raw, jobs, strict=True):
        if any(row[key] != value for key, value in job.items()):
            raise ValueError('Late source query identity differs')
    close_time = instant(result['scheduledClose']['readyAt'])
    requotes = []
    for row in raw[3:]:
        relative = SOURCE + '/' + row['name'] + '.body'
        requotes.append(verifier['recheck'](CODE, row, response_body(source, row), '补采',
                                          relative, official, close_time))
    if ([item['httpStatus'] for item in requotes] != [503, 200]
            or requotes[1]['matchesOriginalOfficialAndSina'] is not True):
        raise ValueError('The last missing third-source quote did not match the original close')
    result['funds'][CODE]['attempts'].extend(requotes)
    result['funds'][CODE]['state'] = 'matched'
    result['supplementalSeals'][source.name] = SOURCE_SHA
    result['supplementalRequests'] += len(requotes)
    result['supplementalHttp503'] += 1
    result['supplementalMatches'] += 1
    result['crossReceiptMatches'] = sum(row['state']=='matched' for row in result['funds'].values())
    result['earlierReconciliationSha256'] = PRIOR_SHA
    result['additionalDiagnostics'] = [
        dict(url=row['url'], requestTime=row['requested_at_utc'], httpStatus=row['status'],
             responseSha256=row['sha256'], source=SOURCE+'/'+row['name']+'.body')
        for row in raw[:3]
    ]
    return result


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    options = parser.parse_args()
    create(options.output, audit(ROOT))
