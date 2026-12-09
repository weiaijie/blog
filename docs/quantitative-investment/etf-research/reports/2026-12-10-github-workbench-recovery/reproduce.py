"""Bring up a read-only workbench entirely from the verified public GitHub checkout."""
import argparse
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode
from urllib.request import urlopen

from audit_observation_repository import audit
from forward_public_readback import status as account_readback
from observation_public_readback import public_readback_selection
from etf_research.policy_events import instant
from etf_research.publication import read, sha
from etf_research.workbench_assets import workbench_assets


PUBLISHED = instant('2026-12-09T22:26:16.488898+08:00')
ACCOUNT_CHECK = instant('2026-12-10T02:20:00+08:00')
LABEL_READY = instant('2026-12-09T20:15:04.639284+08:00')
API = '/api/v1/research/observation'
RELEASE = 'reports/2026-12-10-collection-cutoff-workbench/deployment.json'


def get(base, path, **query):
    url = base+path+('?' + urlencode(query) if query else '')
    with urlopen(url,timeout=25) as response:
        return response.read()


def verify_service(project, base, published_at, forward):
    deployment = read(project/RELEASE)
    for name,digest in deployment['files'].items():
        if sha(project/'site'/name)!=digest:
            raise ValueError('GitHub build differs from the deployed release: '+name)
    for name,digest in deployment['retainedAccountPointersSha256'].items():
        if sha(project/name)!=digest:
            raise ValueError('Recovered account or job pointer differs: '+name)
    assets = workbench_assets(project/'site')
    for route,(name,_) in assets.items():
        if get(base,route)!=(project/'site'/name).read_bytes():
            raise ValueError('Recovered static asset differs: '+route)

    continuity = json.loads(get(base,API+'/continuity',asOf=published_at,decisionTiming='1'))
    if continuity['qualifiedAtActualDecision']!=deployment['actualCutoffCounts']:
        raise ValueError('Recovered timeline differs from the deployed continuity receipt')
    if continuity['trackedSessions']!=9 or continuity['completedWindows']!=8:
        raise ValueError('Recovered coverage does not reconcile with the public trading days')
    batches = []
    for stamp in (PUBLISHED-timedelta(microseconds=1),PUBLISHED):
        coverage = json.loads(get(base,API,asOf=stamp.isoformat()))
        batches.append(dict(queriedAt=stamp.isoformat(),batchCount=coverage['publicEvidence']['batchCount']))
    if [item['batchCount'] for item in batches]!=[12,13]:
        raise ValueError('Recovered public batches do not follow the original GitHub read-back clock')

    ledger = []
    for stamp in (LABEL_READY-timedelta(microseconds=1),LABEL_READY):
        reply = json.loads(get(base,API+'/sample-ledger',day='2026-12-03',asOf=stamp.isoformat()))
        row, = reply['rows']
        label = row['label']
        ledger.append(dict(queriedAt=stamp.isoformat(),status=label['status'],readyAt=label['readyAt']))
    if ledger[0]['readyAt'] is not None or ledger[1]['status']!='evidence_complete' or (
            instant(ledger[1]['readyAt'])!=LABEL_READY):
        raise ValueError('Restored label was visible outside its original clock')

    accounts = json.loads(get(base,'/api/v1/research/forward-milestones',asOf=published_at))
    if (accounts['checkpointSha256']!=forward['checkpointSha256'] or accounts['asOf']!='2026-12-09'
            or len(accounts['progress'])!=18 or accounts['valuationSessions']!=25 or accounts['realMoney'] is not False):
        raise ValueError('Restored account endpoint differs from the verified GitHub checkpoint')
    return dict(staticResponses=len(assets),publicBatchClock=batches,qualifiedAtDecision=continuity['qualifiedAtActualDecision'],
                fourthLabelClock=ledger, accounts=dict(through=accounts['asOf'],accounts=len(accounts['progress']),
                    valuationSessions=accounts['valuationSessions'],checkpointSha256=accounts['checkpointSha256']))


def reproduce(project):
    _,catalog = public_readback_selection(project,PUBLISHED)
    if catalog is None:
        raise ValueError('Missing public read-back for the study catalog')
    forward = account_readback(project,ACCOUNT_CHECK)
    if forward['status']!='verified':
        raise ValueError('Missing public read-back for the frozen accounts')
    with TemporaryDirectory(prefix='etf-github-workbench-') as scratch:
        destination = Path(scratch)/'public'
        restored = audit(project,catalog,destination=destination)
        os.environ['ETF_OBSERVATION_ROOT'] = str(destination/'ledger')
        os.environ['ETF_OBSERVATION_ARCHIVE'] = str(destination/'pack/archive')
        import serve_market

        if serve_market.ROOT.resolve()!=project:
            raise ValueError('The dashboard code was loaded from outside the recovered GitHub checkout')
        serve_market.latest()
        with ThreadingHTTPServer(('127.0.0.1',0),serve_market.Handler) as server:
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                checks = verify_service(project,f'http://127.0.0.1:{server.server_port}',
                                        restored['publishedThrough'],forward['proof'])
            finally:
                server.shutdown()
                worker.join()
    return dict(schemaVersion=1,verifiedAt=datetime.now(timezone.utc).isoformat(),
                publicManifestSha256=restored['publishedManifestSha256'],publishedThrough=restored['publishedThrough'],
                accountReadbackReceipt=forward['receipt'],readOnlyLoopback=True,**checks)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',required=True,type=Path)
    args = parser.parse_args()
    print(json.dumps(reproduce(args.project.resolve()),ensure_ascii=False,indent=2,allow_nan=False))
