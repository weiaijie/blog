"""Check the four original ETFs against the December 10 historical release."""
import argparse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import re
import runpy
from urllib.parse import parse_qs, urlsplit

import dec10_market_data as previous
from audit_official_close import audit as official_forward_close
from collect_etf_expansion import ROOT, response_body, successful
from etf_expansion_close_notices import catalog_check
from etf_expansion_prices import quotes_for
from etf_research.admission import completed_date, load_incremental, sessions_between
from etf_research.exchange_calendar import calendar_at
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha, verify_bundle
from nov23_market_data import quote_extension
from technical_factors import admit_volume
from verify_etf_expansion_close import verify_close, verify_registration


DAY = date(2026, 12, 11)
SNAPS = ROOT / 'data/snapshots'
CLOSE = SNAPS / 'etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603'
CLOSE_SHA = '02434f694da922b5e76c3bd22b30a24ccda75f6e0e52f3ff32b8748c07315a09'
CONTROL = SNAPS / '20261211T100547Z-dec11-admission-controls'
CONTROL_SHA = '68ba4225b2050536ef70f3bdb6254ab71deaf4e6bba81467675ac74e812bf246'
DOMESTIC = '20261211T171001-0fafe10f-prices'
DOMESTIC_OFFICIAL = '20261211T171001-0fafe10f-official'
CODES = ('510300', '513500', '159920', '511010')
SOHU = {
    '510300': (CLOSE / 'primary', 'sohu_510300'),
    '513500': (CLOSE / 'retries', 'sohu_513500_20260614'),
    '159920': (CLOSE / 'primary', 'sohu_159920'),
    '511010': (SNAPS / DOMESTIC, 'sohu_511010'),
}


def approved_request(folder, name):
    meta, = [item for item in read(folder / 'requests.json') if item['name'] == name]
    body = response_body(folder, meta)
    transport = dict(meta, effective_url=meta.get('effective_url', meta.get('final_url')),
                     exit_code=meta.get('exit_code', meta.get('curl_exit')), error=meta.get('error'))
    when = instant(meta['requested_at_utc'])
    if not successful(transport) or completed_date(when) != DAY:
        raise ValueError('Unqualified December 11 response: ' + name)
    return folder / (name + '.body'), meta, body


def document_controls():
    verify_bundle(CONTROL)
    if sha(CONTROL / 'manifest.json') != CONTROL_SHA:
        raise ValueError('Control batch digest differs')
    _, catalog, body = approved_request(CONTROL, 'catalog_159920')
    control = catalog_check(catalog, body, '159920', date(2026, 10, 26), DAY)
    if [(row['date'], row['id']) for row in control['rows']] != [
        ('2026-11-02', '1225648399'), ('2026-10-27', '1225624605'),
    ]:
        raise ValueError('CNINFO positive control differs from reviewed announcements')
    events = {}
    for code, expected in (('513500', {'2022-03-29'}), ('159920', {'2018-06-22', '2018-06-26'})):
        _, row, body = approved_request(CONTROL, 'distribution_' + code)
        if row['url'] != f'https://fundf10.eastmoney.com/fhsp_{code}.html':
            raise ValueError('Wrong distribution cross-check URL')
        table = body.decode('utf-8').split('权益登记日')[-1].split('分红送配公告')[0]
        matched = set(re.findall(r'\d{4}-\d\d-\d\d', table))
        if matched != expected:
            raise ValueError('Distribution cross-check requires official follow-up: ' + code)
        events[code] = dict(dates=sorted(matched), sourceSha256=row['sha256'], url=row['url'])
    return dict(manifestSha256=CONTROL_SHA, cninfo=control, distributionCrossChecks=events)


def price_controls(old_bars, old_volume):
    official, sina, bars, results = {}, {}, {}, {}
    for code in CODES:
        folder, name = SOHU[code]
        sohu_path, sohu_meta, sohu_body = approved_request(folder, name)
        market = 'sz' if code == '159920' else 'sh'
        quotes_for(sohu_meta, sohu_body, 'sohu', code, market, DAY)
        start = parse_qs(urlsplit(sohu_meta['url']).query)['start'][0]
        sources = {}
        for provider in ('official', 'sina'):
            path, row, _ = approved_request(CLOSE / 'primary', provider + '_' + code)
            sources[f'{provider}_{code}'] = path, row
        sources['sohu_' + code] = sohu_path, sohu_meta
        added, official[code], sina[code], overlaps = quote_extension(
            code, old_bars[code], (DAY,), sources, anchor=previous.THROUGH, through=DAY,
            sohu_start=date.fromisoformat(start),
        )
        bars[code] = {previous.THROUGH: old_bars[code][previous.THROUGH], **added}
        today = added[DAY]
        results[code] = dict(unchangedOverlap=overlaps, ohlc=[str(x) for x in
                            (today.open, today.high, today.low, today.close)],
                            sourceSha256={provider: info['sha256'] for provider, (_, info) in sources.items()})
    counts, volume_checks = admit_volume((previous.THROUGH, DAY), bars, official, sina, symbols=CODES)
    for code, values in counts.items():
        if values[previous.THROUGH] != old_volume[code]:
            raise ValueError('Previous checked trade volume changed: ' + code)
        results[code].update(previousDayVolume=values[previous.THROUGH], volume=values[DAY])
    return bars, results, counts, volume_checks


def verify_opening_limits(register, day, announced_halts):
    scope = register['registrationChecks']
    if scope['registrationVersion'] != 2 or register['day'] != str(day):
        raise ValueError('Expected the same exchange day and a verified v2 register')
    intervals = register['coveredFundIntervals']
    stamp = day.strftime('%Y%m%d')
    for code in ('510300', '511010'):
        if intervals[code] != []:
            raise ValueError('Unexpected Shanghai execution restriction: ' + code)
    for code in ('513500', '513100'):
        targeted = scope['targetedFundChecks'][code]
        rows = intervals[code]
        if code not in announced_halts or targeted['state'] != 'rows_agree' or not rows or len(rows) != 1:
            raise ValueError('Opening halt lacks matching notice and registration: ' + code)
        row = rows[0]
        if (row['secCode'], row['startStopDate'], row['endStopDate'], row['startStopType'], row['stopTime']) != (
            code, stamp, stamp, 'LSTP', '915',
        ):
            raise ValueError('Opening halt registration duration or identity differs: ' + code)
    return sorted(announced_halts.intersection(CODES))


def checked_inputs(register_bundle=None):
    close = verify_close(ROOT, CLOSE, require_scheduled=True)
    if close['receiptManifestSha256'] != CLOSE_SHA:
        raise ValueError('Expected the published December 11 close')
    prior = previous.admitted()
    (base, _, old_bars, _), prior_audit, (old_volume, _) = prior
    calendar = calendar_at(ROOT, instant(close['readyAt']))
    start = previous.THROUGH + timedelta(days=1)
    if sessions_between(calendar.ranges, start, DAY) != (DAY,):
        raise ValueError('Historical admission calendar differs after the previous release')
    data, domestic = load_incremental(SNAPS, DOMESTIC)
    official = official_forward_close(DOMESTIC_OFFICIAL, DOMESTIC, DAY)
    prior_volume_by_code = {code: values[previous.THROUGH] for code, values in old_volume.items()}
    prior_volume_by_code.update({code: check['shares'] for code, check in prior_audit['offshoreVolumeChecks'].items()})
    bars, quotes, counts, volume_checks = price_controls(old_bars, prior_volume_by_code)
    if (data.sessions[-1] != DAY or data.dividends != tuple(
        event for event in base.dividends if event.record_date >= data.sessions[0]
    ) or any(data.bars[code][DAY] != bars[code][DAY] for code in data.bars)):
        raise ValueError('New two-fund forward prices or dividend ledger conflict')
    review = runpy.run_path(str(ROOT / 'reports/2026-12-11-expansion-close-official-notices/verify_notices.py'))
    notices = review['audit'](CLOSE)
    if notices['actualScheduledComparison']['requiresNewBodyReview']:
        raise ValueError('Changed announcement bodies still require review')
    if any(row['cashDividend'] is not None or row['split'] is not None for row in notices['notices']):
        raise ValueError('New cash or conversion event still requires review')
    announced = {row['code'] for row in notices['notices'] if row['announcedSecondaryOpeningHalt']}
    documents = document_controls()
    register, blocked = None, None
    if register_bundle is not None:
        register = verify_registration(ROOT, register_bundle, require_scheduled=True)
        if instant(register['readyAt']) > datetime.now(timezone.utc):
            raise ValueError('Registration was not ready at the time of this check')
        blocked = verify_opening_limits(register, DAY, announced)
    proof = dict(day=str(DAY), previousThrough=str(previous.THROUGH), calendarSha256=calendar.digest,
                close=close, previousEvidenceSeals=prior_audit['snapshotSeals'], quotes=quotes,
                domesticForwardCatalogCounts=domestic['official_catalog_counts'],
                domesticOfficialManifestSha256=official['source_manifest_sha256'],
                documentControls=documents, announcementOpeningHalts=sorted(announced),
                registration=register, replayOpeningBlocked=blocked,
                status='checked_for_separate_release' if register else 'awaiting_cross_utc_register',
                replayVersionPublished=False, researchAdmission=False,
                independentShenzhenRegister=None)
    return proof, prior, bars, counts, volume_checks


def audit(register_bundle=None):
    proof, *_ = checked_inputs(register_bundle)
    return proof


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--register', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    options = parser.parse_args()
    create(options.output, audit(options.register))
