"""Verify versioned historical admissions against the recorded live options response."""
import argparse
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener

from etf_research.admission import completed_date, sessions_between
from etf_research.evidence_archive import publish_archive_bytes, safe_path
from etf_research.exchange_calendar import calendar_at
from etf_research.policy_events import instant
from etf_research.publication import create, read, seal, sync_dir, verify_bundle
from research_profile import API_VERSIONS, DEC09, DEC10, DEC11


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = 'config/etf_expansion_releases.json'
PRODUCTION_BASE = 'http://10.1.1.120:18766'
LEGACY_ADMISSIONS = {
    DEC09: '4aba0432fe8246c4b06ecfc553a8327e9b7c00bcf45b702dbd5b660646f4845f',
    DEC10: '8a41d00fa8e09b254d098d1dd9c23cc1e6ed472314e25713ac8b582dce544988',
}
LEGACY_RECEIPT_SHA = '3d04ee70d714d29394b8be46ac233e24409fd466d29b4b85fe6073f451d11091'
DIGEST = re.compile(r'[a-f0-9]{64}')
RUNTIME_RELEASE_DIGEST = 'runtimeReleaseManifestSha256'


def iso_day(value):
    normalized = date.fromisoformat(value)
    if value != normalized.isoformat():
        raise ValueError('Expected a historical session in YYYY-MM-DD form')
    return normalized


def session_dates(values):
    if not isinstance(values, list) or not values:
        raise ValueError('A release needs a nonempty added-session list')
    dates = [iso_day(value) for value in values]
    if dates != sorted(set(dates)):
        raise ValueError('Added sessions must be unique and ascending')
    return dates


def digest(body):
    return sha256(body).hexdigest()


def verified_blob(root, path, expected):
    if not isinstance(path, str) or not path.startswith('reports/'):
        raise ValueError('ETF release evidence must be under reports')
    body = safe_path(root, path).read_bytes()
    if digest(body) != expected:
        raise ValueError('ETF release evidence digest differs: ' + path)
    return body


def evidence_hash(report):
    return digest(json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())


def runtime_release_digest(report, profile):
    if profile != DEC11:
        return None
    value = report.get(RUNTIME_RELEASE_DIGEST)
    if not isinstance(value, str) or not DIGEST.fullmatch(value):
        raise ValueError('v9 admission requires the verified runtime release manifest digest')
    return value


def release_scope(report, profile):
    dates = session_dates(report['addedSessions'])
    through = iso_day(report['through'])
    funds = sorted(report['unchangedOverlap'])
    if (profile != 'verified-' + str(through) or through != dates[-1] or not funds
            or any(re.fullmatch('[0-9]{6}', code) is None for code in funds)):
        raise ValueError('ETF admission scope does not match its historical profile')
    if profile in LEGACY_ADMISSIONS:
        if evidence_hash(report) != LEGACY_ADMISSIONS[profile]:
            raise ValueError('The earlier ETF releases must retain their original admission report')
    elif report.get('researchAdmission') is not True or report.get('replayVersionPublished') is not True:
        raise ValueError('A candidate report cannot be used for ETF publication')
    runtime_release_digest(report, profile)
    return dates, funds


def check_calendar(root, report, dates, observed):
    if dates[-1] > completed_date(observed):
        raise ValueError('Cannot record a future session as a verified release')
    begin = iso_day(report['priorThrough']) + timedelta(days=1)
    allowed = sessions_between(calendar_at(root, observed).ranges, begin, dates[-1])
    if tuple(dates) != allowed:
        raise ValueError('ETF added sessions do not match the verified exchange calendar')


def check_response(body, report, profile, funds):
    options = json.loads(body)
    evidence = options['evidence']
    runtime_digest = runtime_release_digest(report, profile)
    if runtime_digest is not None and (not isinstance(evidence, dict) or evidence.get(RUNTIME_RELEASE_DIGEST) != runtime_digest):
        raise ValueError('Live v9 options identify a different runtime release manifest')
    if (options['dataVersion'] != profile or options['last'] != report['through']
            or sorted(options['symbols']) != funds
            or evidence_hash(evidence) != evidence_hash(report)):
        raise ValueError('Live ETF options do not match the reviewed admission report')


def registry_sessions(registry):
    if registry['schemaVersion'] != 1:
        raise ValueError('Unknown ETF release registry version')
    days = {}
    previous = None
    for release in registry['releases']:
        when = instant(release['observedAt'])
        sessions = session_dates(release['addedSessions'])
        if (previous is not None and when <= previous) or any(day in days for day in sessions):
            raise ValueError('ETF release chronology or added sessions overlap')
        if sessions[-1] > completed_date(when):
            raise ValueError('ETF release includes a session not yet completed at readback')
        days.update((day, (when, release)) for day in sessions)
        previous = when
    return days


def registered_release(root, day, observed):
    requested = iso_day(day)
    registry = read(safe_path(root, REGISTRY))
    entry = registry_sessions(registry).get(requested)
    return entry[1] if entry is not None and entry[0] <= observed else None


def check_receipt(root, report, receipt, profile):
    if profile not in API_VERSIONS:
        raise ValueError('ETF release profile is not served')
    endpoint = '/api/' + API_VERSIONS[profile] + '/backtest/options'
    dates, funds = release_scope(report, profile)
    runtime_digest = runtime_release_digest(report, profile)
    if runtime_digest is not None and receipt.get(RUNTIME_RELEASE_DIGEST) != runtime_digest:
        raise ValueError('v9 production readback identifies a different runtime release manifest')
    if (receipt['source'] != endpoint or receipt['httpStatus'] != 200
            or receipt['through'] != report['through'] or receipt['profile'] != profile
            or receipt['addedSessions'] != report['addedSessions'] or receipt['fundCodes'] != funds
            or receipt['evidenceSha256'] != evidence_hash(report)
            or not DIGEST.fullmatch(receipt['bodySha256'])):
        raise ValueError('ETF historical admission and its production proof differ')
    check_calendar(root, report, dates, instant(receipt['observedAt']))
    return funds


def published_admission(root, day, observed):
    release = registered_release(root, day, observed)
    if release is None:
        return None
    profile = release['profile']
    if profile not in API_VERSIONS:
        raise ValueError('ETF release profile is not served')
    report = json.loads(verified_blob(root, release['admissionFile'], release['admissionSha256']))
    receipt = json.loads(verified_blob(root, release['readbackFile'], release['readbackSha256']))
    if (release['addedSessions'] != report['addedSessions'] or day not in report['addedSessions']
            or instant(receipt['observedAt']) != instant(release['observedAt'])):
        raise ValueError('ETF historical admission and its production proof differ')
    funds = check_receipt(root, report, receipt, profile)
    runtime_digest = runtime_release_digest(report, profile)
    if runtime_digest is not None and release.get(RUNTIME_RELEASE_DIGEST) != runtime_digest:
        raise ValueError('v9 registry identifies a different runtime release manifest')
    prior_summary = (profile == DEC10 and release['readbackSha256'] == LEGACY_RECEIPT_SHA
                     and 'responseFile' not in release)
    if not prior_summary:
        if receipt.get('productionBase') != PRODUCTION_BASE:
            raise ValueError('ETF readback does not identify the production workbench')
        body = verified_blob(root, release['responseFile'], receipt['bodySha256'])
        check_response(body, report, profile, funds)
    result = dict(profile=profile, fundCodes=funds, observedAt=receipt['observedAt'],
                  sourceSha256=release['admissionSha256'], readbackSha256=release['readbackSha256'])
    if runtime_digest is not None:
        result[RUNTIME_RELEASE_DIGEST] = runtime_digest
    return result


def capture(profile, admission, output):
    report = read(admission)
    dates, funds = release_scope(report, profile)
    endpoint = '/api/' + API_VERSIONS[profile] + '/backtest/options'
    target = PRODUCTION_BASE + endpoint
    output = output.resolve()
    if output.exists() or output.is_relative_to(ROOT) or ROOT.is_relative_to(output):
        raise ValueError('Write the readback into a new directory outside the source project')
    with build_opener(ProxyHandler({})).open(target, timeout=15) as response:
        if response.status != 200 or response.geturl() != target:
            raise ValueError('Production ETF options response differs from the requested route')
        body = response.read()
    observed = datetime.now(timezone.utc)
    check_response(body, report, profile, funds)
    check_calendar(ROOT, report, dates, observed)
    receipt = dict(source=endpoint, productionBase=PRODUCTION_BASE, observedAt=observed.isoformat(),
                   httpStatus=200, profile=profile, through=report['through'],
                   addedSessions=report['addedSessions'], fundCodes=funds,
                   bodySha256=digest(body), evidenceSha256=evidence_hash(report))
    runtime_digest = runtime_release_digest(report, profile)
    if runtime_digest is not None:
        receipt[RUNTIME_RELEASE_DIGEST] = runtime_digest
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='etf-release-readback-', dir=output.parent) as parent:
        stage = Path(parent) / 'readback'
        create(stage / 'receipt.json', receipt)
        publish_archive_bytes(stage / 'response.body', body)
        seal(stage)
        verify_bundle(stage)
        if output.exists():
            raise ValueError('Readback destination appeared during verification')
        stage.rename(output)
        sync_dir(output.parent)
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', required=True, choices=API_VERSIONS)
    parser.add_argument('--admission', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    opts = parser.parse_args()
    print(json.dumps(capture(opts.profile, opts.admission, opts.output), ensure_ascii=False))
