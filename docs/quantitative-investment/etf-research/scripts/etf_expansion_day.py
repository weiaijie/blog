"""Point-in-time evidence and published admission for a single expansion session."""
from hashlib import sha256
import json

from etf_research.policy_events import instant
from etf_research.publication import read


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
PUBLISHED = {
    '2026-12-10': (
        instant('2026-12-11T18:40:21.161204+08:00'),
        'reports/2026-12-11-dec10-replay/admission.json',
        '0e93c39ec4a726d95179c43133dda8c52787ed71a7cb8fb911ed63d0f661aea2',
        'reports/2026-12-11-expansion-admission-ledger/live-v8.json',
        '3d04ee70d714d29394b8be46ac233e24409fd466d29b4b85fe6073f451d11091',
    ),
}


def checked_json(root, path, expected):
    blob = (root / path).read_bytes()
    if sha256(blob).hexdigest() != expected:
        raise ValueError('ETF daily evidence digest differs: ' + path)
    return json.loads(blob)


def price_followup(root, day, close, observed):
    if close is None or close['id'] != PRICE_CLOSE:
        return None
    record = next((item for item in PRICE_REPORTS if item[0] <= observed), None)
    if record is None:
        return None
    verified_at, path, digest, ref = record
    report = checked_json(root, path, digest)
    scheduled = close['checks']
    if (report['day'] != day or report['scheduledClose']['readyAt'] != close['finishedAt']
            or report['scheduledClose']['receiptManifestSha256'] != close['manifestSha256']
            or report['researchAdmission'] is not False or report['scheduledClose']['funds'] != len(scheduled)
            or set(report['funds']) != {code for code, check in scheduled.items() if not check['threeSourceOhlc']}):
        raise ValueError('Price followup does not match its scheduled receipt')
    agreement = report['scheduledClose']['priceAgreement']
    return dict(
        verifiedAt=verified_at.isoformat(), reportSha256=digest, scheduledAgreement=agreement,
        reconciledAgreement=agreement + report['crossReceiptMatches'], funds=len(scheduled),
        fundChecks=report['funds'], researchAdmission=False,
        reportUrl=f'https://github.com/weiaijie/blog/blob/{ref}/docs/quantitative-investment/etf-research/'
                  + path.rsplit('/', 1)[0] + '/README.md',
    )


def notices_reviewed(root, day, close, observed):
    if close is None or close['id'] != PRICE_CLOSE or observed < NOTICE_AVAILABLE:
        return {}
    source = checked_json(root, NOTICE_REVIEW, NOTICE_SHA)
    comparison = source['actualScheduledComparison']
    if (source['day'] != day or comparison['requiresNewBodyReview'] is not False
            or comparison['actualRunManifestSha256'] != close['manifestSha256']):
        raise ValueError('ETF announcement review differs from the daily scope')
    return {row['url']: row['bodySha256'] for row in source['notices']}


def published_admission(root, day, observed):
    release = PUBLISHED.get(day)
    if release is None or observed < release[0]:
        return None
    available, source, source_sha, runtime, runtime_sha = release
    report = checked_json(root, source, source_sha)
    receipt = checked_json(root, runtime, runtime_sha)
    canonical = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    funds = sorted(report['unchangedOverlap'])
    if (receipt['source'] != '/api/v8/backtest/options' or receipt['httpStatus'] != 200
            or receipt['through'] != report['through']
            or instant(receipt['observedAt']) != available or day not in report['addedSessions']
            or receipt['addedSessions'] != report['addedSessions'] or receipt['fundCodes'] != funds
            or receipt['evidenceSha256'] != sha256(canonical).hexdigest()
            or receipt['profile'] != 'verified-' + report['through']):
        raise ValueError('ETF historical admission and its production proof differ')
    return dict(profile=receipt['profile'], fundCodes=funds, observedAt=receipt['observedAt'],
                sourceSha256=source_sha, readbackSha256=runtime_sha)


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
