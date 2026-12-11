"""Stage verified ETF expansion receipts and sealed five-session reviews."""
import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from collect_etf_expansion import ROOT, SLOTS
from etf_expansion_review import read_review, review_folder, verify_review
from etf_expansion_status import phase_summary, read_attempts
from etf_research.admission import sessions_between
from etf_research.evidence_archive import safe_path
from etf_research.exchange_calendar import calendar_at
from etf_research.policy_events import instant
from etf_research.publication import create, sha
from prepare_forward_publication import copy_bundle
from verify_etf_expansion_close import verify_close, verify_registration


def staging_paths(root, output, observed):
    root, output = root.resolve(), output.resolve()
    if observed.utcoffset() is None:
        raise ValueError('The evidence cutoff requires a timezone')
    if output.is_relative_to(root) or root.is_relative_to(output) or output.exists():
        raise ValueError('Stage into a new directory separate from the active project')
    return root, output


def stage(root, output, base, bundles, started=()):
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(prefix='etf-receipt-stage-', dir=output.parent) as directory:
        staged = Path(directory)/'result'
        project = staged/'project'
        sources = {}
        for bundle, digest in bundles.items():
            sources.update(copy_bundle(root, project, bundle, digest))
        for relative in started:
            source = safe_path(root, f'{relative}/started.json')
            name = source.relative_to(root).as_posix()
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


def prepare(root, output, session, observed, *, require_pair=False):
    root, output = staging_paths(root, output, observed)
    available = calendar_at(root, observed)
    if not sessions_between(available.ranges, session, session):
        raise ValueError('The requested date is not a verified exchange session')
    attempts = read_attempts(root, observed)[session]
    phases = {phase:phase_summary(session, phase, attempts, observed) for phase in SLOTS}
    selected = [item for item in attempts if item['scheduled'] and item.get('manifestSha256')]
    selected.sort(key=lambda item: instant(item['startedAt']))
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
                phases=phases, scheduledAttempts=len(selected), comparisons=reports, researchAdmission=False)
    if not selected or (require_pair and not complete):
        return dict(status='awaiting_receipts', **base)
    bundles = {safe_path(root, f'data/snapshots/{item["id"]}'): item['manifestSha256'] for item in selected}
    return stage(root, output, base, bundles)


def prepare_review(root, output, period, observed):
    root, output = staging_paths(root, output, observed)
    sealed = read_review(root, period, observed)
    if sealed is None:
        return dict(status='awaiting_review', period=period, asOf=observed.isoformat())
    verified = verify_review(root, period, observed)
    report = sealed['report']
    cutoff = instant(report['asOf'])
    sessions = verified['sessions']
    attempts = read_attempts(root, cutoff)
    last = date.fromisoformat(sessions[-1])
    visible = {str(day): items for day, items in sorted(attempts.items()) if day <= last}
    bundles = {review_folder(root, period): verified['manifestSha256']}
    started = []
    for items in visible.values():
        for item in items:
            relative = f'data/snapshots/{item["id"]}'
            manifest = item.get('manifestSha256')
            if manifest is None:
                started.append(relative)
            else:
                bundles[safe_path(root, relative)] = manifest
    base = dict(period=period, sessions=sessions, asOf=cutoff.isoformat(), sealedAt=sealed['sealedAt'],
                reviewSha256=verified['reportSha256'], reviewManifestSha256=verified['manifestSha256'],
                universeConfigSha256=report['universeSha256'], calendarSha256=report['calendarSha256'],
                contextDays=sorted(visible.keys() - set(sessions)),
                sealedAttemptBundles=len(bundles) - 1, startedOnlyAttempts=len(started))
    return stage(root, output, base, bundles, started)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument('--day', type=date.fromisoformat)
    scope.add_argument('--period', type=int, choices=range(1, 7))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--as-of', type=instant)
    parser.add_argument('--require-pair', action='store_true')
    options = parser.parse_args()
    now = datetime.now(timezone.utc)
    observed = options.as_of or now
    if observed > now:
        parser.error('The evidence cutoff is in the future')
    if options.require_pair and options.day is None:
        parser.error('--require-pair is only valid with --day')
    if options.period is not None:
        result = prepare_review(options.source, options.output, options.period, observed)
    else:
        result = prepare(options.source, options.output, options.day, observed, require_pair=options.require_pair)
    print(json.dumps({key:value for key,value in result.items() if key!='fileSha256'}, ensure_ascii=False, indent=2))
