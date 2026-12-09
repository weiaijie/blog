"""Restore an archived Workbench plus the verified later release in an isolated directory."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
import time
from urllib.parse import urlencode
from urllib.request import urlopen

from archive_evidence import mirror_status
from backup_independent_observations import recover
from observation_public_readback import CATALOG
from sync_observation_public_catalog import sync
from etf_research.evidence_archive import compare, restore, safe_path
from etf_research.publication import read, sha, verify_bundle
from etf_research.workbench_assets import workbench_assets


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
FULL_ID = '76abe3b3b3ecc0bf21c4ab9a85c579b235dfb41feff07c73ba8a02d38b467ddb'
STUDY_ID = 'd5ab61b404cc25badc630f0305df2c5a8f207307d3c4831ae0dece9db56951df'
RELEASE = REPORT.parent/'2026-12-09-sample-ledger-workbench'
POLICY_RELEASE = REPORT.parent/'2026-12-09-csrc-review-workbench'
DEPLOYMENT = RELEASE/'deployment.json'
READ_CUTOFF = '2026-12-09T23:16:00+08:00'
POINTERS = ('config/active_run.json','site/operation_status.json')
REGISTRY = 'config/observation_policy_audits.json'


def policy_dependencies():
    registry = read(PROJECT/REGISTRY)
    files = {}
    for item in registry['audits']:
        relative = item['bundle']
        source = safe_path(PROJECT, relative)
        manifest = source/'manifest.json'
        if sha(manifest) != item['manifestSha256']:
            raise ValueError('Original title audit manifest differs from its registry')
        verify_bundle(source)
        files[relative+'/manifest.json'] = item['manifestSha256']
        files.update({relative+'/'+name:digest for name,digest in read(manifest).items()})
    for item in (*registry['sourceAudits'], *registry['csrcSourceAudits']):
        relative = item['bundle']+'/verification.json'
        files[relative] = item['verificationSha256']
        report = read(safe_path(PROJECT, relative))
        for key in ('sourceSnapshot','directorySnapshot'):
            if key not in item:
                continue
            relative = 'data/snapshots/'+item[key]
            source = safe_path(PROJECT, relative)
            digest = report['snapshotManifests'][item[key]]
            if sha(source/'manifest.json') != digest:
                raise ValueError('Registered official policy source differs from the published review')
            verify_bundle(source)
            files[relative+'/manifest.json'] = digest
            files.update({relative+'/'+name:value for name,value in read(source/'manifest.json').items()})
    return files


def overlay(runtime):
    prior = read(POLICY_RELEASE/'deploy-hashes.json')
    newer = read(RELEASE/'deploy-hashes.json')
    candidates = {k:v for k,v in prior.items() if not k.startswith('site/workbench/')}
    candidates.update(policy_dependencies())
    candidates.update(newer)
    for name,digest in candidates.items():
        original, target = safe_path(PROJECT,name), safe_path(runtime,name)
        if sha(original) != digest:
            raise ValueError(f'Published Workbench release bytes differ for {name}')
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(original.read_bytes())
    if any(sha(safe_path(runtime,name))!=digest for name,digest in candidates.items()):
        raise ValueError('Restored Workbench differs from the verified release')
    return dict(releaseFiles=len(newer), totalFiles=len(candidates),
                releaseManifestSha256=sha(RELEASE/'deploy-hashes.json'))


def query(base, endpoint, **parameters):
    target = endpoint+('?' + urlencode(parameters) if parameters else '')
    with urlopen(base+target,timeout=35) as response:
        data=response.read()
    return json.loads(data), dict(target=target,sha256=sha256(data).hexdigest())


def recovered_http(runtime, independent):
    with socket.socket() as scratch:
        scratch.bind(('127.0.0.1',0))
        port=scratch.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    environment=dict(os.environ, ETF_OBSERVATION_ROOT=str(independent/'ledger'),
                     ETF_OBSERVATION_ARCHIVE=str(independent/'live-pack/archive'),
                     PYTHONDONTWRITEBYTECODE='1', PYTHONPATH='src:scripts')
    with TemporaryFile() as logs:
        process=subprocess.Popen([sys.executable,'scripts/serve_market.py','--bind','127.0.0.1','--port',str(port)],
                                 cwd=runtime,env=environment,stdout=logs,stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise ValueError('Recovered dashboard failed to start')
                try:
                    with socket.create_connection(('127.0.0.1',port),timeout=.2):
                        break
                except OSError:
                    time.sleep(.2)
            else:
                raise ValueError('Recovered dashboard did not open its isolated listener')
            observation, observation_proof = query(base,'/api/v1/research/observation',asOf=READ_CUTOFF)
            policy, policy_proof = query(base,'/api/v1/research/observation/policy-queue',asOf=READ_CUTOFF)
            forward, forward_proof = query(base,'/api/v1/research/forward-milestones',asOf=READ_CUTOFF)
            coverage = policy['coverageAudit']
            if (observation['publicEvidence']['batchCount']!=13 or len(coverage['sourceFindings'])!=4
                    or coverage['invalidEvidence'] or len(policy['reviewSummary']['independentEventIds'])!=1):
                raise ValueError('Recovered public evidence or policy coverage differs from the published chain')
            expected_checkpoint = read(DEPLOYMENT)['liveRuntime']['checkpointSha256']
            if (len(forward['progress'])!=18 or forward['valuationSessions']!=25
                    or forward['checkpointSha256']!=expected_checkpoint or forward['realMoney'] is not False):
                raise ValueError('Recovered endpoint differs from the 18-account frozen checkpoint')
            cli = subprocess.check_output([sys.executable,str(RELEASE/'verify_api.py'),'--base',base],
                                          cwd=PROJECT,env=environment)
            assets = workbench_assets(runtime/'site')
            for path,(filename,_) in assets.items():
                with urlopen(base+path,timeout=25) as response:
                    if sha256(response.read()).hexdigest()!=sha(runtime/'site'/filename):
                        raise ValueError(f'Recovered HTTP asset differs from published release: {path}')
            return dict(fixture='loopback_only', staticResponses=len(assets),
                        sampleLedger=json.loads(cli), observation=observation_proof, policy=policy_proof,
                        forward=dict(forward_proof, day=forward['asOf'], accounts=len(forward['progress']),
                                     valuationSessions=forward['valuationSessions'], checkpointSha256=expected_checkpoint),
                        publicBatches=13, officialPolicyEvents=1, reviewedSourceGaps=4)
        except Exception:
            logs.seek(0)
            sys.stderr.buffer.write(logs.read())
            raise
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)


def reproduce(primary, mirror, study):
    started=datetime.now(timezone.utc)
    receipt=mirror_status(primary,FULL_ID)
    if (receipt['status']!='verified'
            or receipt['receipt_sha256']!='c1a94c22a216bb62fdd93476b94ffb26154233be363711abc1c9eefabfd4f359'):
        raise ValueError('Missing original whole-project mirror receipt')
    with TemporaryDirectory(prefix='etf-workbench-recovery-') as directory:
        base=Path(directory)
        runtime, independent = base/'project', base/'independent'
        full_release=restore(mirror,FULL_ID,runtime)
        baseline=compare(primary,FULL_ID,runtime)
        if baseline['added'] or baseline['conflicts'] or baseline['identical']!=full_release['verified_files']:
            raise ValueError('Restored mirror differs from the main-disk immutable snapshot')
        expected=read(DEPLOYMENT)['preserved']['researchPointerSha256']
        for name in POINTERS:
            if sha(runtime/name)!=expected[name]:
                raise ValueError(f'Recovered account or job pointer differs for {name}')
        study_release=recover(study,STUDY_ID,independent)
        if study_release['nightExports']['batchCount']!=13:
            raise ValueError('Independent recovery does not contain the expected 13-batch export')
        release=overlay(runtime)
        public=sync(PROJECT,runtime,spool=independent/'exports')
        if sha(runtime/CATALOG)!=expected[CATALOG]:
            raise ValueError('Recovered public catalog differs from the deployed Workbench')
        acceptance=recovered_http(runtime,independent)
    return dict(schemaVersion=1, startedAt=started.isoformat(), verifiedAt=datetime.now(timezone.utc).isoformat(),
                fullArchive=full_release, mirrorReceiptSha256=receipt['receipt_sha256'],
                filesMatchingPrimary=baseline['identical'], independentBackup=study_release,
                overlay=release, publicReadback=public, sharedReadback=acceptance,
                pointers={name:expected[name] for name in POINTERS})


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('primary','mirror','study'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(reproduce(args.primary,args.mirror,args.study),ensure_ascii=False,indent=2,allow_nan=False))
