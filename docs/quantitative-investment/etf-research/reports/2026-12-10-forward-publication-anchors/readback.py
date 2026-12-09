"""Record the current GitHub verification time of the audited forward ledger."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from observation_public_readback import COMMIT, PREFIX, verify_fetched_objects
from etf_research.evidence_archive import safe_path
from etf_research.publication import read, sha


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]


def verify(audit, commit, remote):
    evidence = read(audit)
    manifest = evidence['inputManifest']
    last = evidence['releases'][-1]
    checkpoint_path = last['originalBundle']+'/forward_checkpoint.json'
    checkpoint = read(safe_path(PROJECT,checkpoint_path))
    if (checkpoint['checkpoint_sha256'] != last['afterCheckpoint']
            or checkpoint['as_of'] != last['valuationThrough']
            or checkpoint_path not in manifest or last['operation']+'/result.json' not in manifest):
        raise ValueError('The account audit is not bound to the latest verified checkpoint')
    protocol = 'PROTOCOL_V1.md'
    paths = sorted(name for name in manifest if name != protocol)
    if any(sha(safe_path(PROJECT,name)) != manifest[name] for name in paths):
        raise ValueError('The account audit manifest differs from the local evidence')
    proof = verify_fetched_objects(PROJECT,commit,paths,remote)
    # Check the frozen protocol against its archived Git bytes even in CRLF worktrees.
    protocol_bytes = subprocess.check_output(['git','cat-file','blob',f'{commit}:{PREFIX}{protocol}'],cwd=PROJECT)
    if sha256(protocol_bytes).hexdigest() != manifest[protocol]:
        raise ValueError('The frozen protocol differs from the archived Git bytes')
    return dict(schemaVersion=1, verifiedAt=datetime.now(timezone.utc).isoformat(), commit=commit, **proof,
                checkpointSha256=last['afterCheckpoint'], valuationThrough=last['valuationThrough'],
                hostAccountReadyAt=last['actualReadyAt'], auditSha256=sha(audit), filesReadBack=len(manifest),
                establishesFirstGitHubAvailability=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit', type=Path, default=REPORT/'verification.json')
    parser.add_argument('--commit', required=True)
    parser.add_argument('--git-remote', default='origin')
    args = parser.parse_args()
    if not COMMIT.fullmatch(args.commit):
        parser.error('Expected a complete GitHub commit SHA')
    print(json.dumps(verify(args.audit,args.commit,args.git_remote),ensure_ascii=False,indent=2,allow_nan=False))
