"""Reproduce the expansion run and compare an isolated restore at the same cutoff."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from collect_etf_expansion import ROOT
from etf_expansion_review import verify_review
from etf_expansion_status import status
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import encoded, read
from verify_etf_expansion_close import verify_close, verify_registration


def audit_day(root, session, attempts):
    day = session['day']
    phase_checks = {}
    for phase, verify in (('close', verify_close), ('register', verify_registration)):
        summary = session['phases'][phase]
        result = dict(summary, verification=None)
        if summary['state'] == 'captured':
            receipt = next(item for item in attempts if item['id'] == summary['receipt'])
            bundle = safe_path(root, f'data/snapshots/{receipt["id"]}')
            actual = verify(root, bundle, require_scheduled=True)
            if (actual['day'] != day or actual['readyAt'] != summary['readyAt']
                    or actual['receiptManifestSha256'] != receipt['manifestSha256']):
                raise ValueError(f'Rebuilt {phase} receipt differs on {day}')
            result['verification'] = actual
        phase_checks[phase] = result
    evidence = session['evidence']
    return dict(day=day, phases=phase_checks,
                attemptsSha256=sha256(encoded(attempts)).hexdigest(), attempts=len(attempts),
                failedRequests=sum(len(item.get('failedAttempts', [])) for item in attempts),
                retryRequests=sum(item.get('retryCount') or 0 for item in attempts),
                evidenceSha256=sha256(encoded(evidence)).hexdigest(),
                scheduledPrices=evidence['scheduledPrices'], reconciledPrices=evidence['reconciledPrices'],
                benchmarkAdmission=evidence['benchmarkAdmission'], allAdmission=evidence['allAdmission'])


def audit_run(root, observed):
    overview = status(root, observed)
    config = read(root / 'config/etf_expansion.json')
    scheduled = overview['sessionLedger']
    attempts_by_day = overview['attemptsByDay']
    day_audits = [audit_day(root, session, attempts_by_day.get(session['day'], [])) for session in scheduled]

    preview = overview['latestScheduledSession']
    if preview is not None and not scheduled:
        preview = audit_day(root, preview, attempts_by_day[preview['day']])
    else:
        preview = None

    cohorts = {entry['review']: entry for entry in overview['weeklyPeriods']}
    period_audits = []
    for period in range(1, config['runDays'] // config['reviewEveryDays'] + 1):
        cohort = cohorts.get(period)
        sessions = cohort['sessions'] if cohort else []
        progress = cohort['reviewStatus'] if cohort else {'state':'collecting'}
        entry = dict(period=period, sessions=sessions, **progress)
        if entry['state'] == 'sealed':
            result = verify_review(root, period, observed)
            if (result['sessions'] != sessions or result['manifestSha256'] != entry['manifestSha256']
                    or result['reportSha256'] != entry['reportSha256']):
                raise ValueError(f'Rebuilt review differs on period {period}')
            entry.update(verified=True)
        else:
            entry.update(verified=False)
        period_audits.append(entry)

    pairs = sum(all(phase['verification'] is not None for phase in row['phases'].values()) for row in day_audits)
    if pairs != overview['scheduledPairs']:
        raise ValueError('Rebuilt scheduled pairs differ from the runtime ledger')
    reviews = sum(entry['verified'] for entry in period_audits)
    elapsed = len(day_audits)
    calendar_end = overview['calendarPlan']['verifiedThrough']
    ready = elapsed == config['runDays'] and reviews == len(period_audits)
    return dict(asOf=overview['observedAt'], calendarSha256=overview['calendarSha256'],
                calendarVerifiedThrough=calendar_end, firstScheduledDay=overview['firstScheduledDay'],
                calendarPlan=overview['calendarPlan'], elapsedSessions=elapsed, targetSessions=config['runDays'],
                scheduledPairs=pairs, verifiedReviews=reviews, targetReviews=len(period_audits),
                archiveReady=ready, days=day_audits, reviews=period_audits, firstClosePreview=preview)


def compare_archives(reference, restored):
    if reference == restored:
        return
    differences = ', '.join(key for key in reference if reference[key] != restored[key])
    raise ValueError(f'ETF restore differs from reference at the same cutoff: {differences}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--reference-root', type=Path, help='Independently verify and compare an original archive')
    parser.add_argument('--as-of', type=instant, required=True)
    parser.add_argument('--require-complete', action='store_true', help='Exit nonzero until the full archive is ready')
    args = parser.parse_args()
    if args.as_of > datetime.now(timezone.utc):
        parser.error('The evidence cutoff cannot be in the future')
    root = args.root.resolve()
    if args.reference_root is not None:
        reference = args.reference_root.resolve()
        if root.is_relative_to(reference) or reference.is_relative_to(root):
            parser.error('Use two separate archive roots')
    result = audit_run(root, args.as_of)
    if args.reference_root is not None:
        compare_archives(audit_run(reference, args.as_of), result)
        result['restoreMatchesReference'] = True
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.require_complete and not result['archiveReady']:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
