"""Seal and reproduce the five-session ETF expansion operations reviews."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from collect_etf_expansion import ROOT, SLOTS, fund_universe
from etf_research.policy_events import TZ, instant
from etf_research.publication import create, lock, read, seal, sha, sync_dir, verify_bundle

SNAPSHOTS = 'data/snapshots'
HOLDINGS_FILE = 'reports/2026-12-11-etf-holdings-pilot/holdings.json'
HOLDINGS_SHA = 'c926413196c7a1cd5381dd272d6f9873239f2d78892b4474fa2beef32063227a'
# The expansion workbench deployment receipt verifies the initial comparison archive hashes.
INITIAL_COMPARISON_READY = instant('2026-12-11T07:49:08.084967+00:00')
LATEST_COMPARISON_READY = instant('2026-12-11T08:27:41.456549+00:00')
LATEST_COMPARISON_READINESS_SHA = 'fe9c45c7f139e4398a15a83286c1b867c32573090802c425136bfda7766705de'
COMMON_STUDIES_READY = instant('2026-12-11T09:55:41.576333+00:00')
GRACE = timedelta(minutes=10)


def review_folder(root, period):
    return root / SNAPSHOTS / f'etf-expansion-review-{period:02d}'


def read_review(root, period, observed):
    folder = review_folder(root, period)
    if not folder.exists():
        return None
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError('Invalid ETF review path')
    verify_bundle(folder)
    proof = read(folder / 'seal.json')
    report = read(folder / 'review.json')
    sealed = instant(proof['sealedAt'])
    if report['schemaVersion'] not in (1, 2, 3) or report['period'] != period or sealed < instant(report['asOf']):
        raise ValueError('Invalid ETF review identity or seal time')
    if sealed > observed:
        return None
    return dict(state='sealed', dueAt=report['dueAt'], sealedAt=proof['sealedAt'],
                reportSha256=sha(folder / 'review.json'), manifestSha256=sha(folder / 'manifest.json'),
                report=report)


def period_progress(root, period, sessions, ledger, observed, interval):
    published = read_review(root, period, observed)
    if published is not None:
        if published['report']['sessions'] != sessions:
            raise ValueError('ETF sealed review sessions differ from the active calendar')
        return published
    if len(sessions) < interval:
        return dict(state='collecting', dueAt=None, sealedAt=None, reportSha256=None, manifestSha256=None)
    phase = ledger[sessions[-1]]['phases']['register']
    due = instant(phase['dueAt'])
    ready = (phase['state'] in ('captured', 'failed') or observed >= due + GRACE)
    return dict(state='awaiting_seal' if ready else 'awaiting_register', dueAt=phase['dueAt'],
                sealedAt=None, reportSha256=None, manifestSha256=None)


def common_studies(root):
    from etf_expansion_api import ARCHIVED_STUDIES, archived_study

    comparison = archived_study(root, 'common-windows', '')
    nav = archived_study(root, 'holdings-coverage', '')
    fields = ('count', 'profitable', 'reached', 'worstPnl', 'maximumDrawdown',
              'recoveredByMaturity', 'unrecoveredAtMaturity', 'medianTroughToRecoverySessions')
    cohorts = {}
    for years, cohort in comparison['cohorts'].items():
        cohorts[years] = dict(
            windowCount=cohort['windowCount'], comparisonCount=cohort['comparisonCount'],
            firstWindow=cohort['keys'][0], lastWindow=cohort['keys'][-1],
            comparisons={
                name: {side: {field: case[side][field] for field in fields} for side in ('candidate', 'reference')}
                for name, case in cohort['comparisons'].items()
            },
        )
    return dict(
        commonWindowEvidence=dict(through=comparison['through'], cohorts=cohorts,
                                  sha256=ARCHIVED_STUDIES['common-windows'][1]),
        navCoverageEvidence=dict(periodEnd=nav['periodEnd'], sha256=ARCHIVED_STUDIES['holdings-coverage'][1],
                                 funds=len(nav['funds']), portfolios={
                                     name: portfolio['fractionOfPortfolioNav'] for name, portfolio in nav['portfolios'].items()
                                 }),
    )


def comparison_evidence(root, release):
    from etf_expansion_api import PAIR_RELEASES, paired_reports

    comparisons = paired_reports(root, 'version=' + release, False)
    summary = []
    for case in comparisons['comparisons']:
        results = {}
        for side, periods in case['periods'].items():
            results[side] = {
                years: {field: value[field] for field in
                        ('count', 'profitable', 'reached', 'worstPnl', 'maximumDrawdown', 'drawdownWindow')
                        if field in value}
                for years, value in periods.items()
            }
        summary.append(dict(case=case['name'], firstSession=case['firstSession'],
                            lastSession=case['lastSession'], results=results))
    return dict(comparisonSha256=sha(root / PAIR_RELEASES[release][0] / 'comparisons.json'),
                comparisonThrough=comparisons['through'], pairedCases=len(summary), historicalComparisons=summary)


def holdings_evidence(root):
    path = root / HOLDINGS_FILE
    if sha(path) != HOLDINGS_SHA:
        raise ValueError('ETF review reference evidence differs')
    holdings = read(path)
    concentrations = []
    for name, portfolio in holdings['portfolios'].items():
        repeated = portfolio['repeated_across_funds']
        largest = next(iter(repeated), None)
        concentrations.append(dict(portfolio=name, knownPortfolioFraction=portfolio['known_portfolio_fraction'],
                                   repeatedEntities=len(repeated), largestRepeatedEntity=largest,
                                   largestRepeatedPortfolioFraction=(
                                       portfolio['direct_positions'][largest]['portfolio_fraction'] if largest else None)))
    return dict(holdingsSha256=HOLDINGS_SHA, holdingsFunds=len(holdings['funds']),
                holdingsPeriod=holdings['period_end'], examplePortfolioConcentration=concentrations)


def research_evidence(root, observed=None, *, strict_clock=False):
    from etf_expansion_api import (
        INDEX_BASE_VERIFIED_AT, INDEX_REPORT, INDEX_SHA, INDEX_SUPPLEMENT_READY, INDEX_UPDATES,
        PAIR_RELEASES, index_report,
    )
    from etf_expansion_holdings import EVIDENCE_READY

    if strict_clock and observed is None:
        raise ValueError('A strict ETF review requires its evidence cutoff')
    result = dict(comparisonSha256=None, comparisonThrough=None, pairedCases=None, historicalComparisons=[],
                  holdingsSha256=None, holdingsFunds=None, holdingsPeriod=None, examplePortfolioConcentration=[],
                  indexSha256=None, indexesVerified=None, indexWeightDate=None)
    readiness = root / PAIR_RELEASES['latest'][0] / 'readiness.json'
    release = 'initial'
    if strict_clock and observed < INITIAL_COMPARISON_READY:
        release = None
    if observed is not None and (observed >= LATEST_COMPARISON_READY if strict_clock else readiness.is_file()):
        if sha(readiness) != LATEST_COMPARISON_READINESS_SHA:
            raise ValueError('ETF comparison readiness checksum differs')
        recorded = read(readiness)
        ready_at = instant(recorded['readyAt'])
        if (recorded['manifestSha256'] != PAIR_RELEASES['latest'][1]
                or strict_clock and ready_at != LATEST_COMPARISON_READY):
            raise ValueError('ETF comparison readiness differs from the reviewed archive')
        if ready_at <= observed:
            release = 'latest'

    if release is not None:
        result.update(comparison_evidence(root, release))
    if not strict_clock or observed >= EVIDENCE_READY:
        result.update(holdings_evidence(root))
    if not strict_clock or observed >= INDEX_BASE_VERIFIED_AT:
        indexes = root / INDEX_REPORT
        if sha(indexes) != INDEX_SHA:
            raise ValueError('ETF review reference evidence differs')
        index = read(indexes)
        result.update(indexSha256=INDEX_SHA, indexesVerified=index['verifiedIndexes'],
                      indexWeightDate=index['targetWeightDate'])
    if observed is not None and observed >= COMMON_STUDIES_READY:
        result.update(common_studies(root))
    if observed is not None and observed >= INDEX_SUPPLEMENT_READY:
        updated_index = index_report(root, observed.astimezone(TZ).date(), observed)
        result['indexesVerified'] = updated_index['verifiedIndexes']
        for _, _, _, _, _, key in INDEX_UPDATES:
            if key in updated_index:
                result[key] = updated_index[key]
    return result


def build_review(root, overview, period, interval, *, version=2):
    observed = instant(overview['observedAt'])
    cohort = overview['weeklyPeriods'][period - 1]
    sessions = cohort['sessions']
    if cohort['review'] != period or len(sessions) != interval:
        raise ValueError('ETF review requires the complete independent calendar cohort')
    ledger = {entry['day']: entry for entry in overview['sessionLedger']}
    due_at = ledger[sessions[-1]]['phases']['register']['dueAt']
    register = ledger[sessions[-1]]['phases']['register']
    if register['state'] not in ('captured', 'failed') and observed < instant(due_at) + GRACE:
        raise ValueError('ETF review is not ready for seal')
    funds = [dict(code=row['code'], name=row['index'], threeSourceDays=0, volumeDays=0, catalogDays=0,
                  missingQuoteDays=[], missingVolumeDays=[], missingCatalogDays=[]) for row in fund_universe(root)]
    counts = dict(expectedSessions=len(sessions), scheduledPairs=cohort['schedulePairs'],
                  closeCaptured=0, registerCaptured=0, completeMarketSessions=0,
                  requestCount=0, failedRequests=0, retryRequests=0, manualAttempts=0,
                  missingPhases=0, latePhases=0, admittedSessions=None)
    if version >= 2:
        counts.update(completePriceSessions=0, admittedBenchmarkSessions=0, admittedSessions=0,
                      unknownAdmissionSessions=0, blockedAdmissionSessions=0)
    days = []
    for day in sessions:
        phases = ledger[day]['phases']
        receipts = overview['attemptsByDay'].get(day, [])
        complete = {}
        for name in SLOTS:
            phase = phases[name]
            if phase['state'] == 'captured':
                counts[name + 'Captured'] += 1
                counts['latePhases'] += instant(phase['readyAt']) >= instant(phase['dueAt']) + GRACE
                complete[name] = next(item for item in receipts if item['id'] == phase['receipt'])
            else:
                counts['missingPhases'] += 1
        if phases['close']['coverage'] == 'complete' and phases['register']['state'] == 'captured':
            counts['completeMarketSessions'] += 1
        checks = complete.get('close', {}).get('checks', {})
        for row in funds:
            check = checks.get(row['code'], {})
            for passed, tally, missing in (
                (check.get('threeSourceOhlc') is True, 'threeSourceDays', 'missingQuoteDays'),
                (check.get('volume', {}).get('status') == 'confirmed', 'volumeDays', 'missingVolumeDays'),
                (check.get('catalog', {}).get('status') == 'complete', 'catalogDays', 'missingCatalogDays'),
            ):
                if passed:
                    row[tally] += 1
                else:
                    row[missing].append(day)
        normalized = []
        for receipt in receipts:
            item = dict(receipt)
            if item['state'] == 'unsealed_as_of':
                item['state'] = 'unsealed'
            item.setdefault('failedAttempts', [])
            counts['manualAttempts'] += not item['scheduled']
            counts['requestCount'] += item.get('requestCount') or 0
            counts['failedRequests'] += len(item['failedAttempts'])
            counts['retryRequests'] += item.get('retryCount') or 0
            normalized.append(item)
        item = dict(day=day, phases=phases, attempts=normalized, admission='unreviewed')
        if version >= 2:
            evidence = ledger[day]['evidence']
            admission = evidence['allAdmission']
            counts['completePriceSessions'] += evidence['reconciledPrices'] == evidence['fundCount']
            counts['admittedBenchmarkSessions'] += evidence['benchmarkAdmission'] == 'admitted'
            counts['admittedSessions'] += admission == 'admitted'
            counts['unknownAdmissionSessions'] += admission == 'unreviewed'
            counts['blockedAdmissionSessions'] += admission == 'blocked'
            item.update(evidence=evidence, admission=admission)
        days.append(item)
    scope = 'Scheduled evidence coverage. Daily market admission requires a separate reviewed record.'
    if version >= 2:
        scope = 'Scheduled coverage, supplementary price evidence, and verified daily releases at the report cutoff.'
    return dict(schemaVersion=version, period=period, sessions=sessions, asOf=overview['observedAt'], dueAt=due_at,
                scope=scope,
                calendarVerifiedThrough=overview['calendarVerifiedThrough'],
                calendarSha256=overview['calendarSha256'], universeSha256=sha(root / 'config/etf_expansion.json'),
                counts=counts, funds=funds, days=days, research=research_evidence(root, observed, strict_clock=version >= 3))


def seal_ready_reviews(root, observed, *, clock=lambda: datetime.now(timezone.utc)):
    from etf_expansion_status import status

    view = status(root, observed)
    interval = read(root / 'config/etf_expansion.json')['reviewEveryDays']
    completed = []
    for cohort in view['weeklyPeriods']:
        if cohort['reviewStatus']['state'] != 'awaiting_seal':
            continue
        period = cohort['review']
        target = review_folder(root, period)
        report = build_review(root, view, period, interval, version=3)
        # Stage outside the dynamic archive until the verified directory is complete.
        runtime = root / '.runtime'
        runtime.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix='etf-review-', dir=runtime) as temp:
            prepared = Path(temp) / 'bundle'
            create(prepared / 'review.json', report)
            sealed = clock()
            if sealed < observed:
                raise ValueError('ETF review seal precedes the evidence cutoff')
            create(prepared / 'seal.json', dict(sealedAt=sealed.isoformat()))
            seal(prepared)
            verify_bundle(prepared)
            prepared.rename(target)
            sync_dir(target.parent)
        completed.append(dict(period=period, folder=target.relative_to(root).as_posix(),
                              manifestSha256=sha(target / 'manifest.json')))
    return completed


def verify_review(root, period, observed):
    from etf_expansion_status import status

    sealed = read_review(root, period, observed)
    if sealed is None:
        raise ValueError('ETF review is not sealed at the requested time')
    report = sealed['report']
    interval = read(root / 'config/etf_expansion.json')['reviewEveryDays']
    as_of = instant(report['asOf'])
    overview = status(root, as_of, include_reviews=False)
    if (period > len(overview['weeklyPeriods'])
            or report != build_review(root, overview, period, interval, version=report['schemaVersion'])):
        raise ValueError('Sealed ETF review differs from independently rebuilt evidence')
    return dict(period=period, sessions=report['sessions'], reportSha256=sealed['reportSha256'],
                manifestSha256=sealed['manifestSha256'], verified=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--verify', type=int, choices=range(1, 7), metavar='PERIOD')
    action.add_argument('--seal-ready', action='store_true')
    args = parser.parse_args()
    if args.seal_ready:
        with lock(args.root / '.runtime/expansion.lock'):
            result = seal_ready_reviews(args.root, datetime.now(timezone.utc))
    else:
        result = verify_review(args.root, args.verify, datetime.now(timezone.utc))
    print(json.dumps(result, ensure_ascii=False))
