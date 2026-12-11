"""Read-only workbench and Agent views of ETF expansion evidence."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
import re

from etf_research.policy_events import TZ, instant
from interactive_backtest import InputError, request_params
from etf_expansion_holdings import build
from etf_expansion_review import period_progress
from etf_expansion_status import status

PREFIX = '/api/v1/research/etf-expansion/'
PATHS = {PREFIX + view: view for view in (
    'holdings', 'index', 'status', 'comparisons', 'worst-window', 'review', 'common-windows', 'holdings-coverage',
    'cross-border-close', 'drawdown-window',
)}
INDEX_REPORT = 'reports/2026-12-11-etf-index-coverage/index-coverage.json'
INDEX_SHA = 'ba93cb39c3965348f32816c111cb92b02c388bef64489403a73c132b3a13d5f4'
INDEX_FIRST_CHECKED = date(2026, 12, 11)
INDEX_SUPPLEMENT = 'reports/2026-12-11-csi-q3-weight-evidence/index-update.json'
INDEX_SUPPLEMENT_SHA = '6024a84bd544ae0cfb851532f9658a1f7854d7a3b8c2f607c01b3635e848afe9'
INDEX_SUPPLEMENT_READY = instant('2026-12-11T10:10:37.099452+00:00')
SPX_SUPPLEMENT = 'reports/2026-12-11-spx-quarter-index-weights/index-update.json'
SPX_SUPPLEMENT_SHA = '8143c7fc67184fa1481fc82154befffb0d471bd8349d5e7642747f6a6e9f4202'
SPX_SUPPLEMENT_READY = instant('2026-12-11T10:28:28.024692+00:00')
INDEX_UPDATES = (
    ('000300', '510300', INDEX_SUPPLEMENT, INDEX_SUPPLEMENT_SHA, INDEX_SUPPLEMENT_READY, 'indexSupplementSha256'),
    ('SPX', '513500', SPX_SUPPLEMENT, SPX_SUPPLEMENT_SHA, SPX_SUPPLEMENT_READY, 'spxIndexSupplementSha256'),
)
PAIRED_REPORTS = 'reports/2026-12-11-expansion-first-pairs'
PAIRED_MANIFEST_SHA = 'abfb9a2272936129c148f94dd857c8fb52f8e747e7780ad6fcbbe5add9fbe507'
NEXT_PAIRED_REPORTS = 'reports/2026-12-11-expansion-next-pairs'
NEXT_PAIRED_MANIFEST_SHA = '3168e697b949ceac5da8debbdee1945f4cca8a4e57db882c70d57825374f2773'
PAIR_RELEASES = {
    'initial': (PAIRED_REPORTS, PAIRED_MANIFEST_SHA),
    'latest': (NEXT_PAIRED_REPORTS, NEXT_PAIRED_MANIFEST_SHA),
}
DRAWDOWN_REPLAYS = 'reports/2026-12-11-expansion-drawdown-replays'
DRAWDOWN_MANIFEST_SHA = 'fe821989f7209535d5687d6a270d1b1d15fbc7a0ba520a6a4bf1af2850a6ae95'
PRICE_FOLLOWUP = 'reports/2026-12-11-expansion-close-sohu-followup/followup.json'
PRICE_FOLLOWUP_SHA = 'f793fea4a150784906f642d68a27a3784855def932fd52f7de11fe807c32e814'
PRICE_FOLLOWUP_CLOSE = 'etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603'
PRICE_FOLLOWUP_VERIFIED_AT = instant('2026-12-11T17:47:00+08:00')
PRICE_COMPLETE = 'reports/2026-12-11-expansion-close-complete/complete.json'
PRICE_COMPLETE_SHA = '42ca5950c30cc7c2d8c348495212ea04ea0cdacd70bc9264b22a69e6ccf5a8b2'
PRICE_COMPLETE_VERIFIED_AT = instant('2026-12-11T18:26:34+08:00')
ARCHIVED_STUDIES = {
    'common-windows': (
        'reports/2026-12-11-expansion-pair-scope/comparisons.json',
        '80cf303eb97a9c5f94e68d6e5cdeb2f900bc3015fefe7aa73619049a9e462e9a',
    ),
    'holdings-coverage': (
        'reports/2026-12-11-etf-holdings-nav-coverage/coverage.json',
        '6ef2955f34c357acaa6120932288bd7a7ef23d29aca8d1126d4a7c77bd55aa42',
    ),
    'cross-border-close': (
        'reports/2026-12-11-us-etf-nav-after-close/observations.json',
        '35a21b290b41ae0e052908a4d8e40892b16bc66b386c4d5f39a98dbec26f0461',
    ),
}


def archived_study(root, view, query):
    request_params(query, (), ())
    path, expected = ARCHIVED_STUDIES[view]
    body = (root / path).read_bytes()
    if sha256(body).hexdigest() != expected:
        raise ValueError('ETF study digest differs')
    return json.loads(body)


def add_price_followup(root, overview, observed):
    latest = overview['latestScheduledSession']
    if (observed < PRICE_FOLLOWUP_VERIFIED_AT or latest is None
            or latest['phases']['close']['receipt'] != PRICE_FOLLOWUP_CLOSE):
        return overview
    if observed >= PRICE_COMPLETE_VERIFIED_AT:
        path, expected, verified_at, ref = PRICE_COMPLETE, PRICE_COMPLETE_SHA, PRICE_COMPLETE_VERIFIED_AT, 'redesign-pc'
    else:
        path, expected, verified_at, ref = (
            PRICE_FOLLOWUP, PRICE_FOLLOWUP_SHA, PRICE_FOLLOWUP_VERIFIED_AT, 'c21ea7a4609739cd9672a5543b9cba8e3f0fae10',
        )
    body = (root / path).read_bytes()
    if sha256(body).hexdigest() != expected:
        raise ValueError('Price followup digest differs')
    report = json.loads(body)
    scheduled = latest['closeChecks']
    if (report['day'] != latest['day'] or report['scheduledClose']['readyAt'] != latest['phases']['close']['readyAt']
            or report['researchAdmission'] is not False or report['scheduledClose']['funds'] != len(scheduled)
            or set(report['funds']) != {code for code, check in scheduled.items() if not check['threeSourceOhlc']}):
        raise ValueError('Price followup does not match its scheduled receipt')
    scheduled_agreement = report['scheduledClose']['priceAgreement']
    reconciled = scheduled_agreement + report['crossReceiptMatches']
    latest['priceFollowup'] = dict(
        verifiedAt=verified_at.isoformat(), reportSha256=expected,
        scheduledAgreement=scheduled_agreement, reconciledAgreement=reconciled, funds=len(scheduled),
        fundChecks=report['funds'], researchAdmission=False,
        reportUrl=f'https://github.com/weiaijie/blog/blob/{ref}/docs/quantitative-investment/etf-research/'
                  + path.rsplit('/', 1)[0] + '/README.md',
    )
    return overview


def portfolio_weights(value):
    if len(value) > 310:
        raise InputError('组合权重参数过长。')
    weights = {}
    for item in value.split(','):
        match = re.fullmatch(r'([0-9]{6}):(0(?:\.[0-9]{1,16})?|1(?:\.0{1,16})?)', item)
        if not match or match[1] in weights:
            raise InputError('每只 ETF 只能填写一次。请使用「代码:小数权重」。')
        weights[match[1]] = Decimal(match[2])
    if len(weights) > 16 or any(weight <= 0 for weight in weights.values()) or sum(weights.values()) != 1:
        raise InputError('组合权重必须为正数，合计为 1。')
    return weights


def as_of_day(value, latest):
    try:
        selected = date.fromisoformat(value) if value is not None else latest
    except ValueError as exc:
        raise InputError('请使用 YYYY-MM-DD 作为报告查询日期。') from exc
    if (value is not None and selected.isoformat() != value) or selected > latest:
        raise InputError('请提供已经到达的 YYYY-MM-DD 日期。')
    return selected


def observed_time(value, now):
    try:
        observed = instant(value) if value is not None else now
    except ValueError as exc:
        raise InputError('查询时点需要包含时区偏移。') from exc
    if observed > now:
        raise InputError('查询时点须早于或等于当前时间。')
    return observed


def index_report(root, day, observed):
    body = (root / INDEX_REPORT).read_bytes()
    if sha256(body).hexdigest() != INDEX_SHA:
        raise ValueError('ETF index evidence digest differs')
    report = json.loads(body)
    if day < INDEX_FIRST_CHECKED:
        report.update(verifiedIndexes=0, indexes={}, status='unknown_as_of')
    else:
        for index, code, path, digest, ready, output_key in INDEX_UPDATES:
            if observed < ready:
                continue
            data = (root / path).read_bytes()
            if sha256(data).hexdigest() != digest:
                raise ValueError('ETF index supplement digest differs')
            supplement = json.loads(data)
            row = supplement['evidence']
            if (supplement['targetWeightDate'] != report['targetWeightDate']
                    or row['weightDate'] != report['targetWeightDate']
                    or supplement['indexCode'] != index or row['etf'] != code or row['status'] != 'verified'
                    or instant(supplement['evidenceReadyAt']) != ready):
                raise ValueError('ETF index evidence scope differs')
            report['indexes'][index] = dict(row, evidenceReadyAt=supplement['evidenceReadyAt'])
            report[output_key] = digest
        report['verifiedIndexes'] = sum(row['status'] == 'verified' for row in report['indexes'].values())
    return dict(report, asOf=day.isoformat(), firstCheckedDate=INDEX_FIRST_CHECKED.isoformat())


def read_replay_archive(root, location, expected):
    folder = root / location
    manifest_bytes = (folder / 'manifest.json').read_bytes()
    if sha256(manifest_bytes).hexdigest() != expected:
        raise ValueError('ETF comparison manifest differs')
    manifest = json.loads(manifest_bytes)

    def checked(name):
        body = (folder / name).read_bytes()
        if sha256(body).hexdigest() != manifest[name]:
            raise ValueError('ETF comparison archive differs')
        return json.loads(body)

    return manifest, checked


def paired_reports(root, query, worst):
    params = request_params(query, ('case', 'years') if worst else (), ('version',))
    release = params.get('version', 'latest')
    if release not in PAIR_RELEASES:
        raise InputError('可用的回测版本为 initial 和 latest。')
    manifest, checked = read_replay_archive(root, *PAIR_RELEASES[release])
    summary = checked('comparisons.json')
    if not worst:
        return summary
    year = params['years']
    if year not in ('1', '2'):
        raise InputError('持有期须为 1 年或 2 年。')
    match = next((row for row in summary['comparisons'] if row['name'] == params['case']), None)
    if match is None:
        raise InputError('该配置尚无已核验的配对回测。')
    if not match['periods']['candidate'][year]['count']:
        raise InputError('该持有期没有已到期的窗口。')
    filename = f'worst/{match["name"]}-{year}.json'
    if release == 'latest' and filename not in manifest:
        _, original = read_replay_archive(root, *PAIR_RELEASES['initial'])
        old = next((row for row in original('comparisons.json')['comparisons'] if row['name'] == match['name']), None)
        if old != match:
            raise ValueError('New ETF comparison differs from the archived original window')
        return original(filename)
    return checked(filename)

def drawdown_window(root, query):
    params = request_params(query, ('case', 'years', 'side'), ())
    case, year, side = (params[key] for key in ('case', 'years', 'side'))
    if year not in ('1', '2'):
        raise InputError('持有期须为 1 年或 2 年。')
    if side not in ('candidate', 'reference'):
        raise InputError('请选择候选组合或对应基准的最深回撤。')
    common = archived_study(root, 'common-windows', '')
    cohort = common['cohorts'][year]
    paired = cohort['comparisons'].get(case)
    if paired is None:
        raise InputError('该配置在所选期限没有已核验的共同窗口。')

    manifest, checked = read_replay_archive(root, DRAWDOWN_REPLAYS, DRAWDOWN_MANIFEST_SHA)
    index = checked('index.json')
    if (index['schemaVersion'], index['through'], index['pairScopeSha256']) != (
        1, common['through'], ARCHIVED_STUDIES['common-windows'][1],
    ):
        raise ValueError('ETF drawdown archive differs from the common-window evidence')
    selected = index['comparisons'][case][year][side]
    filename = selected['path']
    if filename not in manifest or not filename.startswith('windows/'):
        raise ValueError('Missing archived ETF drawdown replay')
    replay = checked(filename)
    expected = paired[side]['deepestWindow']
    if (replay['comparison'], replay['duration'], replay['start'], replay['end'], replay['windowId']) != (
        case, int(year), expected['start'], expected['end'], selected['windowId'],
    ):
        raise ValueError('ETF drawdown replay differs from the selected common window')
    summary = replay['summary'][side]
    if (Decimal(summary['max_drawdown']) != Decimal(expected['max_drawdown'])
            or any(summary[field] != expected[field] for field in ('peak', 'trough', 'recovery'))):
        raise ValueError('ETF drawdown replay and selected recovery statistics differ')
    return dict(replay, side=side, commonCount=cohort['windowCount'])


def answer(view, query, root, now):
    if view in ARCHIVED_STUDIES:
        return archived_study(root, view, query)
    if view in ('comparisons', 'worst-window'):
        return paired_reports(root, query, view == 'worst-window')
    if view == 'drawdown-window':
        return drawdown_window(root, query)
    if view in ('status', 'review'):
        params = request_params(query, ('period',) if view == 'review' else (), ('asOf',))
        observed = observed_time(params.get('asOf'), now)
        if view == 'status':
            return add_price_followup(root, status(root, observed), observed)
        config = json.loads((root / 'config/etf_expansion.json').read_bytes())
        interval = config['reviewEveryDays']
        count = config['runDays'] // interval
        if not re.fullmatch(r'[1-9][0-9]?', params['period']) or int(params['period']) > count:
            raise InputError(f'复盘期号须为 1 至 {count} 的整数。')
        period = int(params['period'])
        overview = status(root, observed, include_reviews=False)
        cohorts = overview['weeklyPeriods']
        sessions = cohorts[period - 1]['sessions'] if period <= len(cohorts) else []
        ledger = {entry['day']: entry for entry in overview['sessionLedger']}
        progress = period_progress(root, period, sessions, ledger, observed, interval)
        return dict(period=period, sessions=sessions, **progress)
    if view == 'index':
        params = request_params(query, (), ('asOf', 'observedAt'))
        observed = observed_time(params.get('observedAt'), now)
        day = as_of_day(params.get('asOf'), observed.astimezone(TZ).date())
        return index_report(root, day, observed)
    params = request_params(query, (), ('asOf', 'weights'))
    day = as_of_day(params.get('asOf'), now.astimezone(TZ).date())
    weights = portfolio_weights(params['weights']) if 'weights' in params else None
    if weights is not None:
        universe = json.loads((root / 'config/etf_expansion.json').read_bytes())
        codes = {row['code'] for key in ('benchmarkFunds', 'candidates') for row in universe[key]}
        if not set(weights) <= codes:
            raise InputError('组合包含尚未纳入研究池的 ETF。')
    return build(day, weights)
