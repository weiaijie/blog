"""Admit eight sessions after November 27 from sealed retrospective captures."""
from datetime import date, datetime, timedelta
from functools import lru_cache
from urllib.parse import parse_qs, urlsplit

from audit_official_close import audit as domestic_close
from etf_research.admission import completed_date, load_incremental
from etf_research.data import verify_manifest
from etf_research.publication import read, sha, verify_bundle
from market_evidence import SNAPS
import nov23_market_data as extension
import nov27_market_data as previous
from recent_market_data import NOTICES
from technical_factors import admit_volume

THROUGH = date(2026, 12, 9)
START = previous.THROUGH + timedelta(days=1)
MARKET = '20261210T164222Z-backtest-through1209'
NOTICES_RETRY = '20261210T164410Z-notices-and-source-retry1209'
HANG_SENG_RETRY = '20261210T164738Z-sohu-159920-retries'
CATALOG = '20261210T165037Z-catalog-complete1209'
DAILY = (
    '20261130T171000-4eb67938',
    '20261201T171001-a545325d',
    '20261202T171001-f55b608f',
    '20261203T171001-f9b9e152',
    '20261204T171001-25a961c9',
    '20261207T171001-2e271bd9',
    '20261208T171001-df281ad4',
    '20261209T171001-8d8457e7',
)
DOMESTIC = DAILY[-1] + '-prices'
OFFICIAL = DAILY[-1] + '-official'
SEALS = {
    MARKET: '5a25ebfc3cd8ce9fe2976d0324494b238b2e0eec3c87212bf89f5009593530bc',
    NOTICES_RETRY: '209026e051563117095f8c0502083e92c539154594d320a7c4ea478fa3be16b2',
    HANG_SENG_RETRY: '339e85f4b28ca51255b5ed6cff381b9650ce9dd53521f224bd210c4c601087b7',
    CATALOG: 'dd2edb608cd78e8d8dbd1a37a02dcfd7d080e2477f41189f989f04dcb3ac0cf0',
    DOMESTIC: '312cd8b7e835f6cc115ee2d1a20829c0e0cd416545600202872d60afd87202be',
    OFFICIAL: 'be4e2e6fbea161f50f1c73252ea65aeae838625a49b8d50e26b3845b34c21ec0',
}
SOHU_STARTS = {'159920': date(2026, 1, 1)}
REPLACEMENTS = {
    'sohu_511010': (NOTICES_RETRY, 'sohu_511010'),
    'sohu_159920': (HANG_SENG_RETRY, 'sohu_159920_20260101'),
}


def checked_batches(seals, through, external_bundles):
    batches = {}
    for name, seal in seals.items():
        folder = SNAPS / name
        if sha(folder / 'manifest.json') != seal:
            raise ValueError('Market snapshot seal changed: ' + name)
        manifest = verify_manifest(folder)
        if name in external_bundles:
            continue
        records = {}
        for meta in read(folder / 'requests.json'):
            key = meta['name']
            filename = key + '.body'
            path = folder / filename
            captured = datetime.fromisoformat(meta['requested_at_utc'])
            if (key in records or meta['sha256'] != manifest[filename]
                    or meta['bytes'] != path.stat().st_size or completed_date(captured) < through):
                raise ValueError('Invalid market response identity: ' + key)
            records[key] = (path, meta)
        batches[name] = records

    return batches


def select_responses(batches, market, reattachments, replacements):
    chosen = dict(batches[market])
    chosen.update(reattachments)
    for key, (batch, name) in replacements.items():
        if batches[market][key][1]['status'] != 503:
            raise ValueError('Archived transport failure changed: ' + key)
        chosen[key] = batches[batch][name]

    for key, (path, meta) in chosen.items():
        if (meta['status'] != 200 or meta['effective_url'] != meta['url']
                or meta['exit_code'] or meta['error'] or not meta['bytes']):
            raise ValueError('Unqualified market source: ' + key)
        # The archived capture schema and the original register validator use different keys.
        chosen[key] = path, dict(meta, final_url=meta['effective_url'])
    failures = [
        dict(snapshot=batch, name=key, status=meta['status'], sha256=meta['sha256'])
        for batch, records in batches.items() for key, (_, meta) in records.items()
        if meta['status'] != 200
    ]
    selected = {
        key: dict(snapshot=path.parent.name, name=meta['name'], url=meta['url'],
                  capturedAtUtc=meta['requested_at_utc'], sha256=meta['sha256'])
        for key, (path, meta) in chosen.items()
    }
    return chosen, selected, failures


def response_records():
    batches = checked_batches(SEALS, THROUGH, (DOMESTIC, OFFICIAL))
    attachments = dict(batches[CATALOG])
    attachments.update({key: record for key, record in batches[NOTICES_RETRY].items()
                        if key.startswith('notice_513500_') or key == 'szse_suspensions'})
    return select_responses(batches, MARKET, attachments, REPLACEMENTS)


def check_scopes(records, start=START, through=THROUGH):
    for key, code in [('register_all', ''), ('register_513500', '513500')]:
        url = urlsplit(records[key][1]['url'])
        query = parse_qs(url.query, keep_blank_values=True)
        if (query.get('startDate') != ['20261102']
                or query.get('endDate') != [through.strftime('%Y%m%d')]
                or query.get('secCode') != [code]):
            raise ValueError('Wrong register interval: ' + key)

    for code in ('510300', '511010', '513500'):
        path, meta = records['catalog_' + code]
        url = urlsplit(meta['url'])
        query = parse_qs(url.query)
        if (url.scheme != 'https' or url.netloc != 'query.sse.com.cn'
                or url.path != '/commonQuery.do'
                or query.get('sqlId') != ['COMMON_PL_JJXX_JJGG_NEW_L']
                or query.get('SECURITY_CODE') != [code]
                or query.get('START_DATE') != [str(start)] or query.get('END_DATE') != [str(through)]):
            raise ValueError('Wrong catalog scope: ' + code)
        catalog = read(path)
        if catalog['actionErrors'] or catalog['fieldErrors']:
            raise ValueError('Official catalog API error: ' + code)
        if code != '513500':
            page = catalog['pageHelp']
            if (catalog['result'] != [] or page['data'] != []
                    or (page['pageNo'], page['pageCount'], page['total']) != (1, 0, 0)):
                raise ValueError('Domestic catalog requires full-text review: ' + code)

    control_path, control = records['cninfo_control']
    query = records['cninfo_159920'][1]
    result = read(control_path)
    verify_manifest(SNAPS / NOTICES)
    prior = read(SNAPS / NOTICES / 'cninfo_159920.body')

    def identities(payload):
        return {(row['secCode'], row['orgId'], row['announcementId'], row['adjunctUrl'])
                for row in payload['announcements']}

    if (control['url'] != query['url']
            or control['post'] != query['post'].replace(str(start) + '~', '2026-10-26~')
            or result['hasMore'] or result['totalAnnouncement'] != 2
            or len(result['announcements']) != 2 or identities(result) != identities(prior)):
        raise ValueError('CNINFO positive control changed')


def daily_close_checks(sessions, bars):
    if len(sessions) != len(DAILY):
        raise ValueError('Missing daily domestic publication')
    checks = []
    for day, run in zip(sessions, DAILY, strict=True):
        folder = SNAPS.parent.parent / 'reports' / 'daily' / run
        verify_bundle(folder)
        price_name, official_name = run + '-prices', run + '-official'
        data, admission = load_incremental(SNAPS, price_name)
        close = domestic_close(official_name, price_name, day)
        pointer = read(folder / 'ready.json')['pointer']
        checkpoint = read(folder / 'forward_checkpoint.json')
        if (data.sessions[-1] != day or read(folder / 'admission.json') != admission
                or read(folder / 'official_close.json') != close
                or pointer['as_of'] != str(day) or checkpoint['as_of'] != str(day)
                or checkpoint['checkpoint_sha256'] != pointer['checkpoint_sha256']
                or len(checkpoint['portfolios']) != 18 or checkpoint['real_money']
                or any(data.bars[code][day] != bars[code][day] for code in data.bars)):
            raise ValueError('Daily publication differs from research evidence: ' + str(day))
        checks.append(dict(date=str(day), run=run, bundleManifestSha256=sha(folder / 'manifest.json'),
                           officialCloseSha256=close['source_manifest_sha256'],
                           forwardCheckpointSha256=pointer['checkpoint_sha256']))
    return checks


@lru_cache(maxsize=1)
def admitted():
    records, selected, failures = response_records()
    check_scopes(records)
    result, audit, volume = extension.extend(
        previous, THROUGH, records, DOMESTIC, OFFICIAL, SEALS, sohu_starts=SOHU_STARTS,
    )
    _, calendar, bars, _ = result
    _, _, old_bars, _ = previous.admitted()[0]
    sessions = tuple(day for day in calendar if day > previous.THROUGH)
    official, sina = {}, {}
    for code in ('513500', '159920'):
        _, official[code], sina[code], _ = extension.quote_extension(
            code, old_bars[code], sessions, records, anchor=previous.THROUGH, through=THROUGH,
            **({'sohu_start': SOHU_STARTS[code]} if code in SOHU_STARTS else {}),
        )
    shares, checks = admit_volume(sessions, bars, official, sina, symbols=tuple(official))
    audit['offshoreVolumeChecks'] = {
        code: dict(check, dailyShares={str(day): shares[code][day] for day in sessions})
        for code, check in checks.items()
    }
    audit['domesticDailyChecks'] = daily_close_checks(sessions, bars)
    audit['sources'] = selected
    audit['failedResponses'] = failures
    audit['registerCapturedAtUtc'] = {
        key: records[key][1]['requested_at_utc'] for key in ('register_all', 'register_513500')
    }
    audit['noticesReviewed'] = len(audit['notices'])
    audit['distinctNoticePdfs'] = len({row['sha256'] for row in audit['notices']})
    return result, audit, volume
