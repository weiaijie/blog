"""Keep the December 11 notice catalogs and document bodies bound to their recheck clock."""
import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit

from collect_etf_expansion import ROOT, capture, clock, close_jobs, fund_universe, request, response_body, successful
from etf_expansion_close_notices import catalog_check
from etf_expansion_status import daily_status
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import create, read, seal, sha, verify_bundle
from verify_etf_expansion_close import checked_records, verify_registration


DAY = date(2026, 12, 11)
THROUGH = date(2026, 12, 14)
CODES = {'159920', '510300', '511010', '513100', '513180', '513500'}
CATALOG_BASELINE = 'reports/2026-12-11-etf-preregister-readback/verification.json'
CATALOG_SHA = '0e5479673f5c495b92633d33788e9d68c1db5f73f2e2ebf420e36bc61ef9c45e'
BODY_BASELINE = 'reports/2026-12-11-expansion-close-official-notices/scheduled-close-comparison.json'
BODY_SHA = 'd1a2b54e1aaacde8620d25224b355d479a9ee97f8b2fae22c509294cf7d2a680'
CAPTURE_STAGES = ('catalog_capture', 'catalog_verification', 'document_capture', 'refresh_verification')


def frozen(root):
    catalog, bodies = (safe_path(root, name) for name in (CATALOG_BASELINE, BODY_BASELINE))
    if sha(catalog) != CATALOG_SHA or sha(bodies) != BODY_SHA:
        raise ValueError('The exact prior ETF notice evidence is required')
    expected = {code: readout['rows'] for code, readout in read(catalog)['catalogs'].items()}
    known = {row['url']: row['bodySha256'] for row in read(bodies)['notices']}
    if set(expected) != CODES or set(known) != {row['url'] for rows in expected.values() for row in rows}:
        raise ValueError('The prior catalog and reviewed official bodies differ')
    return expected, known


def source_registration(root, observed):
    state = daily_status(root, DAY, observed)['phases']['register']
    if state['state'] != 'captured':
        return state, None
    folder = safe_path(root, 'data/snapshots/' + state['receipt'])
    proof = verify_registration(root, folder, require_scheduled=True)
    if (proof['day'] != DAY.isoformat() or proof['readyAt'] != state['readyAt']
            or proof['registrationChecks']['registrationVersion'] != 2
            or proof['scheduled'] is not True or instant(proof['readyAt']) > observed):
        raise ValueError('The official register differs from the sealed scheduled receipt')
    return state, dict(receipt=state['receipt'], readyAt=proof['readyAt'], manifestSha256=proof['receiptManifestSha256'])


def catalog_jobs(root):
    selected = [fund for fund in fund_universe(root) if fund['code'] in CODES]
    jobs = [job for job in close_jobs(selected, THROUGH, DAY) if job['name'].startswith('catalog_')]
    if {job['name'][8:] for job in jobs} != CODES:
        raise ValueError('The six official catalog requests are required')
    return jobs


def capture_rows(folder, jobs, start, end):
    verify_bundle(folder)
    records = checked_records(folder, jobs, read(folder / 'requests.json'), start, end)
    return {name: (row, response_body(folder, row)) for name, row in records.items()}


def metadata(row):
    return dict(httpStatus=row['status'], requestedAt=row['requested_at_utc'], responseSha256=row['sha256'])


def review_catalogs(rows, expected):
    all_urls = set()
    reports = {}
    for name, (row, body) in rows.items():
        code = name[8:]
        report = dict(metadata(row), state='unavailable')
        reports[code] = report
        if not successful(row):
            continue
        try:
            entries = catalog_check(row, body, code, DAY, THROUGH)['rows']
        except ValueError as error:
            report['reason'] = str(error)
            continue
        observed = {item['url']: item for item in entries}
        baseline = {item['url']: item for item in expected[code]}
        all_urls.update(observed)
        changes = dict(added=sorted(observed.keys() - baseline.keys()),
                       removed=sorted(baseline.keys() - observed.keys()),
                       updated=sorted(url for url in observed.keys() & baseline.keys() if observed[url] != baseline[url]))
        report.update(state='changed' if any(changes.values()) else 'unchanged', count=len(entries), **changes)
    return reports, all_urls


def body_jobs(urls):
    jobs = []
    for url in sorted(urls):
        host = urlsplit(url).netloc
        referer = 'https://www.cninfo.com.cn/' if host == 'static.cninfo.com.cn' else 'https://www.sse.com.cn/'
        jobs.append(request('document_' + sha256(url.encode()).hexdigest()[:24], url, referer))
    return jobs


def review_documents(rows, known):
    reports = {}
    for row, body in rows.values():
        url = row['url']
        if not successful(row) or not body.startswith(b'%PDF-'):
            state = 'unavailable'
        elif url not in known:
            state = 'new_document'
        elif row['sha256'] != known[url]:
            state = 'changed_body'
        else:
            state = 'unchanged'
        reports[url] = dict(metadata(row), state=state, previousSha256=known.get(url))
    return reports


def evaluate(root, folder, start, ready, registration):
    expected, known = frozen(root)
    catalogs, current_urls = review_catalogs(capture_rows(folder / 'catalogs', catalog_jobs(root), start, ready), expected)
    documents = review_documents(capture_rows(folder / 'documents', body_jobs(current_urls | known.keys()), start, ready), known)
    unchanged = all(row['state'] == 'unchanged' for row in (*catalogs.values(), *documents.values()))
    return dict(schemaVersion=1, marketDay=DAY.isoformat(), catalogThrough=THROUGH.isoformat(),
                startedAt=start.isoformat(), readyAt=ready.isoformat(), registration=registration,
                priorCatalogSha256=CATALOG_SHA, priorBodyReviewSha256=BODY_SHA, officialCatalogs=catalogs,
                documents=documents, state='unchanged' if unchanged else 'requires_review',
                postRegistrationNoticeGate=registration is not None and unchanged,
                researchAdmission=False, replayVersionPublished=False)


def failure_files(folder):
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob('*')
                  if path.is_file() and not (path.parent == folder and path.name in {'failure.json','manifest.json'}))


def seal_capture_failure(root, output, start, registration, stage, failure):
    reason = str(failure).replace(str(output), '.').replace(str(root.resolve()), '.') or type(failure).__name__
    report = dict(schemaVersion=1, marketDay=DAY.isoformat(), catalogThrough=THROUGH.isoformat(),
                  state='capture_failed', startedAt=start.isoformat(), failedAt=clock().isoformat(),
                  registration=registration, priorCatalogSha256=CATALOG_SHA, priorBodyReviewSha256=BODY_SHA,
                  failedStage=stage, errorType=type(failure).__name__, reason=reason,
                  retainedFiles=failure_files(output), postRegistrationNoticeGate=False,
                  researchAdmission=False, replayVersionPublished=False)
    create(output / 'failure.json', report)
    seal(output)
    verify_bundle(output)


def verify_capture_failure(root, folder):
    original = read(safe_path(folder, 'failure.json'))
    start, failed = (instant(original[key]) for key in ('startedAt', 'failedAt'))
    if ((folder / 'verification.json').exists() or not start <= failed <= clock()
            or original['schemaVersion'] != 1 or original['state'] != 'capture_failed'
            or original['marketDay'] != DAY.isoformat() or original['catalogThrough'] != THROUGH.isoformat()
            or original['priorCatalogSha256'] != CATALOG_SHA or original['priorBodyReviewSha256'] != BODY_SHA
            or original['failedStage'] not in CAPTURE_STAGES or not original['errorType'] or not original['reason']
            or original['retainedFiles'] != failure_files(folder)
            or any(original[key] is not False for key in (
                'postRegistrationNoticeGate','researchAdmission','replayVersionPublished',
            ))):
        raise ValueError('Invalid ETF notice capture failure identity')
    frozen(root)
    _, selected = source_registration(root, start)
    if selected != original['registration']:
        raise ValueError('ETF notice capture failure differs from its registration')
    return original


def collect(root, output, *, control=False):
    output = output.resolve()
    if output.exists() or output.is_relative_to(root) or root.is_relative_to(output):
        raise ValueError('Choose a new notice snapshot directory outside the project')
    started = clock()
    phase, register = source_registration(root, started)
    if (register is None) != control:
        if control:
            raise ValueError('The pre-registration control cannot be used after the scheduled receipt is ready')
        state = ('scheduled_registration_unavailable' if phase['state'] in ('failed', 'invalid_receipt', 'not_captured')
                 else 'awaiting_scheduled_registration')
        return dict(state=state, registration=phase, postRegistrationNoticeGate=False)
    expected, known = frozen(root)
    jobs = catalog_jobs(root)
    raw = output / 'catalogs'
    output.mkdir(parents=True, exist_ok=False)
    stage = 'catalog_capture'
    try:
        capture(jobs, raw)
        stage = 'catalog_verification'
        _, urls = review_catalogs(capture_rows(raw, jobs, started, clock()), expected)
        stage = 'document_capture'
        capture(body_jobs(urls | known.keys()), output / 'documents')
        stage = 'refresh_verification'
        report = evaluate(root, output, started, clock(), register)
    except Exception as failure:
        seal_capture_failure(root, output, started, register, stage, failure)
        raise
    create(output / 'verification.json', report)
    seal(output)
    verify_bundle(output)
    return report


def verify(root, folder):
    verify_bundle(folder)
    if (folder / 'failure.json').is_file():
        return verify_capture_failure(root, folder)
    original = read(safe_path(folder, 'verification.json'))
    start, ready = (instant(original[key]) for key in ('startedAt', 'readyAt'))
    if not start <= ready <= clock():
        raise ValueError('Notice availability is outside the observation clock')
    _, selected = source_registration(root, start)
    if selected != original['registration'] or evaluate(root, folder, start, ready, selected) != original:
        raise ValueError('ETF notice refresh differs from its registration or original responses')
    return original


def check_candidate_binding(report, candidate_status):
    register = report['registration']
    selected = candidate_status['registration']
    if (report['postRegistrationNoticeGate'] is not True or register is None
            or candidate_status['state'] != 'isolated_provider_ready'
            or candidate_status['through'] != report['marketDay']
            or candidate_status['sourceRegisterManifestSha256'] != register['manifestSha256']
            or any(selected[key] != register[key] for key in ('receipt', 'readyAt'))):
        raise ValueError('The notice check and candidate must use the same completed scheduled register')
    return dict(report, candidateManifestSha256=candidate_status['candidateManifestSha256'],
                candidateNoticesBound=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--output', type=Path)
    mode.add_argument('--verify', type=Path)
    parser.add_argument('--control', action='store_true')
    parser.add_argument('--bind-candidate', type=Path)
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    if args.control and args.verify is not None:
        parser.error('--control is a capture option')
    if args.bind_candidate is not None and (args.verify is None or args.root.resolve() != ROOT):
        parser.error('--bind-candidate needs --verify in the matching Git project')
    result = (verify(args.root, args.verify) if args.verify is not None
              else collect(args.root.resolve(), args.output, control=args.control))
    if args.bind_candidate is not None:
        from prepare_etf_v9_provider import prepare_provider

        candidate, _ = prepare_provider(args.bind_candidate, clock())
        result = check_candidate_binding(result, candidate)
    print(json.dumps(result, ensure_ascii=False, indent=2))
