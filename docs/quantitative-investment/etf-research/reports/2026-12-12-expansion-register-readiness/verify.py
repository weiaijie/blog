"""Replay official directory responses and the sealed prerequisites for December 11."""

import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from collect_etf_expansion import successful
from etf_expansion_close_notices import catalog_check
from etf_research.publication import encoded, read
from verify_dec11_replay_inputs import audit
from verify_etf_expansion_close import verify_registration


FOLDER = Path(__file__).resolve().parent
BUNDLE = 'successful-catalogs.zip'
ORIGINAL = 'catalog-probe'
CORRECTED = 'cninfo-replay-corrected'
FAILED = 'catalog_159920.body'
CODES = {'510300', '513500', '159920', '511010', '513100', '513180'}
SCOPE = (date(2026, 12, 11), date(2026, 12, 14))


def digest(raw):
    return sha256(raw).hexdigest()


def catalogs(root, folder):
    history = read(root/'reports/2026-12-11-etf-preregister-readback/verification.json')['catalogs']
    archive_path = folder/BUNDLE
    capture, failure, manifests = {}, None, {}
    with ZipFile(archive_path) as archive:
        members = archive.namelist()
        if len(members) != len(set(members)) or any(name.split('/')[0] not in (ORIGINAL, CORRECTED)
                                                   or len(name.split('/')) != 2 for name in members):
            raise ValueError('Unexpected evidence archive membership')
        for stage in (ORIGINAL, CORRECTED):
            prefix = stage + '/'
            manifest_raw = archive.read(prefix + 'manifest.json')
            manifests[stage] = digest(manifest_raw)
            manifest = json.loads(manifest_raw)
            missing = {FAILED} if stage == ORIGINAL else set()
            available = {name.removeprefix(prefix) for name in members if name.startswith(prefix)}
            expected = (set(manifest) - missing) | {'manifest.json'}
            if available != expected:
                raise ValueError('The public evidence member set differs')
            for name in available - {'manifest.json'}:
                if digest(archive.read(prefix + name)) != manifest[name]:
                    raise ValueError('Official response or request metadata digest differs')
            for request in json.loads(archive.read(prefix + 'requests.json')):
                name = request['name'] + '.body'
                code = request['name'].removeprefix('catalog_')
                if code not in CODES or manifest[name] != request['sha256']:
                    raise ValueError('The announced raw body does not match the request receipt')
                if name in missing:
                    if code != '159920' or request['status'] != 500 or 'post' in request:
                        raise ValueError('The retained unsuccessful method control differs')
                    failure = dict(code=code, method='GET', httpStatus=500,
                                   requestedAt=request['requested_at_utc'], bodySha256=request['sha256'],
                                   bodyPublished=False)
                    continue
                body = archive.read(prefix + name)
                if code in capture or len(body) != request['bytes'] or not successful(request):
                    raise ValueError('Official response was unsuccessful, repeated or truncated')
                if code == '159920' and (stage != CORRECTED or request['post'] != request['scope']['post']):
                    raise ValueError('The Shenzhen announcement control must use its recorded POST')
                result = catalog_check(request['scope'], body, code, *SCOPE)
                if result['status'] != 'complete' or result['rows'] != history[code]['rows']:
                    raise ValueError('A changed or incomplete official directory needs a separate review')
                capture[code] = dict(method='POST' if 'post' in request else 'GET', httpStatus=request['status'],
                                     requestedAt=request['requested_at_utc'], bodySha256=request['sha256'],
                                     matchedEarlierRows=True, noticeCount=result['count'])
    if set(capture) != CODES or failure is None:
        raise ValueError('Official directory coverage is incomplete')
    return dict(dateRange=[str(day) for day in SCOPE], evidenceSha256=digest(archive_path.read_bytes()),
                manifestSha256=manifests, officialCatalogs=capture, priorWrongMethod=failure)


def audit_prerequisites(root, folder):
    prior_bundle = root/'reports/2026-12-11-expansion-register-v2/register-2026-12-10-v2'
    previous = verify_registration(root, prior_bundle)
    if (previous['scheduled'] or previous['sourceRequests'] != 3 or previous['allRegisterRows'] != 85
            or previous['coveredFundIntervals']['159920'] is not None):
        raise ValueError('The manual prior-day positive control lost its bounds')
    required = root/'reports/2026-12-11-replay-input-check/readiness.json'
    candidate = audit()
    rebuilt = encoded(candidate)
    if rebuilt != required.read_bytes() or candidate['registration'] is not None:
        raise ValueError('Original pre-registration controls changed')
    return dict(announcementReview=catalogs(root, folder),
                verifiedInputsSha256=digest(rebuilt),
                historicalPositiveControl=dict(
                    day=previous['day'], scheduled=previous['scheduled'], requests=previous['sourceRequests'],
                    allShanghaiRows=previous['allRegisterRows'], scope=previous['registrationChecks'],
                    receiptSha256=previous['receiptManifestSha256']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=FOLDER.parents[1])
    parser.add_argument('--folder', type=Path, default=FOLDER)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = audit_prerequisites(args.project, args.folder)
    if args.check:
        expected = read(args.folder/'verification.json')['reproduced']
        if result != expected:
            raise ValueError('Archived evidence replay differs from the recorded result')
        print('PASS: six official catalogs, the retained method failure, the prior registration, and four-ETF inputs')
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
