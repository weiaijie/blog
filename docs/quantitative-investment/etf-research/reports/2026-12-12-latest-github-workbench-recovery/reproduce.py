"""Restore the published December 11 ETF research state and verify its loopback HTTP service."""

import argparse
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener

from audit_observation_repository import audit, verify_session
from etf_research.policy_events import instant
from etf_research.publication import read, sha
from etf_research.workbench_assets import workbench_assets
from forward_public_readback import status as account_readback
from observation_public_readback import public_readback_selection
from verify_etf_expansion_run import audit_run


SOURCE = '84b9a6f5b077776c5112f7390725681559abdf25'
CUTOFF = instant('2026-12-11T16:06:00+00:00')
BATCH_READBACK = instant('2026-12-11T14:32:31.118848+00:00')
EVIDENCE_THROUGH = instant('2026-12-11T14:20:00.103109+00:00')
LABEL_READY = instant('2026-12-11T12:15:04.813186+00:00')
FORWARD_SHA = '77b6c1978db0d7bf0dd97fae05236f92daaef056c82baf4b718b40f268e5bf60'
RELEASE = 'reports/2026-12-12-expansion-acceptance-evidence/deployment.json'
RELEASE_SHA = 'd96bc36da4a15e272441b1255af5671d3338f9f82e200f4fe58c03cf58451ae8'
OBSERVATION = '/api/v1/research/observation'
EXPANSION = '/api/v1/research/etf-expansion'
LABEL_DAY = '2026-12-07'
TRADE_DAY = '2026-12-11'
V8_THROUGH = '2026-12-10'
HTTP = build_opener(ProxyHandler({}))


def require(condition, what):
    if not condition:
        raise ValueError(what)


def get(base, path, *, expected=200, kind='application/json', **query):
    url = base + path + ('?' + urlencode(query) if query else '')
    try:
        response = HTTP.open(url, timeout=60)
    except HTTPError as error:
        response = error
    with response:
        require(response.status == expected and response.geturl() == url,
                f'Unexpected HTTP {response.status} for {path}, wanted {expected}')
        require(response.headers.get_content_type() == kind, f'Unexpected content type for {path}')
        body = response.read()
        require(body, f'Empty HTTP body for {path}')
        return body


def api(base, path, **query):
    return json.loads(get(base, path, **query))


def verify_assets(project, base, deployment):
    for relative, expected in deployment['artifactSha256'].items():
        require(sha(project / relative) == expected, f'Deployed artifact differs: {relative}')
    site = project / 'site'
    assets = workbench_assets(site)
    for route, (name, kind) in assets.items():
        require(get(base, route, kind=kind) == (site / name).read_bytes(),
                f'Recovered static response differs: {route}')
    built_assets = sum(route.startswith('/workbench/assets/') for route in assets)
    require(built_assets == deployment['assetResponses'] == 30, 'Expected all 30 deployed assets')
    return dict(deployedAssets=built_assets, staticResponses=len(assets),
                viteManifestSha256=deployment['artifactSha256']['site/workbench/.vite/manifest.json'])


def verify_forward(base, account):
    live = api(base, '/api/v1/research/forward-milestones', asOf=CUTOFF.isoformat())
    require(live['asOf'] == TRADE_DAY and len(live['progress']) == 18
            and live['valuationSessions'] == 27 and live['realMoney'] is False
            and live['githubReadback']['status'] == 'verified'
            and live['checkpointSha256'] == account['proof']['checkpointSha256'] == FORWARD_SHA,
            'Recovered accounts do not match the verified frozen checkpoint')
    return dict(through=live['asOf'], accounts=len(live['progress']),
                valuationSessions=live['valuationSessions'], checkpointSha256=FORWARD_SHA,
                referenceReadback=account['receipt'])


def verify_observation(base, public, decision):
    before_batch = BATCH_READBACK - timedelta(microseconds=1)
    times = (before_batch, BATCH_READBACK, CUTOFF)
    timeline = [api(base, OBSERVATION, asOf=value.isoformat())['publicEvidence'] for value in times]
    require([item['batchCount'] for item in timeline] == [13, 15, 15]
            and timeline[-1] == public, 'Public batch visibility differs at the publication boundary')

    label_checks = []
    for observed in (LABEL_READY - timedelta(microseconds=1), LABEL_READY, CUTOFF):
        row, = api(base, OBSERVATION + '/sample-ledger', day=LABEL_DAY, asOf=observed.isoformat())['rows']
        label_checks.append(dict(asOf=observed.isoformat(), status=row['label']['status'],
                                 readyAt=row['label']['readyAt']))
    require(label_checks[0]['readyAt'] is None
            and all(row['status'] == 'evidence_complete' and instant(row['readyAt']) == LABEL_READY
                    for row in label_checks[1:]), 'December 7 label differs at the recorded seal boundary')

    sample, = api(base, OBSERVATION + '/sample-ledger', day=TRADE_DAY, asOf=CUTOFF.isoformat())['rows']
    latest = sample['decision']['latest']
    require(sample['decision']['status'] == decision['status'] == 'eligible_inputs'
            and sample['anchorDay'] == V8_THROUGH and sample['anchorQualification']['qualifiedByReferenceTime']
            and sample['collection']['status'] == 'partial'
            and sample['forecast']['status'] == 'training_accumulation'
            and len(decision['opening']['receipts']) == 2,
            'December 11 prospective decision or opening receipts differ')
    return dict(batchClock=[dict(asOf=value.isoformat(), count=row['batchCount'])
                            for value, row in zip(times, timeline, strict=True)],
                publishedManifestSha256=public['manifestSha256'], labelDay=LABEL_DAY, labelClock=label_checks,
                decisionDay=TRADE_DAY, decisionReceipt=latest['id'], decisionArchivedAt=latest['archivedAt'],
                openingReceipts=len(decision['opening']['receipts']), forecast=sample['forecast']['status'])


def verify_v8(project, base):
    path = '/api/v8/backtest'
    options = api(base, path + '/options')
    require(options['last'] == V8_THROUGH and options['dataVersion'] == 'verified-2026-12-10'
            and options['symbols'] == ['510300', '513500', '159920', '511010'], 'Unexpected v8 profile or ticker order')
    params = dict(start='2026-12-09', end=V8_THROUGH, capital='100000', weights='0,1,0,1',
                  rebalance='monthly', fees='base')
    run = api(base, path, **params)
    publication = read(project / 'reports/2026-12-11-dec10-version-change/comparison.json')
    control, = [row for row in publication['controls'] if row['scenario'] == 'market-sp500']
    detail = api(base, path + '/data-change-detail', case=control['case'])
    detailed_orders = [dict(order, day=frame['date'])
                       for frame in detail['actual']['frames'] for order in frame['orders']]
    detail_fields = ('day', 'signal', 'symbol', 'side', 'requested', 'filled', 'target', 'fee', 'reason')
    expected_details = [dict({key: order[key] for key in detail_fields},
                             price=order['modeled_price'] if order['filled'] else None)
                        for order in run['orders']]
    orders = {row['symbol']: row for row in run['orders']}
    sp, bond = orders['513500'], orders['511010']
    require(run['admittedThrough'] == V8_THROUGH and run['dataVersion'] == options['dataVersion']
            and run['orders'] == control['actualOrders'] and detailed_orders == expected_details
            and detail['counterfactual']['orders'] == control['diagnosticOrders']
            and (sp['day'], sp['requested'], sp['filled'], sp['reason']) == (V8_THROUGH, 19600, 0, 'opening_halt')
            and (bond['day'], bond['requested'], bond['filled'], bond['reason']) == (V8_THROUGH, 300, 300, 'filled'),
            'Reproduced v8 orders differ from the December 10 opening-halt evidence')
    rejection = api(base, path, expected=400, **dict(params, end=TRADE_DAY))
    require(V8_THROUGH in rejection['error'], 'The rejected date is not tied to the verified v8 range')
    get(base, '/api/v9/backtest/options', expected=404, kind='text/html')
    return dict(dataVersion=options['dataVersion'], through=options['last'], orders=run['orders'],
                unadmittedSessionRejected=TRADE_DAY, v9Http=404)


def verify_funds(project, base, deployment):
    path = EXPANSION + '/qualifications'
    response = get(base, path)
    report = json.loads(response)
    digest = sha256(response).hexdigest()
    require(digest == deployment['qualificationAfterSha256'] and report['asOf'] == V8_THROUGH
            and report['counts'] == dict(baseline=4, admitted=7, blocked=1, unreviewed=0)
            and report['scopeSummary'] == deployment['scopeSummary'],
            'Recovered qualification response differs from the production receipt')
    lookup = dict(asOf=TRADE_DAY, observedAt=CUTOFF.isoformat())
    holdings = api(base, EXPANSION + '/holdings', **lookup)
    index = api(base, EXPANSION + '/index', **lookup)
    stored = read(project / 'reports/2026-12-11-etf-holdings-pilot/holdings.json')
    timed_funds = {
        code: dict(fund, source=dict(fund['source'], requested_at=fund['source']['captured_at_utc'], received_at=None))
        for code, fund in stored['funds'].items()
    }
    require(holdings['period_end'] == index['targetWeightDate'] == '2026-09-30' and len(holdings['funds']) == 12
            and holdings['funds'] == timed_funds and holdings['portfolios'] == stored['portfolios']
            and (index['verifiedIndexes'], index['requestedIndexes']) == (3, 8),
            'Recovered holdings, allocation or same-date index coverage differs')
    return dict(qualificationSha256=digest, candidateCounts=report['counts'], quarter=holdings['period_end'],
                funds=len(holdings['funds']), holdingPortfolios=len(holdings['portfolios']),
                verifiedIndexes=index['verifiedIndexes'], requestedIndexes=index['requestedIndexes'])


def verify_candidate_replays(project, base):
    keys = dict(case='csi_500', years='2')
    draw = api(base, EXPANSION + '/drawdown-window', side='candidate', **keys)
    worst = api(base, EXPANSION + '/worst-window', **keys)
    archived = (project / 'reports/2026-12-11-expansion-drawdown-replays/windows'
                / 'csi_500-2-2024-11-27--2026-11-27.json')
    expected = read(archived)
    require(draw == dict(expected, side='candidate', commonCount=171)
            and (draw['start'], draw['end']) == ('2024-11-27', '2026-11-27')
            and (worst['start'], worst['end']) == ('2024-11-20', '2026-11-20')
            and draw['summary']['candidate']['pnl'] == '10329.3800'
            and worst['summary']['candidate']['pnl'] == '5827.6900',
            'Candidate drawdown and lowest-P&L recalls differ from the published separate windows')
    rejection = api(base, EXPANSION + '/worst-window', expected=400, case='short_government', years='2')
    require('没有已到期的窗口' in rejection['error'], 'Short-bond two-year reply should have no mature window')
    return dict(drawdownWindow=draw['windowId'], commonWindows=draw['commonCount'],
                drawdownPnl=draw['summary']['candidate']['pnl'], drawdownArchiveSha256=sha(archived),
                lowestPnlWindow=[worst['start'], worst['end']], lowestPnl=worst['summary']['candidate']['pnl'],
                shortBondTwoYearHttp=400)


def verify_expansion(project, base):
    query = dict(asOf=CUTOFF.isoformat())
    status = api(base, EXPANSION + '/status', **query)
    day = api(base, EXPANSION + '/day', day=TRADE_DAY, **query)
    week = api(base, EXPANSION + '/review', period=1, **query)
    audit_report = audit_run(project, CUTOFF)
    checkpoint = audit_report['firstClosePreview']
    register = day['phases']['register']
    require(status['firstScheduledDay'] is None and status['tradingDaysInWindow'] == 0
            and status['scheduledPairs'] == audit_report['scheduledPairs'] == 0
            and audit_report['verifiedReviews'] == 0 and audit_report['archiveReady'] is False
            and day['evidence']['publishedAdmission'] is None
            and (day['evidence']['fundCount'], day['evidence']['scheduledPrices'],
                 day['evidence']['reconciledPrices']) == (12, 7, 12)
            and (checkpoint['fundCount'], checkpoint['scheduledPrices'], checkpoint['reconciledPrices']) == (12, 7, 12)
            and (checkpoint['sourceRequests'], checkpoint['failedRequests'], checkpoint['retryRequests']) == (72, 29, 24)
            and register['state'] == 'upcoming' and register['readyAt'] is None and register['receipt'] is None
            and instant(register['dueAt']) == instant('2026-12-12T08:15:00+08:00')
            and week['state'] == 'collecting' and week['reportSha256'] is None,
            'The recovered first close, market-source coverage or review clock differs')
    return dict(scheduledThreeSource=checkpoint['scheduledPrices'], reconciledThreeSource=checkpoint['reconciledPrices'],
                totalFunds=checkpoint['fundCount'], scheduledPairs=audit_report['scheduledPairs'],
                verifiedWeeklyReviews=audit_report['verifiedReviews'], firstReviewState=week['state'],
                registrationDueAt=register['dueAt'], receiptManifestSha256=checkpoint['phases']['close']['verification']['receiptManifestSha256'])


def reproduce(project, destination):
    require(sha(project / RELEASE) == RELEASE_SHA, 'Deployment evidence must match the pinned public bytes')
    deployment = read(project / RELEASE)
    public, catalog = public_readback_selection(project, CUTOFF)
    account = account_readback(project, CUTOFF)
    require(catalog is not None and public['batchCount'] == 15 and public['filesReadBack'] == 3000
            and instant(public['verifiedAt']) == BATCH_READBACK and account['status'] == 'verified',
            'The exact public catalog and account readbacks are required')
    restored = audit(project, catalog, destination=destination)
    require(restored['publishedBatchCount'] == 15 and instant(restored['publishedThrough']) == EVIDENCE_THROUGH,
            'The restored observation archive differs from its evidence cutoff')
    decision = verify_session(project, destination, date.fromisoformat(TRADE_DAY), restored['publishedThrough'])

    env = dict(ETF_OBSERVATION_ROOT=str(destination / 'ledger'), ETF_OBSERVATION_ARCHIVE=str(destination / 'pack/archive'),
               ETF_BREADTH_ROOT=str(destination / 'isolated-breadth'), ETF_BREADTH_ARCHIVE=str(destination / 'isolated-breadth-archive'),
               ETF_BREADTH_MIRROR=str(destination / 'isolated-breadth-mirror'))
    with patch.dict(os.environ, env):
        import serve_market

        require(serve_market.ROOT.resolve() == project, 'The service was loaded from a different source checkout')
        serve_market.latest()
        with ThreadingHTTPServer(('127.0.0.1', 0), serve_market.Handler) as server:
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                base = f'http://127.0.0.1:{server.server_port}'
                results = dict(static=verify_assets(project, base, deployment), accounts=verify_forward(base, account),
                               observation=verify_observation(base, public, decision), v8=verify_v8(project, base),
                               holdingsAndQualifications=verify_funds(project, base, deployment),
                               candidateReplays=verify_candidate_replays(project, base), expansion=verify_expansion(project, base))
            finally:
                server.shutdown()
                worker.join()
    return dict(schemaVersion=1, expectedPublicRevision=SOURCE, verifiedAt=datetime.now(timezone.utc).isoformat(),
                queryAsOf=CUTOFF.isoformat(), publicEvidenceThrough=restored['publishedThrough'],
                publicFilesReadBack=public['filesReadBack'], readOnlyLoopback=True, **results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', required=True, type=Path)
    parser.add_argument('--restore-to', type=Path, help='Preserve the verified ledger and packs in a new directory')
    args = parser.parse_args()
    project = args.project.resolve()
    target = args.restore_to.resolve() if args.restore_to else None
    if target is not None and (target.exists() or not target.parent.is_dir()
                               or target.is_relative_to(project) or project.is_relative_to(target)):
        parser.error('--restore-to needs a new path whose parent exists outside the project')
    with TemporaryDirectory(prefix='etf-latest-github-recovery-', dir=target.parent if target else None) as temp:
        destination = Path(temp) / 'public'
        result = reproduce(project, destination)
        if target is not None:
            require(not target.exists(), 'Restore destination appeared before the verified files could be retained')
            destination.rename(target)
    print(json.dumps(dict(result, retainedVerifiedRestore=target is not None), ensure_ascii=False,
                     separators=(',', ':'), allow_nan=False))


if __name__ == '__main__':
    main()
