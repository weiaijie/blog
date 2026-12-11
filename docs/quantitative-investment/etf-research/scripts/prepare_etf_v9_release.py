"""Seal an offline v9 runtime package from the four verified source bundles."""

import argparse
from contextlib import nullcontext
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import data_change_report as change
import dec10_market_data as previous
import interactive_backtest as work
from build_entry_windows import TARGET, entry_schedule
import dec10_change as bridge
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import create, lock, read, seal, sha, sync_dir, verify_bundle
from prepare_etf_v9_change import isolated_defaults, notice_refresh_digest
from prepare_etf_v9_defaults import STABLE_REPORTS, isolated_inputs
from prepare_etf_v9_provider import ROOT, clock, prepare_provider


RUNTIME_FILES = (*STABLE_REPORTS, 'comparison.json')
RELEASE_FILES = {*RUNTIME_FILES, 'release.json'}
DRAWDOWN_FIELDS = {'max_drawdown', 'peak', 'trough', 'recovery',
                   'trough_to_recovery_sessions', 'observed_since_trough_sessions'}


def published_cohorts():
    published = bridge.report()
    if published['newThrough'] != str(previous.THROUGH):
        raise ValueError('The published comparison does not match the previous replay version')
    return {row['id']: {year: stats['after'] for year, stats in row['periods'].items()}
            for row in published['scenarios']}


def updated_cohort(before, outcome, factor_baseline):
    updated = dict(before, count=before['count'] + 1,
                   profitable=before['profitable'] + (outcome['pnl'] > 0),
                   reached=before['reached'] + (outcome['annualized_return'] >= TARGET))
    if 'losing' in updated:
        updated['losing'] += outcome['pnl'] < 0
        updated['flat'] += outcome['pnl'] == 0
    if 'beatBaseline' in updated:
        if str(outcome['start']) != factor_baseline['start'] or str(outcome['end']) != factor_baseline['end']:
            raise ValueError('A factor model baseline uses a different maturity window')
        updated['beatBaseline'] += outcome['pnl'] > Decimal(factor_baseline['pnl'])
    if outcome['pnl'] < before['worstPnl']:
        updated.update(worstPnl=outcome['pnl'], worstReturn=float(outcome['total_return']),
                       worstStart=str(outcome['start']), worstEnd=str(outcome['end']), worstTies=1)
    elif outcome['pnl'] == before['worstPnl']:
        updated['worstTies'] += 1
    return bridge.normalize(updated)


def check_cohort(stats, baseline, window, factor_baseline, scenario, year, cases, profile):
    before = bridge.normalize({key: value for key, value in baseline.items() if key != 'worstCase'})
    start, end = (date.fromisoformat(window[key]) for key in ('start', 'end'))
    actual = change.measure(start, end, int(year), Decimal(window['ending_equity']))
    difference = Decimal(window['haltEffectPnl'])
    alternative = change.measure(start, end, int(year), actual['ending_equity'] - difference)
    after = updated_cohort(before, actual, factor_baseline)
    without = updated_cohort(before, alternative, factor_baseline)
    expected = dict(
        before=before, after=after, withoutNewHalts=without, delta=change.delta(after, before),
        sampleEffect=change.delta(without, before), haltEffect=change.delta(after, without),
        oldMaturitiesUnchanged=before['count'], addedMaturities=1, haltChangedWindows=int(difference != 0),
    )
    for label, version in (('before', f'verified-{previous.THROUGH}'), ('after', profile)):
        summary = expected[label]
        summary['worstCase'] = bridge.case_at(cases, scenario, summary['worstStart'], summary['worstEnd'],
                                             int(year), 'worst-' + label, version)
    for key in ('pnl', 'annualized_return', 'total_return'):
        if Decimal(window[key]) != actual[key]:
            raise ValueError('A matured window has internally inconsistent returns: ' + scenario['id'])
    if scenario['group'] == 'domestic' and difference:
        raise ValueError('A domestic window includes an unrelated opening halt')
    if any(stats[key] != value for key, value in json.loads(work.encode(expected)).items()):
        raise ValueError('Cohort statistics differ from the published baseline and appended window: ' + scenario['id'])


def comparison_scope(report, metadata, through, metrics):
    profile = f'verified-{through}'
    if (report['schemaVersion'] != 2 or report['oldThrough'] != str(previous.THROUGH)
            or report['newThrough'] != through or report['newSessions'] != [through]
            or report['openingHalts'] != [through] or report['capital'] != str(change.CAPITAL)
            or report['annualTarget'] != '0.04' or report['fees'] != 'base'
            or [row['id'] for row in report['scenarios']] != list(change.SCENARIOS)):
        raise ValueError('The comparison does not cover the published v8 and candidate scopes')

    baseline = published_cohorts()
    factor_model = 'domestic-' + change.factor_lab.MODEL
    factor_periods = next(row['periods'] for row in report['scenarios'] if row['id'] == factor_model)
    cases = {}
    maturities = 0
    blocked_total = 0
    for row in report['scenarios']:
        if row['periods'].keys() != {'1', '2'}:
            raise ValueError('The comparison requires both one- and two-year periods')
        blocked = 0
        scenario = change.SCENARIOS[row['id']]
        if any(row[key] != value for key, value in scenario.items()):
            raise ValueError('The candidate changes a frozen scenario configuration')
        for year, stats in row['periods'].items():
            additions = stats['newWindows']
            if (len(additions) != 1 or stats['addedMaturities'] != 1
                    or stats['before']['count'] != stats['oldMaturitiesUnchanged']
                    or stats['after']['count'] != stats['before']['count'] + 1):
                raise ValueError('The candidate changes the approved maturity denominator')
            window, = additions
            case = bridge.case_at(cases, scenario, window['start'], through, int(year), 'new', profile)
            if (window['end'] != through or window['years'] != int(year) or window['case'] != case
                    or window['blockedOrders'] != len(window['orders'])
                    or any(item['day'] != through or item['symbol'] != '513500' or item['filled'] != 0
                           or item['reason'] != 'opening_halt' for item in window['orders'])):
                raise ValueError('A matured window does not match the approved case or halt scope')
            risk = window.get('drawdown')
            if not isinstance(risk, dict) or set(risk) != DRAWDOWN_FIELDS:
                raise ValueError('A matured window is missing its complete drawdown and recovery')
            factor_window, = factor_periods[year]['newWindows']
            check_cohort(stats, baseline[row['id']][year], window, factor_window, scenario, year, cases, profile)
            maturities += len(additions)
            blocked += window['blockedOrders']
            if scenario['group'] == 'domestic':
                expected = metrics[year][scenario['model']]
                actual = stats['after']
                if (any(actual[key] != expected[key] for key in ('count', 'profitable', 'reached', 'worstStart', 'worstEnd'))
                        or Decimal(str(actual['worstPnl'])) != Decimal(str(expected['worstPnl']))):
                    raise ValueError('The matured domestic results differ from the sealed defaults')
        if blocked != row['newHaltBlockedOrders']:
            raise ValueError('Matured-window halt counts do not reconcile')
        blocked_total += blocked

    controls = report['controls']
    if (len(controls) != 2 or {row['scenario'] for row in controls} != {'market-sp500', 'market-equal'}
            or any(row['case'] != bridge.case_at(cases, change.SCENARIOS[row['scenario']],
                                                 previous.THROUGH, through, 0, 'diagnostic', profile)
                   or row['order']['day'] != through or row['order']['symbol'] != '513500'
                   or row['order']['reason'] != 'opening_halt' or row['order']['filled'] != 0 for row in controls)
            or (metadata['scenarioCount'], metadata['maturityCount'], metadata['newHaltBlockedOrders'],
                metadata['shortControls']) != (len(report['scenarios']), maturities, blocked_total, len(controls))):
        raise ValueError('The comparison summary does not match its matured and short-control scenarios')
    if cases != report['cases']:
        raise ValueError('The comparison cases do not match the verified windows')


def verify_maturity_paths(report, provider, scope):
    """Read the candidate through the same daily replay used by the workbench and Agent."""
    base, common, _, _ = provider.admitted()[0]
    end = provider.THROUGH
    windows = observations = 0
    controls, cases = [], {}
    profile = f'verified-{end}'
    with isolated_inputs(provider, scope):
        token = work.current.set(scope)
        try:
            for row in report['scenarios']:
                scenario = change.SCENARIOS[row['id']]
                calendar = base.sessions if scenario['group'] == 'domestic' else common
                days = tuple(day for day in calendar if str(day) >= scenario['start'])
                maturities = {(session[0], years): session for session, ends in entry_schedule(days)
                              for years, offset in ends.items() if session[offset] == end}
                expected = [window for period in row['periods'].values() for window in period['newWindows']]
                if set(maturities) != {(date.fromisoformat(window['start']), window['years']) for window in expected}:
                    raise ValueError('Matured dates differ from the verified replay calendar: ' + row['id'])
                for window in expected:
                    case, years = window['case'], window['years']
                    start = date.fromisoformat(window['start'])
                    if scenario['group'] == 'domestic':
                        frames = change.model_replay.replay(change.replay_params(scenario, start, end))['frames']
                        alternative = frames
                        orders = []
                    else:
                        frames, orders = change.cross_book(scenario, start, end)
                        alternative, _ = change.cross_book(scenario, start, end, True,
                                                           prior_end=previous.THROUGH, through=end)
                    sessions = tuple(frame['date'] for frame in frames)
                    schedule = maturities[start, years]
                    if not sessions or sessions != schedule[:len(sessions)] or sessions[-1] != end:
                        raise ValueError('Matured sessions differ from the verified replay calendar: ' + case)
                    outcome = change.measure(start, end, years, frames[-1]['equity'])
                    outcome['drawdown'] = bridge.maturity_drawdown(frames)
                    blocked = [order for order in orders if order['day'] == end and order['reason'] == 'opening_halt']
                    outcome.update(orders=blocked, blockedOrders=len(blocked),
                                   haltEffectPnl=frames[-1]['equity'] - alternative[-1]['equity'])
                    verified = json.loads(work.encode(outcome))
                    if any(window.get(key) != value for key, value in verified.items()):
                        raise ValueError('Matured profit or drawdown differs from the daily replay: ' + case)
                    windows += 1
                    observations += len(frames)
                if scenario['group'] != 'domestic':
                    diagnostic = bridge.control(scenario, cases, start=previous.THROUGH, halt=end,
                                                prior=previous.THROUGH, through=end, profile=profile,
                                                replay_context=lambda _: nullcontext())
                    if diagnostic is not None:
                        controls.append(diagnostic)
        finally:
            work.current.reset(token)
    if json.loads(work.encode(controls)) != report['controls']:
        raise ValueError('Short opening-halt controls differ from the daily replay')
    return dict(windows=windows, closingObservations=observations)


def comparison_sources(folder, defaults, notice_refresh, provider, status, observed):
    path = folder.resolve()
    if folder.is_symlink():
        raise ValueError('Use the sealed comparison directory directly')
    verify_bundle(path)
    comparison = safe_path(path, 'comparison.json')
    manifest_path = safe_path(path, 'manifest.json')
    comparison_digest = sha(manifest_path)
    manifest = read(manifest_path)
    if set(manifest) != {'comparison.json', 'change.json'}:
        raise ValueError('Unexpected isolated comparison file set')
    metadata = read(safe_path(path, 'change.json'))
    cutoff = instant(metadata['observedAt'])
    identity = ('through', 'registration', 'sourceRegisterManifestSha256', 'candidateManifestSha256',
                'historicalSessionCount', 'researchAdmission', 'replayVersionPublished')
    if (metadata['state'] != 'isolated_comparison_prepared' or not instant(status['registration']['readyAt']) <= cutoff <= observed
            or any(metadata[key] != status[key] for key in identity)):
        raise ValueError('The isolated comparison does not belong to this candidate and cutoff')

    scope, metrics, defaults_digest = isolated_defaults(defaults, provider, status, cutoff)
    notice_digest = notice_refresh_digest(notice_refresh, status, cutoff)
    if (metadata['defaultsManifestSha256'] != defaults_digest or metadata['noticeRefreshManifestSha256'] != notice_digest
            or metadata['comparisonSha256'] != manifest['comparison.json'] or sha(manifest_path) != comparison_digest):
        raise ValueError('The isolated comparison, defaults or post-registration notices differ')
    comparison_body = comparison.read_bytes()
    if sha256(comparison_body).hexdigest() != manifest['comparison.json']:
        raise ValueError('The comparison changed before replay verification')
    report = json.loads(comparison_body)
    comparison_scope(report, metadata, status['through'], metrics)
    maturity_replay = verify_maturity_paths(report, provider, scope)
    return defaults_digest, notice_digest, comparison_digest, maturity_replay


def runtime_payload(folder, expected_manifest, names):
    path = folder.resolve()
    manifest_path = safe_path(path, 'manifest.json')
    if sha(manifest_path) != expected_manifest:
        raise ValueError('A source manifest changed before release staging')
    manifest = read(manifest_path)
    files = {}
    for name in names:
        body = safe_path(path, name).read_bytes()
        if sha256(body).hexdigest() != manifest[name]:
            raise ValueError('A runtime file changed before release staging: ' + name)
        files[name] = body
    if sha(manifest_path) != expected_manifest:
        raise ValueError('A source manifest changed during release staging')
    return files


def prepare_release(output, candidate, defaults, notice_refresh, comparison, observed):
    destination = output.resolve()
    if (output.is_symlink() or destination.exists() or destination.is_relative_to(ROOT)
            or ROOT.is_relative_to(destination)):
        raise ValueError('Use a new release directory outside the source project')
    status, provider = prepare_provider(candidate, observed)
    if provider is None:
        return status
    missing = [name for name, path in (('defaults', defaults), ('noticeRefresh', notice_refresh), ('comparison', comparison))
               if path is None]
    if missing:
        return dict(status, state='awaiting_release_inputs', missing=missing)

    defaults_digest, notice_digest, comparison_digest, maturity_replay = comparison_sources(
        comparison, defaults, notice_refresh, provider, status, observed)
    files = runtime_payload(defaults, defaults_digest, STABLE_REPORTS)
    files.update(runtime_payload(comparison, comparison_digest, ('comparison.json',)))
    through = status['through']
    result = dict(schemaVersion=1, state='isolated_release_prepared', profile=f'verified-{through}', through=through,
                  registration={key: status['registration'][key] for key in ('receipt', 'readyAt')},
                  sourceRegisterManifestSha256=status['sourceRegisterManifestSha256'],
                  candidateManifestSha256=status['candidateManifestSha256'], defaultsManifestSha256=defaults_digest,
                  noticeRefreshManifestSha256=notice_digest, comparisonManifestSha256=comparison_digest,
                  maturityReplay=maturity_replay,
                  observedAt=observed.isoformat(), researchAdmission=False, replayVersionPublished=False,
                  runtimeFileSha256={name: sha256(body).hexdigest() for name, body in files.items()})

    destination.parent.mkdir(parents=True, exist_ok=True)
    with lock(destination.parent / ('.' + destination.name + '.lock')):
        if destination.exists():
            raise ValueError('The release directory already exists')
        with TemporaryDirectory(prefix='etf-isolated-release-', dir=destination.parent) as temporary:
            stage = Path(temporary) / 'release'
            stage.mkdir()
            for name, body in files.items():
                (stage / name).write_bytes(body)
            create(stage / 'release.json', result)
            seal(stage)
            verify_bundle(stage)
            if set(read(stage / 'manifest.json')) != RELEASE_FILES or destination.exists():
                raise ValueError('The staged release contents or destination changed')
            stage.rename(destination)
            sync_dir(destination.parent)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--defaults', type=Path)
    parser.add_argument('--notice-refresh', type=Path)
    parser.add_argument('--comparison', type=Path)
    parser.add_argument('--as-of', type=instant, default=clock())
    args = parser.parse_args()
    result = prepare_release(args.output, args.candidate, args.defaults, args.notice_refresh, args.comparison, args.as_of)
    print(work.encode(result).decode())


if __name__ == '__main__':
    main()
