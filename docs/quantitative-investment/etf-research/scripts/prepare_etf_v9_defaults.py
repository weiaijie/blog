"""Build and seal default comparisons solely in an isolated candidate directory."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import build_recent_results as builder
import factor_lab
import interactive_backtest as work
import method_windows
import recent_backtest as api
import research_profile as profile
import technical_factors
from etf_expansion_release import published_admission
from etf_research.policy_events import instant
from etf_research.publication import create, lock, read, seal, sha, sync_dir, verify_bundle
from prepare_etf_v9_provider import ROOT, clock, prepare_provider


DEFAULT_REPORTS = {
    'default-methods.json': method_windows.DEFAULTS,
    'default-technical.json': factor_lab.DEFAULTS,
}
STABLE_REPORTS = ('admission.json', 'volume.json', *DEFAULT_REPORTS)
BUILD_FILES = {*STABLE_REPORTS, 'default-timings.json'}


@contextmanager
def isolated_inputs(provider, scope):
    """Use the normal builder and cache paths within this offline invocation."""
    def provider_for(name):
        if name != scope:
            raise ValueError('Unexpected profile during the isolated defaults build')
        return provider

    @contextmanager
    def using_candidate(name):
        provider_for(name)
        token = profile.current.set(name)
        try:
            yield
        finally:
            profile.current.reset(token)

    with (patch.object(builder, 'using', using_candidate),
          patch.object(profile, 'using', using_candidate),
          patch.object(builder, 'data_module', provider_for),
          patch.object(work, 'data_module', provider_for),
          patch.object(technical_factors, 'data_module', provider_for)):
        yield


def check_defaults(folder, scope, through, *, sealed=False):
    files = {item.name for item in folder.iterdir()}
    expected = BUILD_FILES | {'defaults.json', 'manifest.json'} if sealed else BUILD_FILES
    if files != expected or any(not (folder / name).is_file() for name in files):
        raise ValueError('Incomplete default report build')
    for filename, defaults in DEFAULT_REPORTS.items():
        report = read(folder / filename)
        if (report['dataVersion'] != scope or report['admittedThrough'] != through
                or report['lastSession'] != through or report['parameters'] != dict(defaults, end=through)):
            raise ValueError('Default report profile, range or parameters differ: ' + filename)
    return {name: sha(folder / name) for name in STABLE_REPORTS}


def verify_v8_build(folder):
    through = '2026-12-10'
    outputs = check_defaults(folder, profile.DEC10, through)
    expected = {name: sha(api.DEC10_REPORT / name) for name in STABLE_REPORTS}
    readback = read(ROOT / 'reports/2026-12-11-expansion-admission-ledger/live-v8.json')
    release = published_admission(ROOT, through, instant(readback['observedAt']))
    options = api.options(profile.DEC10)
    response_sha = sha256(work.encode(options)).hexdigest()
    if (outputs != expected or options['last'] != through or readback['profile'] != profile.DEC10
            or readback['through'] != through or response_sha != readback['bodySha256']
            or release is None or release['sourceSha256'] != outputs['admission.json']
            or (folder / 'admission.json').read_bytes() != work.encode(options['evidence'])):
        raise ValueError('Regenerated v8 artifacts differ from the published Git release')
    for filename, digest in api.DEC10_ARCHIVES.values():
        if outputs[filename] != digest:
            raise ValueError('Regenerated default differs from the v8 API mapping: ' + filename)
    return dict(state='published_v8_defaults_reproduced', profile=profile.DEC10, through=through,
                deterministicFiles=outputs, productionOptionsSha256=response_sha)


def prepare_defaults(output, candidate, observed):
    destination = output.resolve()
    if (output.is_symlink() or destination.exists() or destination.is_relative_to(ROOT)
            or ROOT.is_relative_to(destination)):
        raise ValueError('Use a new defaults directory outside the source project')
    status, provider = prepare_provider(candidate, observed)
    if provider is None:
        return status

    through = str(provider.THROUGH)
    candidate_digest = status['candidateManifestSha256']
    scope = f'isolated-{through}-{candidate_digest}'
    _, candidate_audit, (_, candidate_volumes) = provider.admitted()
    if (status['researchAdmission'] is not False or status['replayVersionPublished'] is not False
            or candidate_audit['researchAdmission'] is not False
            or candidate_audit['replayVersionPublished'] is not False):
        raise ValueError('Only an isolated, unpublished candidate is permitted')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with lock(destination.parent / ('.' + destination.name + '.lock')):
        if destination.exists():
            raise ValueError('The defaults directory already exists')
        with TemporaryDirectory(prefix='etf-isolated-defaults-', dir=destination.parent) as temporary:
            stage = Path(temporary) / 'reports'
            with isolated_inputs(provider, scope):
                builder.build(stage, scope)
            hashes = check_defaults(stage, scope, through)
            if ((stage / 'admission.json').read_bytes() != work.encode(candidate_audit)
                    or (stage / 'volume.json').read_bytes() != work.encode(candidate_volumes)):
                raise ValueError('Default calculation uses evidence outside its sealed candidate')
            result = dict(status, state='isolated_defaults_prepared', isolatedProfile=scope,
                          deterministicFiles=hashes)
            create(stage / 'defaults.json', result)
            seal(stage)
            verify_bundle(stage)
            if destination.exists():
                raise ValueError('The defaults directory appeared during sealing')
            stage.rename(destination)
            sync_dir(destination.parent)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify-v8', type=Path, help='Check an independently built v8 output directory')
    mode.add_argument('--output', type=Path, help='New directory for the isolated candidate defaults')
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--as-of', type=instant, default=clock())
    args = parser.parse_args()
    if args.verify_v8 is not None and args.candidate is not None:
        parser.error('--candidate is only valid for an isolated output')
    result = (verify_v8_build(args.verify_v8) if args.verify_v8 is not None
              else prepare_defaults(args.output, args.candidate, args.as_of))
    print(work.encode(result).decode())


if __name__ == '__main__':
    main()
