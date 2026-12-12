"""Read-only workbench and Agent views of ETF expansion evidence."""
import csv
from datetime import date, datetime, time
from decimal import Decimal
from hashlib import sha256
import json
import re

from etf_research.policy_events import TZ, instant
from interactive_backtest import InputError, request_params
from etf_expansion_day import checked_json
from etf_expansion_holdings import build
from etf_expansion_holdings_restrictions import restrictions_report
from etf_expansion_lookthrough import lookthrough
from etf_expansion_government_bonds import government_bonds
from etf_expansion_qualifications import pilot_execution_report, qualification_report
from etf_cross_border_timing import timing_report
from etf_expansion_review import period_progress
from etf_expansion_status import InvalidTradingDay, daily_status, status

PREFIX = '/api/v1/research/etf-expansion/'
PATHS = {PREFIX + view: view for view in (
    'holdings', 'holdings-restrictions', 'index', 'status', 'runtime', 'comparisons', 'worst-window', 'review', 'common-windows', 'recovery-windows',
    'holdings-coverage', 'holdings-gold', 'index-weight-evidence',
    'holdings-change', 'holdings-direct', 'holdings-direct-domestic', 'holdings-direct-us', 'holdings-direct-ah',
    'holdings-nested-hk',
    'holdings-nested-hk-september',
    'cross-border-close', 'cross-border-timing', 'drawdown-window', 'day', 'lookthrough', 'qualifications', 'pilot-execution',
    'pilot-pairs', 'pilot-pair-window',
    'next-pairs', 'next-pair-window', 'next-worst', 'next-worst-window',
    'government-bonds', 'government-bonds-periods', 'nasdaq-scope', 'nasdaq-scope-worst', 'nasdaq-pre-gap', 'nasdaq-pre-gap-worst',
)}
INDEX_REPORT = 'reports/2026-12-11-etf-index-coverage/index-coverage.json'
INDEX_WEIGHT_READBACK = 'reports/2026-12-12-index-weight-workbench/public-readback.json'
INDEX_WEIGHT_READBACK_SHA = '94539ff72d3d3b36d82d0b4271d05d4ff124367d69faf61fcef34a122000d21c'
INDEX_WEIGHT_REPORTS = (
    ('quarterFunds', '2026-09-30', 'reports/2026-12-12-etf-index-weight-gaps/results.json'),
    ('spxAmd', '2026-09-30', 'reports/2026-12-12-spx-amd-index-weight/results.json'),
    ('hkDaily', '2026-12-04', 'reports/2026-12-12-hk-index-daily-weights/results.json'),
)
INDEX_SHA = 'ba93cb39c3965348f32816c111cb92b02c388bef64489403a73c132b3a13d5f4'
# The first verified deployment records this digest and the archive verification time.
# The source receipts record when the requests began, without a separate completion time.
INDEX_BASE_VERIFIED_AT = instant('2026-12-11T07:49:08.084967+00:00')
INDEX_FIRST_CHECKED = INDEX_BASE_VERIFIED_AT.astimezone(TZ).date()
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
RECOVERY_WINDOWS = 'reports/2026-12-12-expansion-recovery-windows'
NASDAQ_SCOPE = 'reports/2026-12-11-nasdaq-post-gap/release'
NASDAQ_SCOPE_MANIFEST_SHA = '0475a40d7f5cca1003102f463af76c80fa1c624339041caf93765b6327f44422'
NASDAQ_PRE_GAP = 'reports/2026-12-11-nasdaq-pre-gap/release'
NASDAQ_PRE_GAP_MANIFEST_SHA = '289a7e45ed2b499cbfda56af575e40ed3a9b373696447b6b0e4643ee1cf56695'
AH_IDENTITIES = 'reports/2026-12-12-ah-interim-full-holdings/identities.json'
TIMED_ARCHIVED_STUDIES = {
    'holdings-direct', 'holdings-direct-domestic', 'holdings-direct-us', 'holdings-direct-ah',
    'holdings-nested-hk', 'holdings-nested-hk-september', 'holdings-gold', 'government-bonds-periods',
}
ARCHIVED_STUDIES = {
    'common-windows': (
        'reports/2026-12-11-expansion-pair-scope/comparisons.json',
        '80cf303eb97a9c5f94e68d6e5cdeb2f900bc3015fefe7aa73619049a9e462e9a',
    ),
    'recovery-windows': (
        RECOVERY_WINDOWS + '/results.json',
        '17be37356c3421dc3cb6731b5a093554523cf512e01e62965f13f5dd57db194d',
    ),
    'holdings-coverage': (
        'reports/2026-12-11-etf-holdings-nav-coverage/coverage.json',
        '6ef2955f34c357acaa6120932288bd7a7ef23d29aca8d1126d4a7c77bd55aa42',
    ),
    'holdings-change': (
        'reports/2026-12-11-etf-holdings-quarter-change/results.json',
        '17ee99a1da3a00bd7a55daa5c56baacf7746efc794b977e01d4b4349f94e9b29',
    ),
    'government-bonds-periods': (
        'reports/2026-12-12-government-bonds-h1-scope/results.json',
        '8e1886818ca33e71c125fa6d3ad364e8eb1952b956a3a0443b3df01d81a917ad',
    ),
    'holdings-gold': (
        'reports/2026-12-12-518880-gold-asset-exposure/results.json',
        '9b5e87bb4fc6ef01ef75d1c88bcd821f43a17ef7518df72073bc0c6d70cf8c83',
    ),
    'holdings-direct': (
        'reports/2026-12-12-hk-h1-full-direct-equity/results.json',
        '794d66c1d3623f5efe804a0596536cf2833124207861006e2cc9beb8828e8a6e',
    ),
    'holdings-direct-domestic': (
        'reports/2026-12-12-cn-h1-full-direct-equity/results.json',
        '0dde36daf72cc436e4df30e8f8334feea0b43b8d22843f5a0912c88d046b9a13',
    ),
    'holdings-direct-us': (
        'reports/2026-12-12-us-h1-full-direct-equity/results.json',
        'abba564877fb81d1373253679efcf0dcea7ee5e0d70d34b5c9caf77ae62cff25',
    ),
    'holdings-direct-ah': (
        'reports/2026-12-12-ah-interim-full-holdings/results.json',
        '8dfc265538cac71ac23fcdf75e3193407173e6405b8b4ba6fbe9955b1a0f2e68',
    ),
    'holdings-nested-hk': (
        'reports/2026-12-12-hk-03088-interim-lookthrough/results.json',
        'f989200893094181d42678c06d74cecc4ff7dddfca6e505b70fbcfaaac779b34',
    ),
    'holdings-nested-hk-september': (
        'reports/2026-12-12-hk-03088-september-top10/workbench.json',
        'a209744a749aeb446e484035692f30de1582a9c3d78269fb31bcafcf16bea712',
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


def index_weight_evidence(root, day, observed):
    """Separate the weight-date cutoff from the verified public readback clock."""
    readback = checked_json(root, INDEX_WEIGHT_READBACK, INDEX_WEIGHT_READBACK_SHA)
    as_of = day.isoformat()
    response = dict(schemaVersion=1, status='not_yet_available', asOf=as_of,
                    observedAt=observed.isoformat(), publishedAt=None, studies={})
    if observed < instant(readback['observedAt']):
        return response
    response['publishedAt'] = readback['observedAt']
    for key, first_weight_day, path in INDEX_WEIGHT_REPORTS:
        if as_of < first_weight_day:
            continue
        digest = readback['files'][path]
        report = checked_json(root, path, digest)
        if key == 'spxAmd' and as_of < '2026-10-01':
            del report['conclusions']['octoberFirstDayChartPercent']
        if key == 'hkDaily':
            # The independently retrieved source is frozen. Only its dated observations
            # and changes that ended by the requested day belong in the response.
            for index in report['indexes'].values():
                index['dates'] = {d: v for d, v in index['dates'].items() if d <= as_of}
                if as_of < '2026-12-07':
                    del index['december4To7']
            overlap = report['portfolioOverlap']
            overlap['dates'] = {d: v for d, v in overlap['dates'].items() if d <= as_of}
        response['studies'][key] = dict(sourcePath=path, sourceCommit=readback['commit'],
                                        sha256=digest, report=report)
    if response['studies']:
        response['status'] = 'verified'
    return response


def ah_issuer_identities(root, report):
    identities = checked_json(root, AH_IDENTITIES, report['identitySha256'])
    by_id = {'CNHK:' + row['aCode']: row for row in identities['verified']}
    if (identities['periodEnd'] != report['periodEnd']
            or instant(identities['reviewedAt']) > instant(report['checkedAt'])
            or len(by_id) != len(identities['verified']) or len(by_id) != report['verifiedIdentityCount']):
        raise ValueError('A/H issuer identity evidence has a different scope')

    covered = {}
    for comparison in report['comparisons'].values():
        for company in comparison['issuers']:
            issuer_id = company['issuerId']
            identity = by_id.get(issuer_id)
            securities = {position['security'] for position in company['byFund'].values()}
            if (identity is None or securities != {identity['aCode'], identity['hkCode']}
                    or company['identitySource'] != identity['source']):
                raise ValueError('A/H issuer position does not match its documented securities')
            source = identities['sources'][identity['source']]
            covered[issuer_id] = {key: identity[key] for key in (
                'aCode', 'hkCode', 'domesticClass', 'hongKongClass', 'page',
            )} | dict(sourceUrl=source['url'], sourceSha256=source['sha256'], sourceReceivedAt=source['receivedAt'])
    if covered.keys() != by_id.keys():
        raise ValueError('A/H issuer evidence is incomplete for the archived comparisons')
    return covered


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
    if day < INDEX_FIRST_CHECKED or observed < INDEX_BASE_VERIFIED_AT:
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


def recovery_side(row, side):
    maximum_drawdown_pct = row[f'{side}_maxDrawdown']
    fields = {key: row[f'{side}_{key}'] or None for key in ('state', 'peak', 'trough', 'recovery')}
    for key in ('troughToRecoverySessions', 'peakToRecoverySessions', 'observedSinceTroughSessions'):
        fields[key] = int(row[f'{side}_{key}']) if row[f'{side}_{key}'] else None
    return dict(fields, maxDrawdownPct=maximum_drawdown_pct, maxDrawdown=str(Decimal(maximum_drawdown_pct) / 100))


def recovery_windows(root, query):
    params = request_params(query, (), ('case', 'years', 'start'))
    case, years, start = (params.get(key) for key in ('case', 'years', 'start'))
    if years is not None and years not in ('1', '2'):
        raise InputError('持有期须为 1 年或 2 年。')
    if start is not None and (case is None or years is None):
        raise InputError('查询起点须同时提供组合和持有期。')
    if start is not None:
        try:
            start_day = date.fromisoformat(start)
        except ValueError as exc:
            raise InputError('请使用 YYYY-MM-DD 作为窗口起点。') from exc
        if start_day.isoformat() != start:
            raise InputError('请使用 YYYY-MM-DD 作为窗口起点。')

    report = archived_study(root, 'recovery-windows', '')
    if (report['commonWindowsSha256'], report['deepestReplaysManifestSha256']) != (
        ARCHIVED_STUDIES['common-windows'][1], DRAWDOWN_MANIFEST_SHA,
    ):
        raise ValueError('ETF recovery summary differs from the frozen replay archives')
    if not params:
        return report
    cohorts = {}
    for term, cohort in report['cohorts'].items():
        if years is not None and term != years:
            continue
        groups = cohort['comparisons']
        if case is None:
            cohorts[term] = cohort
        elif case in groups:
            cohorts[term] = dict(cohort, comparisons={case: groups[case]}, comparisonCount=1,
                                 excludedForNoMatureWindow=[])
    if not cohorts:
        raise InputError('该组合在所选期限没有已核验的共同窗口。')
    if start is None:
        paired = sum(cohort['windowCount'] * cohort['comparisonCount'] for cohort in cohorts.values())
        groups = sum(cohort['comparisonCount'] for cohort in cohorts.values())
        return dict(report, cohorts=cohorts, pairedWindowCount=paired, sideWindowCount=paired * 2,
                    verifiedDeepestSelections=groups * 2)

    body = (root / RECOVERY_WINDOWS / 'windows.csv').read_bytes()
    if sha256(body).hexdigest() != report['windowsCsvSha256']:
        raise ValueError('ETF recovery windows digest differs')
    rows = csv.DictReader(body.decode('utf-8').splitlines())
    matches = [r for r in rows if (r['comparison'], r['years'], r['start']) == (case, years, start)]
    if not matches:
        raise InputError('该起点没有已核验的共同窗口。')
    if len(matches) != 1:
        raise ValueError('Duplicate archived ETF recovery window')
    row = matches[0]
    return dict(schemaVersion=report['schemaVersion'], through=report['through'],
                comparison=case, years=int(years), start=start, end=row['end'],
                candidate=recovery_side(row, 'candidate'), reference=recovery_side(row, 'reference'))


def qualifications(root):
    return qualification_report(
        root, paired_reports(root, '', False), archived_study(root, 'common-windows', ''),
        f'{NEXT_PAIRED_REPORTS}/comparisons.json',
    )


def answer(view, query, root, now):
    if view == 'runtime':
        from etf_expansion_runtime import runtime_status

        request_params(query, (), ())
        return runtime_status(root)
    if view in TIMED_ARCHIVED_STUDIES:
        params = request_params(query, (), ('asOf', 'observedAt'))
        observed = observed_time(params.get('observedAt'), now)
        day = as_of_day(params.get('asOf'), observed.astimezone(TZ).date())
        report = archived_study(root, view, '')
        checked = instant(report['checkedAt'])
        clock = dict(asOf=day.isoformat(), observedAt=observed.isoformat())
        release_day = checked.astimezone(TZ).date()
        if view == 'government-bonds-periods':
            report['periodEnd'] = max(period['periodEnd'] for period in report['periods'])
            release_day = max(release_day, date.fromisoformat(report['periodEnd']))
        if observed < checked or day < release_day:
            return dict(status='not_yet_available', periodEnd=report['periodEnd'], checkedAt=report['checkedAt'],
                        scope=report['scope'], **clock)
        if view == 'holdings-direct-ah':
            report['issuerIdentities'] = ah_issuer_identities(root, report)
        return dict(report, status='verified', **clock)
    if view == 'recovery-windows':
        return recovery_windows(root, query)
    if view in ARCHIVED_STUDIES:
        return archived_study(root, view, query)
    if view in ('nasdaq-scope', 'nasdaq-scope-worst'):
        request_params(query, (), ())
        _, checked = read_replay_archive(root, NASDAQ_SCOPE, NASDAQ_SCOPE_MANIFEST_SHA)
        return checked('comparison.json' if view == 'nasdaq-scope' else 'worst.json')
    if view in ('nasdaq-pre-gap', 'nasdaq-pre-gap-worst'):
        detail = view == 'nasdaq-pre-gap-worst'
        params = request_params(query, ('years',) if detail else (), ())
        if detail and params['years'] not in ('1', '2'):
            raise InputError('持有期须为 1 年或 2 年。')
        _, checked = read_replay_archive(root, NASDAQ_PRE_GAP, NASDAQ_PRE_GAP_MANIFEST_SHA)
        return checked(f'worst-{params["years"]}.json' if detail else 'comparison.json')
    if view == 'cross-border-timing':
        params = request_params(query, (), ('observedAt',))
        return timing_report(root, observed_time(params.get('observedAt'), now))
    if view == 'qualifications':
        request_params(query, (), ())
        return qualifications(root)
    if view == 'pilot-execution':
        params = request_params(query, (), ('observedAt',))
        return pilot_execution_report(root, observed_time(params.get('observedAt'), now), qualifications)
    if view in ('pilot-pairs', 'pilot-pair-window'):
        from etf_expansion_pilot_pairs import CANDIDATES, KINDS, YEARS, pilot_pair_report

        window = view == 'pilot-pair-window'
        keys = ('case', 'years', 'kind') if window else ()
        params = request_params(query, keys, ('asOf', 'observedAt'))
        observed = observed_time(params.get('observedAt'), now)
        day = as_of_day(params.get('asOf'), observed.astimezone(TZ).date())
        if window and (params['case'] not in CANDIDATES or params['years'] not in YEARS or params['kind'] not in KINDS):
            raise InputError('请选择已登记的候选组合、1 或 2 年及回放种类 latest 或 worst。')
        return pilot_pair_report(root, day, observed, tuple(params[key] for key in keys) if window else None)
    if view in ('next-pairs', 'next-pair-window', 'next-worst', 'next-worst-window'):
        from etf_expansion_next_pairs import CASE_TO_CODE, YEARS, pair_report

        keys = ('case', 'years') if view.endswith('-window') else ()
        params = request_params(query, keys, ('asOf', 'observedAt'))
        observed = observed_time(params.get('observedAt'), now)
        day = as_of_day(params.get('asOf'), observed.astimezone(TZ).date())
        if keys and (params['case'] not in CASE_TO_CODE or params['years'] not in YEARS):
            raise InputError('请选择已登记的第二批候选组合和 1 或 2 年持有期。')
        selection = tuple(params[key] for key in keys) if keys else None
        if view in ('next-worst', 'next-worst-window'):
            from etf_expansion_next_worst import worst_report
            return worst_report(root, day, observed, selection)
        return pair_report(root, day, observed, selection)
    if view in ('comparisons', 'worst-window'):
        return paired_reports(root, query, view == 'worst-window')
    if view == 'drawdown-window':
        return drawdown_window(root, query)
    if view == 'day':
        params = request_params(query, ('day',), ('asOf',))
        observed = observed_time(params.get('asOf'), now)
        day = as_of_day(params['day'], observed.astimezone(TZ).date())
        try:
            return daily_status(root, day, observed)
        except InvalidTradingDay as exc:
            raise InputError('请选择已核验日历的交易日。') from exc
    if view in ('status', 'review'):
        params = request_params(query, ('period',) if view == 'review' else (), ('asOf',))
        observed = observed_time(params.get('asOf'), now)
        if view == 'status':
            return status(root, observed)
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
    if view in ('index', 'holdings-restrictions', 'index-weight-evidence'):
        params = request_params(query, (), ('asOf', 'observedAt'))
        observed = observed_time(params.get('observedAt'), now)
        day = as_of_day(params.get('asOf'), observed.astimezone(TZ).date())
        if view == 'index-weight-evidence':
            if 'asOf' in params and 'observedAt' not in params:
                # The shared workbench date selector asks what was known that day.
                cutoff = datetime.combine(day, time.max, TZ).astimezone(observed.tzinfo)
                observed = min(observed, cutoff)
            return index_weight_evidence(root, day, observed)
        if view == 'holdings-restrictions':
            return restrictions_report(root, day, observed)
        return index_report(root, day, observed)
    params = request_params(query, (), ('asOf', 'weights', 'observedAt'))
    observed = observed_time(params.get('observedAt'), now)
    day = as_of_day(params.get('asOf'), observed.astimezone(TZ).date())
    weights = portfolio_weights(params['weights']) if 'weights' in params else None
    if weights is not None:
        universe = json.loads((root / 'config/etf_expansion.json').read_bytes())
        codes = {row['code'] for key in ('benchmarkFunds', 'candidates') for row in universe[key]}
        if not set(weights) <= codes:
            raise InputError('组合包含尚未纳入研究池的 ETF。')
    if view == 'lookthrough':
        return lookthrough(root, day, observed, weights)
    if view == 'government-bonds':
        return government_bonds(root, day, observed, weights)
    return build(day, weights, observed=observed if 'observedAt' in params else None)
