"""Prepare an offline, matched-window comparison for the formally collected December 11 candidate."""

import argparse
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import dec10_change as bridge
import dec10_market_data as previous
import interactive_backtest as work
from etf_expansion_day import NOTICE_REVIEW, NOTICE_SHA, checked_json
from etf_research.policy_events import instant
from etf_research.publication import create, lock, read, seal, sha, sync_dir, verify_bundle
from prepare_etf_v9_defaults import BUILD_FILES, check_defaults, isolated_inputs
from prepare_etf_v9_provider import ROOT, clock, prepare_provider
from research_profile import DEC10


def isolated_defaults(folder, provider, proof, observed):
    path = folder.resolve()
    if folder.is_symlink() or path.is_relative_to(ROOT) or ROOT.is_relative_to(path):
        raise ValueError('Use a sealed defaults directory outside the source project')
    verify_bundle(path)
    if set(read(path / 'manifest.json')) != BUILD_FILES | {'defaults.json'}:
        raise ValueError('Isolated defaults file set differs')
    record = read(path / 'defaults.json')
    scope = f'isolated-{provider.THROUGH}-{proof["candidateManifestSha256"]}'
    identity = ('through', 'registration', 'sourceRegisterManifestSha256', 'candidateManifestSha256',
                'historicalSessionCount', 'researchAdmission', 'replayVersionPublished')
    if (record['state'] != 'isolated_defaults_prepared' or record['isolatedProfile'] != scope
            or any(record[key] != proof[key] for key in identity)
            or not instant(proof['registration']['readyAt']) <= instant(record['observedAt']) <= observed):
        raise ValueError('Isolated defaults do not belong to this sealed candidate and cutoff')
    hashes = check_defaults(path, scope, str(provider.THROUGH), sealed=True)
    _, audit, (_, volume_checks) = provider.admitted()
    if (hashes != record['deterministicFiles'] or (path / 'admission.json').read_bytes() != work.encode(audit)
            or (path / 'volume.json').read_bytes() != work.encode(volume_checks)):
        raise ValueError('Default metrics, candidate or volume bytes differ')
    methods = read(path / 'default-methods.json')
    technical = read(path / 'default-technical.json')
    return scope, bridge.default_metrics(methods, technical), sha(path / 'manifest.json')


def reviewed_halts(audit):
    report = checked_json(ROOT, NOTICE_REVIEW, NOTICE_SHA)
    comparison = report['actualScheduledComparison']
    if (report['day'] != audit['through'] or comparison['requiresNewBodyReview'] is not False
            or comparison['actualRunManifestSha256'] != audit['close']['receiptManifestSha256']
            or comparison['actualReadyAtUtc'] != audit['close']['readyAt']):
        raise ValueError('Opening suspension notices differ from the sealed closing receipt')
    results = []
    for item in report['notices']:
        halt = item['announcedSecondaryOpeningHalt']
        if item['code'] not in audit['replayOpeningBlocked'] or halt is None:
            continue
        if (halt['day'], halt['start'], halt['end'], halt['explicitResumeAt']) != (
            audit['through'], 'opening', '10:30', '10:30',
        ):
            raise ValueError('Cannot establish the same opening suspension interval')
        results.append(dict(symbol=item['code'], date=halt['day'], title=item['title'],
                            kind='opening_halt_until_10:30', url=item['url'], sha256=item['bodySha256']))
    if sorted(item['symbol'] for item in results) != audit['replayOpeningBlocked']:
        raise ValueError('Opening orders cannot be attributed to the reviewed notices')
    return results


def notice_refresh_digest(folder, status, observed):
    from verify_etf_v9_announcement_refresh import check_candidate_binding, verify

    if folder.is_symlink():
        raise ValueError('Use the sealed announcement refresh directory directly')
    path = folder.resolve()
    manifest = sha(path / 'manifest.json')
    report = verify(ROOT, path)
    if instant(report['readyAt']) > observed or sha(path / 'manifest.json') != manifest:
        raise ValueError('The post-registration notice refresh is after the cutoff or changed during verification')
    check_candidate_binding(report, status)
    return manifest


def candidate_comparison(provider, next_scope, home_after):
    next_profile = f'verified-{provider.THROUGH}'

    @contextmanager
    def replay_context(profile):
        if profile != next_profile:
            raise ValueError('Unexpected profile during the isolated comparison')
        with isolated_inputs(provider, next_scope):
            token = work.current.set(next_scope)
            try:
                yield
            finally:
                work.current.reset(token)

    _, audit, _ = provider.admitted()
    notices = reviewed_halts(audit)
    notes = [*bridge.NOTES[:3],
             '条件对照只放开12月11日标普开盘临停，仍按当日日线开盘价模拟。该价格可能来自复牌后，实际可成交价及数量未知。']
    return bridge.build_comparison(previous, provider, DEC10, next_profile, bridge.metrics_for_home(DEC10), home_after,
                                   notices=notices, notes=notes, replay_context=replay_context, include_drawdown=True)


def prepare_change(output, candidate, defaults, observed, *, notice_refresh=None):
    destination = output.resolve()
    if (output.is_symlink() or destination.exists() or destination.is_relative_to(ROOT)
            or ROOT.is_relative_to(destination)):
        raise ValueError('Use a new comparison directory outside the source project')
    status, provider = prepare_provider(candidate, observed)
    if provider is None:
        return status
    if defaults is None:
        return dict(status, state='awaiting_isolated_defaults')

    scope, metrics, defaults_digest = isolated_defaults(defaults, provider, status, observed)
    if notice_refresh is None:
        return dict(status, state='awaiting_post_registration_notice_refresh', defaultsManifestSha256=defaults_digest)
    notice_digest = notice_refresh_digest(notice_refresh, status, observed)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with lock(destination.parent / ('.' + destination.name + '.lock')):
        if destination.exists():
            raise ValueError('The comparison directory already exists')
        comparison = candidate_comparison(provider, scope, metrics)
        with TemporaryDirectory(prefix='etf-isolated-comparison-', dir=destination.parent) as temporary:
            stage = Path(temporary) / 'change'
            stage.mkdir()
            (stage / 'comparison.json').write_bytes(work.encode(comparison))
            result = dict(status, state='isolated_comparison_prepared', defaultsManifestSha256=defaults_digest,
                          noticeRefreshManifestSha256=notice_digest,
                          comparisonSha256=sha(stage / 'comparison.json'), scenarioCount=len(comparison['scenarios']),
                          maturityCount=sum(period['addedMaturities'] for scenario in comparison['scenarios']
                                            for period in scenario['periods'].values()),
                          newHaltBlockedOrders=sum(row['newHaltBlockedOrders'] for row in comparison['scenarios']),
                          shortControls=len(comparison['controls']))
            create(stage / 'change.json', result)
            seal(stage)
            verify_bundle(stage)
            if destination.exists():
                raise ValueError('The comparison directory appeared during sealing')
            stage.rename(destination)
            sync_dir(destination.parent)
    return result


def reproduce_v8():
    result = bridge.build()
    regenerated = work.encode(result)
    if regenerated != bridge.REPORT.read_bytes() or work.encode(bridge.report()) != regenerated:
        raise ValueError('The rebuilt v7 to v8 comparison differs from the published archive')
    return dict(state='published_v8_comparison_reproduced', prior=bridge.PRIOR, through=bridge.THROUGH,
                comparisonSha256=bridge.REPORT_SHA, scenarios=len(result['scenarios']),
                addedMaturities=sum(period['addedMaturities'] for scenario in result['scenarios']
                                    for period in scenario['periods'].values()))


def reproduce_v8_drawdowns():
    comparison = bridge.build(include_drawdown=True)
    windows = {}
    for scenario in comparison['scenarios']:
        for period in scenario['periods'].values():
            for window in period['newWindows']:
                risk = window.pop('drawdown')
                windows[window['case']] = {key: window[key] for key in ('start', 'end', 'years', 'pnl')}
                windows[window['case']].update(risk)
    if work.encode(comparison) != bridge.REPORT.read_bytes() or len(windows) != 22:
        raise ValueError('The drawdown windows do not match the 22 published maturities')
    return dict(schemaVersion=1, comparisonSha256=bridge.REPORT_SHA, through=bridge.THROUGH,
                windows=windows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify-v8', action='store_true')
    mode.add_argument('--v8-drawdowns', type=Path, metavar='NEW_JSON')
    mode.add_argument('--output', type=Path)
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--defaults', type=Path)
    parser.add_argument('--notice-refresh', type=Path)
    parser.add_argument('--as-of', type=instant, default=clock())
    args = parser.parse_args()
    if args.output is None and any(path is not None for path in (args.candidate, args.defaults, args.notice_refresh)):
        parser.error('Candidate inputs are only valid with --output')
    if args.v8_drawdowns is not None:
        body = work.encode(reproduce_v8_drawdowns())
        with args.v8_drawdowns.open('xb') as output:
            output.write(body)
        return
    result = (reproduce_v8() if args.verify_v8
              else prepare_change(args.output, args.candidate, args.defaults, args.as_of,
                                  notice_refresh=args.notice_refresh))
    print(work.encode(result).decode())


if __name__ == '__main__':
    main()
