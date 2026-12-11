"""Point-in-time evidence and published admission for a single expansion session."""
from hashlib import sha256
import json

from etf_expansion_release import published_admission
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import read, sha


PRICE_CLOSE = 'etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603'
PRICE_REPORTS = (
    (instant('2026-12-11T18:26:34+08:00'),
     'reports/2026-12-11-expansion-close-complete/complete.json',
     '42ca5950c30cc7c2d8c348495212ea04ea0cdacd70bc9264b22a69e6ccf5a8b2', 'e8d52b7bf6c730fa9f61c83f89774b9823496eee'),
    (instant('2026-12-11T17:47:00+08:00'),
     'reports/2026-12-11-expansion-close-sohu-followup/followup.json',
     'f793fea4a150784906f642d68a27a3784855def932fd52f7de11fe807c32e814', 'c21ea7a4609739cd9672a5543b9cba8e3f0fae10'),
)
NOTICE_REVIEW = 'reports/2026-12-11-expansion-close-official-notices/scheduled-close-comparison.json'
NOTICE_SHA = 'd1a2b54e1aaacde8620d25224b355d479a9ee97f8b2fae22c509294cf7d2a680'
NOTICE_AVAILABLE = instant('2026-12-11T17:38:17+08:00')
DAILY_EVIDENCE = 'config/etf_expansion_day_evidence.json'
REPORT_GITHUB = 'https://github.com/weiaijie/blog/blob/{ref}/docs/quantitative-investment/etf-research/'


def checked_json(root, path, expected):
    blob = safe_path(root, path).read_bytes()
    if sha256(blob).hexdigest() != expected:
        raise ValueError('ETF daily evidence digest differs: ' + path)
    return json.loads(blob)


def registered_report(root, day, close, observed, kind):
    registry = safe_path(root, DAILY_EVIDENCE)
    if not registry.is_file():
        return None
    document = read(registry)
    if document['schemaVersion'] != 1:
        raise ValueError('Unknown ETF daily evidence registry version')
    selected = None
    finished = instant(close['finishedAt'])
    for entry in document['days'].get(day, {}).get(kind, ()):
        verified_at = instant(entry['verifiedAt'])
        if verified_at < finished or (selected and verified_at <= selected[0]):
            raise ValueError('ETF daily evidence is out of verification order')
        if verified_at > observed:
            break
        if entry['closeReceipt'] != close['id'] or entry['closeManifestSha256'] != close['manifestSha256']:
            raise ValueError('ETF daily evidence references a different scheduled close')
        path, digest = entry['report'], entry['sha256']
        if not path.startswith('reports/') or not path.endswith('.json'):
            raise ValueError('ETF daily evidence must be an archived report')
        selected = verified_at, path, digest, 'redesign-pc'
    return selected


def price_record(root, day, close, observed):
    if close is None:
        return None
    record = registered_report(root, day, close, observed, 'price')
    if record is None and close['id'] == PRICE_CLOSE:
        record = next((item for item in PRICE_REPORTS if item[0] <= observed), None)
    return record


def notice_record(root, day, close, observed):
    if close is None:
        return None
    record = registered_report(root, day, close, observed, 'notices')
    if record is None and close['id'] == PRICE_CLOSE and observed >= NOTICE_AVAILABLE:
        return NOTICE_AVAILABLE, NOTICE_REVIEW, NOTICE_SHA, None
    return record


def price_followup(root, day, close, observed):
    record = price_record(root, day, close, observed)
    if record is None:
        return None
    verified_at, path, digest, ref = record
    report = checked_json(root, path, digest)
    scheduled = close['checks']
    original = report['scheduledClose']
    gaps = {code for code, check in scheduled.items() if not check['threeSourceOhlc']}
    funds = report['funds']
    matched = sum(row['state'] == 'matched' for row in funds.values())
    if ref == 'redesign-pc' and (instant(report['verifiedAt']) != verified_at or report['closeReceipt'] != close['id']):
        raise ValueError('Price supplement differs from its registered verification time or receipt')
    if (report['day'] != day or original['day'] != day or original['scheduled'] is not True
            or original['readyAt'] != close['finishedAt']
            or original['receiptManifestSha256'] != close['manifestSha256']
            or report['researchAdmission'] is not False or original['funds'] != len(scheduled)
            or original['priceAgreement'] != len(scheduled) - len(gaps) or set(funds) != gaps
            or report['crossReceiptMatches'] != matched
            or any(row['state'] not in ('matched', 'missing_sohu', 'blocked_conflict') for row in funds.values())):
        raise ValueError('Price followup does not match its scheduled receipt')
    agreement = original['priceAgreement']
    return dict(
        verifiedAt=verified_at.isoformat(), reportSha256=digest, scheduledAgreement=agreement,
        reconciledAgreement=agreement + matched, funds=len(scheduled), fundChecks=funds, researchAdmission=False,
        reportUrl=REPORT_GITHUB.format(ref=ref) + path.rsplit('/', 1)[0] + '/README.md',
    )


def notices_reviewed(root, day, close, observed):
    record = notice_record(root, day, close, observed)
    if record is None:
        return {}
    reviewed_at, path, digest, ref = record
    source = checked_json(root, path, digest)
    if ref is not None and (instant(source['verifiedAt']) != reviewed_at or source['closeReceipt'] != close['id']):
        raise ValueError('ETF notice review differs from its registered verification time or receipt')
    comparison = source['actualScheduledComparison']
    if (source['day'] != day or source['researchAdmission'] is not False
            or comparison['scheduledClose'] is not True or comparison['actualReadyAtUtc'] != close['finishedAt']
            or comparison['actualRunManifestSha256'] != close['manifestSha256']):
        raise ValueError('ETF announcement review differs from the daily scope')
    catalog = {
        row['url']: (code, row['date'], row['title'])
        for code, check in close['checks'].items()
        for row in check.get('catalog', {}).get('rows', ())
    }
    reviewed = {}
    for row in source['notices']:
        url, body_hash = row['url'], row['bodySha256']
        if (url in reviewed or catalog.get(url) != (row['code'], row['date'], row['title'])
                or instant(row['requestTimeUtc']) > reviewed_at):
            raise ValueError('Reviewed ETF notice is outside the sealed catalog or review cutoff')
        if ref is not None:
            check_notice_body(root, row)
        reviewed[url] = body_hash
    if comparison['requiresNewBodyReview'] is not bool(catalog.keys() - reviewed.keys()):
        raise ValueError('ETF announcement review does not match the remaining catalog')
    return reviewed


def check_notice_body(root, row):
    from collect_etf_expansion import response_body, successful

    body = safe_path(root, row['archivedBody'])
    if body.suffix != '.body':
        raise ValueError('Reviewed ETF notice must reference its original response')
    folder = body.parent
    requests = read(folder / 'requests.json')
    matches = [item for item in requests if item['name'] == body.stem]
    manifest = read(folder / 'manifest.json')
    if len(matches) != 1 or manifest.get('requests.json') != sha(folder / 'requests.json'):
        raise ValueError('Reviewed ETF notice request identity differs')
    request = matches[0]
    if (manifest.get(body.name) != row['bodySha256'] or request['sha256'] != row['bodySha256']
            or instant(request['requested_at_utc']) != instant(row['requestTimeUtc'])
            or request['url'] != row['url'] or not successful(request)
            or not response_body(folder, request).startswith(b'%PDF-')):
        raise ValueError('Reviewed ETF notice body differs from its archive')


def daily_review_dependencies(root, day, close, observed):
    """Locate the registered Git inputs selected by the day view at the original cutoff."""
    paths = {DAILY_EVIDENCE} if (root / DAILY_EVIDENCE).is_file() else set()
    price = price_record(root, day, close, observed)
    if price is not None:
        _, path, digest, ref = price
        paths.add(path)
        if ref == 'redesign-pc':
            report = checked_json(root, path, digest)
            for name, expected in report['supplementalSeals'].items():
                relative = 'data/snapshots/' + name + '/manifest.json'
                manifest = checked_json(root, relative, expected)
                paths.add(relative)
                paths.update('data/snapshots/' + name + '/' + member for member in manifest)
    notices = notice_record(root, day, close, observed)
    if notices is not None:
        _, path, digest, ref = notices
        paths.add(path)
        if ref is not None:
            for item in checked_json(root, path, digest)['notices']:
                body = item['archivedBody']
                folder = body.rsplit('/', 1)[0]
                paths.update((body, folder + '/requests.json', folder + '/manifest.json'))
    return paths


def registration_states(root, register, phase):
    if register is None:
        if phase['state'] == 'failed':
            return {}, 'failed'
        if phase['state'] in ('upcoming', 'awaiting_receipt', 'unsealed'):
            return {}, 'pending'
        return {}, 'unknown'
    if register['checks'].get('registrationVersion', 1) != 2:
        return {}, 'unknown'
    from verify_etf_expansion_close import verify_registration

    proof = verify_registration(root, root / 'data/snapshots' / register['id'], require_scheduled=True)
    targeted = proof['registrationChecks']['targetedFundChecks']
    return {
        code: ('conflict' if targeted.get(code, {}).get('state') == 'conflict'
               else 'unknown' if rows is None else 'rows_reported' if rows else 'query_empty')
        for code, rows in proof['coveredFundIntervals'].items()
    }, 'unknown'


def fund_evidence(code, quotes, followup, registration, reviewed, released):
    scheduled = quotes.get('threeSourceOhlc')
    supplement = (followup or {}).get('fundChecks', {}).get(code, {}).get('state')
    issues = quotes.get('issues', ())
    conflict = (supplement == 'blocked_conflict'
                or any('cross-source ohlc conflict' in issue.lower()
                       or 'conflicting retry responses' in issue.lower() for issue in issues))
    if conflict:
        price = 'conflict'
    elif scheduled is True:
        price = 'scheduled'
    elif supplement == 'matched':
        price = 'supplemental'
    else:
        price = 'missing' if scheduled is False else 'unknown'
    volume = quotes.get('volume', {}).get('status', 'unknown')
    catalog = quotes.get('catalog', {})
    catalog_status = catalog.get('status', 'unknown')
    notices = catalog.get('rows', [])
    admission = 'unreviewed'
    reasons = []
    if released and code in released['fundCodes']:
        admission = 'admitted'
    else:
        for state, code_when in (
            (price == 'unknown', 'close_waiting'), (price == 'missing', 'price_missing'),
            (price == 'conflict', 'price_conflict'), (volume == 'unknown', 'volume_missing'),
            (volume == 'blocked', 'volume_conflict'), (catalog_status == 'unknown', 'catalog_missing'),
            (catalog_status == 'blocked', 'catalog_conflict'),
            (any(row['url'] not in reviewed for row in notices), 'notices_pending'),
            (registration == 'pending', 'register_waiting'), (registration == 'failed', 'register_failed'),
            (registration == 'unknown', 'register_scope_unknown'), (registration == 'conflict', 'register_conflict'),
        ):
            if state:
                reasons.append(code_when)
        if not reasons:
            reasons.append('release_pending')
        if (price in ('missing', 'conflict') or volume == 'blocked' or catalog_status == 'blocked'
                or registration in ('failed', 'conflict')):
            admission = 'blocked'
    result = dict(scheduledPrice=scheduled, price=price, volume=volume, catalog=catalog_status,
                  noticeCount=catalog.get('count'), reviewedNotices=[
                      dict(url=row['url'], bodySha256=reviewed[row['url']]) for row in notices if row['url'] in reviewed
                  ], registration=registration, admission=admission, reasons=reasons)
    if admission == 'admitted':
        result['admissionVersion'] = released['profile']
    return result


def aggregate(funds):
    states = {row['admission'] for row in funds}
    if states == {'admitted'}:
        return 'admitted'
    return 'blocked' if 'blocked' in states else 'unreviewed'


def day_evidence(root, day, phases, close, register, followup, observed):
    config = read(root / 'config/etf_expansion.json')
    benchmarks = {row['code'] for row in config['benchmarkFunds']}
    codes = [row['code'] for row in config['benchmarkFunds']+config['candidates']]
    published = published_admission(root, day, observed)
    reviewed = notices_reviewed(root, day, close, observed)
    states, default = registration_states(root, register, phases['register'])
    quotes = close['checks'] if close else {}
    funds = {
        code: fund_evidence(code, quotes.get(code, {}), followup, states.get(code, default), reviewed, published)
        for code in codes
    }
    return dict(
        fundCount=len(funds), scheduledPrices=sum(item['scheduledPrice'] is True for item in funds.values()),
        reconciledPrices=sum(item['price'] in ('scheduled', 'supplemental') for item in funds.values()),
        benchmarkAdmission=aggregate(funds[code] for code in benchmarks), allAdmission=aggregate(funds.values()),
        priceReport=({key: followup[key] for key in ('verifiedAt', 'reportSha256', 'reportUrl')} if followup else None),
        publishedAdmission=published, funds=funds,
    )
