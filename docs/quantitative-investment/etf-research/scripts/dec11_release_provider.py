"""Serve the approved December 11 replay only from its exact sealed runtime package."""
import argparse
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
from types import SimpleNamespace

import dec10_market_data
import dec11_market_data
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha, verify_bundle
from interactive_backtest import encode
from prepare_etf_v9_change import reviewed_halts
from prepare_etf_v9_release import RUNTIME_FILES, comparison_scope, runtime_payload, verify_maturity_paths
from prepare_etf_v9_provider import RECEIPT_ID, ROOT, THROUGH, clock
from research_profile import DEC11, DEC11_RELEASE_CONFIG
from verify_etf_v9_announcement_refresh import check_candidate_binding, verify


REPORTS = {'method-windows': 'default-methods.json', 'technical-factors': 'default-technical.json'}
MEMBERS = set(RUNTIME_FILES)
DIGEST = re.compile(r'[a-f0-9]{64}')


@dataclass(frozen=True)
class RuntimeRelease:
    inputs: tuple
    reports: dict


def sealed_folder(root, relative):
    if not relative.startswith(('reports/', 'data/snapshots/')):
        raise ValueError('v9 runtime evidence must reside in the project archives')
    folder = safe_path(root, relative)
    verify_bundle(folder)
    return folder


def verify_release(root, marker, observed, *, verify_replay=False):
    if marker['schemaVersion'] != 1 or marker['profile'] != DEC11 or observed.utcoffset() is None:
        raise ValueError('Unexpected v9 runtime marker or cutoff')
    folder = sealed_folder(root, marker['releaseDirectory'])
    manifest_digest = sha(folder / 'manifest.json')
    if manifest_digest != marker['releaseManifestSha256']:
        raise ValueError('v9 runtime package differs from the approved manifest')
    manifest = read(folder / 'manifest.json')
    if set(manifest) != MEMBERS | {'release.json'}:
        raise ValueError('Unexpected sealed v9 release artifact set')
    payloads = runtime_payload(folder, manifest_digest, sorted(manifest))
    release = json.loads(payloads.pop('release.json'))
    fields = ('candidateManifestSha256', 'sourceRegisterManifestSha256', 'defaultsManifestSha256',
              'noticeRefreshManifestSha256', 'comparisonManifestSha256')
    if (release['schemaVersion'] != 1
            or release['state'] != 'isolated_release_prepared' or release['profile'] != DEC11
            or release['through'] != str(THROUGH) or release['researchAdmission'] is not False
            or release['replayVersionPublished'] is not False
            or release['runtimeFileSha256'] != {name: manifest[name] for name in MEMBERS}
            or any(not DIGEST.fullmatch(release[key]) for key in fields)):
        raise ValueError('Unexpected sealed v9 release identity or artifact set')
    assembled = instant(release['observedAt'])
    register = release['registration']
    registered_at = instant(register['readyAt'])
    if not registered_at <= assembled <= observed or not RECEIPT_ID.fullmatch(register['receipt']):
        raise ValueError('v9 runtime package was assembled outside the verified evidence interval')
    registration = safe_path(root, 'data/snapshots/' + register['receipt'])
    inputs, audit, volumes = dec11_market_data.admitted(registration)
    official = audit['registration']
    if (registered_at != instant(official['readyAt'])
            or official['receiptManifestSha256'] != release['sourceRegisterManifestSha256']
            or payloads.pop('admission.json') != encode(audit)
            or payloads.pop('volume.json') != encode(volumes[1])):
        raise ValueError('The v9 runtime artifacts do not reproduce from the official registration')
    refreshed = sealed_folder(root, marker['noticeRefreshDirectory'])
    notice = verify(root, refreshed)
    if notice.get('postRegistrationNoticeGate') is not True:
        raise ValueError('The v9 runtime package lacks post-registration notice evidence')
    if (sha(refreshed / 'manifest.json') != release['noticeRefreshManifestSha256']
            or instant(notice['readyAt']) > assembled):
        raise ValueError('The v9 runtime package differs from the bound notice refresh')
    bound = check_candidate_binding(notice, dict(
        state='isolated_provider_ready', through=str(THROUGH), registration=register,
        sourceRegisterManifestSha256=release['sourceRegisterManifestSha256'],
        candidateManifestSha256=release['candidateManifestSha256'],
    ))
    if not bound['candidateNoticesBound']:
        raise ValueError('The v9 runtime package lacks post-registration notice evidence')
    validate_reports(payloads, release)
    if verify_replay:
        comparison = json.loads(payloads['comparison.json'])
        if comparison['haltNotices'] != reviewed_halts(audit):
            raise ValueError('The v9 comparison opening halt notice differs from its verified source')
        provider = SimpleNamespace(THROUGH=THROUGH, admitted=lambda: (inputs, audit, volumes))
        scope = f'isolated-{THROUGH}-{release["candidateManifestSha256"]}'
        if verify_maturity_paths(comparison, provider, scope) != release['maturityReplay']:
            raise ValueError('The approved v9 replay counts differ from the archived package')
    if sha(folder / 'manifest.json') != manifest_digest:
        raise ValueError('The v9 runtime manifest changed during verification')
    evidence = dict(audit, researchAdmission=True, replayVersionPublished=True,
                    noticeRefreshManifestSha256=release['noticeRefreshManifestSha256'],
                    runtimeReleaseManifestSha256=manifest_digest)
    return RuntimeRelease((inputs, evidence, volumes), payloads)


def validate_reports(payloads, release):
    from dec10_change import default_metrics
    from prepare_etf_v9_defaults import DEFAULT_REPORTS

    through = str(THROUGH)
    isolated = f'isolated-{through}-{release["candidateManifestSha256"]}'
    defaults_by_file = {}
    for filename, defaults in DEFAULT_REPORTS.items():
        report = json.loads(payloads[filename])
        if (report['dataVersion'] != isolated or report['admittedThrough'] != through
                or report['lastSession'] != through or report['parameters'] != dict(defaults, end=through)):
            raise ValueError('The v9 default does not match its research scope: ' + filename)
        defaults_by_file[filename] = report
    comparison = json.loads(payloads['comparison.json'])
    metrics = default_metrics(defaults_by_file['default-methods.json'], defaults_by_file['default-technical.json'])
    summary = dict(scenarioCount=11, maturityCount=22, shortControls=2,
                   newHaltBlockedOrders=sum(row['newHaltBlockedOrders'] for row in comparison['scenarios']))
    comparison_scope(comparison, summary, through, metrics)
    proof = release.get('maturityReplay')
    if (not isinstance(proof, dict) or proof.get('windows') != summary['maturityCount']
            or type(proof.get('closingObservations')) is not int
            or proof['closingObservations'] < 2 * summary['maturityCount']):
        raise ValueError('The v9 release lacks its complete daily maturity replay receipt')


@lru_cache(maxsize=1)
def runtime():
    return verify_release(ROOT, read(safe_path(ROOT, DEC11_RELEASE_CONFIG)), clock())


def admitted():
    return runtime().inputs


def default_report(operation, params):
    report = json.loads(runtime().reports[REPORTS[operation]])
    if report['parameters'] != params:
        raise ValueError('The requested v9 parameters differ from the archived default')
    return dict(report, dataVersion=DEC11)


def report():
    return json.loads(runtime().reports['comparison.json'])


def detail(query):
    from data_change_report import case_detail

    return case_detail(query, report(), dec10_market_data.THROUGH, THROUGH)


def stage_marker(release_directory, notice_directory, output):
    destination = output.resolve()
    if destination.exists() or destination.is_relative_to(ROOT) or ROOT.is_relative_to(destination):
        raise ValueError('Stage the verified marker at a new path outside the runtime project')
    folder = safe_path(ROOT, release_directory)
    marker = dict(schemaVersion=1, profile=DEC11, releaseDirectory=release_directory,
                  noticeRefreshDirectory=notice_directory, releaseManifestSha256=sha(folder / 'manifest.json'))
    verify_release(ROOT, marker, clock(), verify_replay=True)
    create(destination, marker)
    return marker


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--stage-marker', type=Path)
    mode.add_argument('--admission', type=Path, help='Save the verified runtime admission used by the readback command')
    parser.add_argument('--release-directory')
    parser.add_argument('--notice-refresh-directory')
    args = parser.parse_args()
    if args.stage_marker:
        if not args.release_directory or not args.notice_refresh_directory:
            parser.error('--stage-marker requires both archived evidence directories')
        stage_marker(args.release_directory, args.notice_refresh_directory, args.stage_marker)
    else:
        if args.release_directory or args.notice_refresh_directory:
            parser.error('Archived evidence directories apply only to --stage-marker')
        create(args.admission, admitted()[1])
