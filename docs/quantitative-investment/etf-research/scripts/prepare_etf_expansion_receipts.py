"""Stage verified ETF expansion receipts and sealed five-session reviews."""
import argparse
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from collect_etf_expansion import ROOT, SLOTS
from etf_expansion_capture_fragments import read_fragments
from etf_expansion_day import daily_review_dependencies
from etf_expansion_release import REGISTRY, registered_release
from etf_expansion_review import HOLDINGS_FILE, read_review, review_folder, verify_review
from etf_expansion_status import phase_summary, read_attempts, session_view
from etf_research.admission import sessions_between
from etf_research.evidence_archive import safe_path
from etf_research.exchange_calendar import calendar_at
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha
from prepare_forward_publication import copy_bundle
from verify_etf_expansion_close import verify_close, verify_registration


def staging_paths(root, output, observed):
    root, output = root.resolve(), output.resolve()
    if observed.utcoffset() is None:
        raise ValueError('The evidence cutoff requires a timezone')
    if output.is_relative_to(root) or root.is_relative_to(output) or output.exists():
        raise ValueError('Stage into a new directory separate from the active project')
    return root, output


def stage(root, output, base, bundles, started):
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(prefix='etf-receipt-stage-', dir=output.parent) as directory:
        staged = Path(directory)/'result'
        project = staged/'project'
        sources = {}
        for bundle, digest in bundles.items():
            sources.update(copy_bundle(root, project, bundle, digest))
        for name in sorted(draft_members(started)):
            source = safe_path(root, name)
            body = source.read_bytes()
            target = safe_path(project, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as stream:
                stream.write(body)
            sources[name] = sha(target)
        report = dict(status='prepared', **base, fileSha256=sources)
        create(staged/'preparation.json', report)
        if output.exists():
            raise ValueError('The staging destination appeared during preparation')
        staged.rename(output)
    return report


def day_receipts(root, session, observed):
    available = calendar_at(root, observed)
    if not sessions_between(available.ranges, session, session):
        raise ValueError('The requested date is not a verified exchange session')
    attempts = read_attempts(root, observed)[session]
    phases = {phase:phase_summary(session, phase, attempts, observed) for phase in SLOTS}
    scheduled_sealed = [item for item in attempts if item['scheduled'] and item.get('manifestSha256')]
    compared = {'close':verify_close, 'register':verify_registration}
    reports = {}
    for phase, summary in phases.items():
        if summary['state'] != 'captured':
            continue
        bundle = safe_path(root, f'data/snapshots/{summary["receipt"]}')
        reports[phase] = compared[phase](root, bundle, require_scheduled=True)
    complete = set(reports) == set(SLOTS)
    base = dict(day=str(session), asOf=observed.isoformat(), completeScheduledPair=complete,
                universeConfigSha256=sha(root/'config/etf_expansion.json'), calendarSha256=available.digest,
                phases=phases, scheduledAttempts=len(scheduled_sealed), comparisons=reports, researchAdmission=False)
    return base, attempts, available.files


def attempt_files(root, attempts, observed):
    bundles, started = {}, {}
    for item in attempts:
        relative = f'data/snapshots/{item["id"]}'
        folder = safe_path(root, relative)
        manifest = item.get('manifestSha256')
        if manifest is not None:
            bundles[folder] = manifest
        elif item['state'] == 'invalid_receipt' or item.get('pendingTerminal'):
            # Retain the visible raw documents without marking them as a sealed attempt.
            raw = sorted(path.relative_to(folder).as_posix() for path in folder.rglob('*')
                         if path.is_file() or path.is_symlink())
            if item['state'] == 'invalid_receipt':
                started[relative] = raw
            else:
                terminal = item['pendingTerminal']
                later = {'result': 'failure.json', 'failure': 'result.json'}.get(terminal)
                started[relative] = [name for name in raw if name not in ('manifest.json', later)]
        else:
            fragments = read_fragments(folder, observed)
            started[relative] = ['started.json', *(name for members in fragments.values() for name in members)]
    return bundles, started


def draft_members(started):
    return {f'{relative}/{name}' for relative, names in started.items() for name in names}


def day_baseline(root, day, close, cutoff, calendar_files):
    paths = {'config/etf_expansion.json', REGISTRY, *calendar_files}
    paths.update(daily_review_dependencies(root, day, close, cutoff))
    release = registered_release(root, day, cutoff)
    if release:
        paths.update(release[key] for key in ('admissionFile', 'readbackFile', 'responseFile') if key in release)
    return {name: sha(safe_path(root, name)) for name in sorted(paths)}


def day_details(root, session, observed, base, attempts, calendar_files):
    close = next((item for item in attempts if item['id'] == base['phases']['close']['receipt']), None)
    market = session_view(root, session, attempts, observed)['evidence']
    return dict(base, marketEvidence=market, manualAttempts=sum(not item['scheduled'] for item in attempts),
                startedOnlyAttempts=sum(item.get('manifestSha256') is None for item in attempts),
                baselineFileSha256=day_baseline(root, str(session), close, observed, calendar_files))


def prepare(root, output, session, observed, *, require_pair=False):
    root, output = staging_paths(root, output, observed)
    base, attempts, calendar_files = day_receipts(root, session, observed)
    if not base['scheduledAttempts'] or (require_pair and not base['completeScheduledPair']):
        return dict(status='awaiting_receipts', **base)
    bundles, started = attempt_files(root, attempts, observed)
    enriched = day_details(root, session, observed, base, attempts, calendar_files)
    return stage(root, output, enriched, bundles, started)


def review_attempt_files(root, period, sessions, cutoff, manifest):
    attempts = read_attempts(root, cutoff)
    last = date.fromisoformat(sessions[-1])
    visible = {str(day): items for day, items in sorted(attempts.items()) if day <= last}
    visible_attempts = (item for items in visible.values() for item in items)
    attempt_bundles, started = attempt_files(root, visible_attempts, cutoff)
    bundles = {review_folder(root, period): manifest, **attempt_bundles}
    counts = dict(contextDays=sorted(visible.keys() - set(sessions)),
                  sealedAttemptBundles=len(attempt_bundles), startedOnlyAttempts=len(started))
    return attempts, bundles, started, counts


def receipt_members(root, bundles, started):
    members = draft_members(started)
    for folder, expected in bundles.items():
        prefix = folder.relative_to(root).as_posix() + '/'
        manifest = (folder / 'manifest.json').read_bytes()
        if sha256(manifest).hexdigest() != expected:
            raise ValueError('The ETF receipt manifest changed while verifying package coverage')
        members.add(prefix + 'manifest.json')
        members.update(prefix + name for name in json.loads(manifest))
    return members


def prepare_review(root, output, period, observed):
    root, output = staging_paths(root, output, observed)
    sealed = read_review(root, period, observed)
    if sealed is None:
        return dict(status='awaiting_review', period=period, asOf=observed.isoformat())
    verified = verify_review(root, period, observed)
    report = sealed['report']
    cutoff = instant(report['asOf'])
    sessions = verified['sessions']
    attempts, bundles, started, counts = review_attempt_files(
        root, period, sessions, cutoff, verified['manifestSha256'])
    base = dict(period=period, sessions=sessions, asOf=cutoff.isoformat(), sealedAt=sealed['sealedAt'],
                reviewSha256=verified['reportSha256'], reviewManifestSha256=verified['manifestSha256'],
                universeConfigSha256=report['universeSha256'], calendarSha256=report['calendarSha256'],
                **counts, baselineFileSha256=review_baseline(root, report, attempts))
    return stage(root, output, base, bundles, started)


def review_baseline(root, report, attempts):
    from etf_expansion_api import ARCHIVED_STUDIES, INDEX_REPORT, INDEX_UPDATES, PAIR_RELEASES

    cutoff = instant(report['asOf'])
    calendar = calendar_at(root, cutoff, pinned=report['calendarSha256'])
    paths = {'config/etf_expansion.json', REGISTRY, *calendar.files}
    research = report['research']
    if research.get('holdingsSha256') is not None:
        paths.add(HOLDINGS_FILE)
    if research.get('indexSha256') is not None:
        paths.add(INDEX_REPORT)
    if research.get('comparisonSha256') is not None:
        for group, (folder, _) in PAIR_RELEASES.items():
            manifest = safe_path(root, folder + '/manifest.json')
            if manifest.is_file() and read(manifest)['comparisons.json'] == research['comparisonSha256']:
                paths.update((folder + '/manifest.json', folder + '/comparisons.json'))
                if group == 'latest':
                    paths.add(folder + '/readiness.json')
                break
        else:
            raise ValueError('The sealed review has no matching comparison archive')
    paths.update(path for _, _, path, _, _, key in INDEX_UPDATES if key in research)
    for field, key in (('commonWindowEvidence', 'common-windows'), ('navCoverageEvidence', 'holdings-coverage')):
        if field in research:
            paths.add(ARCHIVED_STUDIES[key][0])

    for day in report['days']:
        day_value = date.fromisoformat(day['day'])
        receipt = day['phases']['close']['receipt']
        close = next((item for item in attempts.get(day_value, []) if item['id'] == receipt), None)
        paths.update(daily_review_dependencies(root, day['day'], close, cutoff))
        release = registered_release(root, day['day'], cutoff)
        if release:
            paths.update(release[key] for key in ('admissionFile', 'readbackFile', 'responseFile') if key in release)
    return {name: sha(safe_path(root, name)) for name in sorted(paths)}


def verify_package_files(root, package, evidence):
    files = evidence['fileSha256']
    project = safe_path(package, 'project')
    members = {entry.relative_to(project).as_posix() for entry in project.rglob('*')
               if entry.is_file() or entry.is_symlink()}
    if members != set(files):
        raise ValueError('The ETF evidence package file set differs from preparation.json')
    for name, expected in files.items():
        if sha(safe_path(project, name)) != expected or sha(safe_path(root, name)) != expected:
            raise ValueError('ETF evidence package or restored bytes differ: ' + name)


def verify_baseline(root, baseline, expected, git_commit, scope):
    binding = 'legacy_unbound'
    if baseline is not None:
        if baseline != expected:
            raise ValueError(f'ETF {scope} baseline file names or SHA256 differ')
        binding = 'files_verified'
    if git_commit is not None:
        from observation_public_readback import compare_git_blobs

        if not re.fullmatch('[a-f0-9]{40}', git_commit) or baseline is None:
            raise ValueError('Git confirmation requires a full commit ID and a bound evidence baseline')
        compare_git_blobs(root, git_commit, sorted(baseline), baseline)
        binding = 'git_verified'
    return dict(baselineStatus=binding, baselineFileCount=len(baseline or {}), gitCommit=git_commit)


def verify_day(root, evidence, observed, git_commit, *, require_pair=False):
    session = date.fromisoformat(evidence['day'])
    cutoff = instant(evidence['asOf'])
    if cutoff > observed:
        raise ValueError('The daily evidence had not reached its recorded cutoff')
    base, attempts, calendar_files = day_receipts(root, session, cutoff)
    if not base['scheduledAttempts']:
        raise ValueError('The daily package lacks a sealed scheduled attempt')
    baseline = evidence.get('baselineFileSha256')
    if baseline is not None:
        rebuilt = day_details(root, session, cutoff, base, attempts, calendar_files)
        selected = attempts
    else:
        rebuilt = base
        selected = [item for item in attempts if item['scheduled'] and item.get('manifestSha256')]
    bundles, started = attempt_files(root, selected, cutoff)
    members = receipt_members(root, bundles, started)
    if members != set(evidence['fileSha256']):
        raise ValueError('The daily package omits a receipt or includes one outside its cutoff')
    binding = verify_baseline(root, baseline, rebuilt.pop('baselineFileSha256', None), git_commit, 'daily')
    if any(evidence[key] != value for key, value in rebuilt.items()):
        raise ValueError('The restored daily receipts differ from the recorded cutoff')
    if require_pair and not rebuilt['completeScheduledPair']:
        raise ValueError('The restored daily package lacks its scheduled close and registration pair at the recorded cutoff')
    return dict(status='verified', **rebuilt, fileCount=len(members), **binding)


def verify_package(root, package, observed, *, git_commit=None, require_pair=False):
    root, package = root.resolve(), package.resolve()
    evidence = read(safe_path(package, 'preparation.json'))
    if evidence['status'] != 'prepared':
        raise ValueError('Expected a prepared ETF evidence package')
    daily = 'day' in evidence and 'period' not in evidence
    if require_pair and not daily:
        raise ValueError('A scheduled pair can only be required when verifying a daily evidence package')
    verify_package_files(root, package, evidence)
    if daily:
        return verify_day(root, evidence, observed, git_commit, require_pair=require_pair)
    period = evidence.get('period')
    if type(period) is not int or not 1 <= period <= 6 or 'day' in evidence:
        raise ValueError('Expected an ETF daily evidence package or a weekly review package')

    sealed = read_review(root, period, observed)
    if sealed is None:
        raise ValueError('The restored review is not sealed at the requested time')
    report = sealed['report']
    facts = dict(sessions=report['sessions'], asOf=report['asOf'], sealedAt=sealed['sealedAt'],
                 reviewSha256=sealed['reportSha256'], reviewManifestSha256=sealed['manifestSha256'],
                 universeConfigSha256=report['universeSha256'], calendarSha256=report['calendarSha256'])
    if any(evidence[key] != value for key, value in facts.items()):
        raise ValueError('The restored review does not match the package identity')

    cutoff = instant(report['asOf'])
    attempts, bundles, started, counts = review_attempt_files(
        root, period, report['sessions'], cutoff, sealed['manifestSha256'])
    members = receipt_members(root, bundles, started)
    if members != set(evidence['fileSha256']):
        raise ValueError('The weekly package omits a receipt file or includes one outside its cutoff')
    if any(evidence.get(key) != value for key, value in counts.items()):
        raise ValueError('The weekly package context days or attempt counts differ from its cutoff')

    baseline = evidence.get('baselineFileSha256')
    if report['schemaVersion'] >= 3 and baseline is None:
        raise ValueError('The weekly package is missing its required evidence baseline')
    expected = review_baseline(root, report, attempts) if baseline is not None else None
    binding = verify_baseline(root, baseline, expected, git_commit, 'weekly')
    verified = verify_review(root, period, observed)
    return dict(status='verified', **verified, fileCount=len(members), **counts, **binding)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument('--day', type=date.fromisoformat)
    scope.add_argument('--period', type=int, choices=range(1, 7))
    scope.add_argument('--verify-package', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--git-commit')
    parser.add_argument('--as-of', type=instant)
    parser.add_argument('--require-pair', action='store_true', help='Require both scheduled receipts in a daily package')
    options = parser.parse_args()
    now = datetime.now(timezone.utc)
    observed = options.as_of or now
    if observed > now:
        parser.error('The evidence cutoff is in the future')
    if options.require_pair and options.period is not None:
        parser.error('--require-pair is only valid with --day or --verify-package for a daily package')
    if (options.verify_package is None) == (options.output is None):
        parser.error('Provide --output when staging and omit it with --verify-package')
    if options.git_commit is not None and options.verify_package is None:
        parser.error('--git-commit is only valid with --verify-package')
    if options.verify_package is not None:
        result = verify_package(options.source, options.verify_package, observed,
                                git_commit=options.git_commit, require_pair=options.require_pair)
    elif options.period is not None:
        result = prepare_review(options.source, options.output, options.period, observed)
    else:
        result = prepare(options.source, options.output, options.day, observed, require_pair=options.require_pair)
    print(json.dumps({key:value for key,value in result.items()
                      if key not in ('fileSha256', 'baselineFileSha256')}, ensure_ascii=False, indent=2))
