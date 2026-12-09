"""Register GitHub read-back of identified, sealed forward-account publications."""

import argparse
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from observation_public_readback import COMMIT, PREFIX
from readback_clock import check_readback_clock, readback_time
from etf_research.evidence_archive import FORWARD_READBACKS, forward_readback_files, safe_path
from etf_research.forward import PROTOCOL, digest
from etf_research.policy_events import instant
from etf_research.publication import create, encoded, read, sha


ROOT = Path(__file__).resolve().parents[1]
CHECKSUM = re.compile(r'[a-f0-9]{64}')
OPERATION = re.compile(r'reports/operations/\d{8}T\d{6}Z-[a-f0-9]{8}')


def manifest_files(root, folder, names=None):
    manifest = folder+'/manifest.json'
    listed = read(safe_path(root,manifest))
    paths = sorted(listed if names is None else names)
    files = {manifest:sha(safe_path(root,manifest))}
    for name in paths:
        relative = folder+'/'+name
        if sha(safe_path(root,relative)) != listed[name]:
            raise ValueError('Archived account evidence differs: '+relative)
        files[relative] = listed[name]
    return files


def account_evidence(root, operation):
    if not OPERATION.fullmatch(operation):
        raise ValueError('Expected a sealed account operation under reports/operations')
    files = manifest_files(root,operation,('started.json','result.json'))
    source = operation+'/result.json'
    record = read(safe_path(root,source))
    started = read(safe_path(root,operation+'/started.json'))
    output, before, after = (record.get(key) or {} for key in ('result','account_before','account_after'))
    through = output.get('as_of')
    if (record['phase'] != 'success' or record['exit_code'] != 0 or output.get('status') != 'published'
            or record.get('account_changed') is not True or record['operation'] != operation
            or not before or not after or not before['as_of'] < through
            or date.fromisoformat(through).isoformat() != through
            or any(record.get(key)!=value for key,value in started.items())):
        raise ValueError('Operation did not publish a formally bound account extension')
    folder = output['bundle']
    if not re.fullmatch(r'reports/daily/\d{8}T\d{6}-[a-f0-9]{8}',folder):
        raise ValueError('Unexpected forward account bundle path')
    daily = ('admission.json','official_close.json','ready.json','started.json','forward_checkpoint.json')
    files.update(manifest_files(root,folder,daily))
    ready = read(safe_path(root,folder+'/ready.json'))
    initial = read(safe_path(root,folder+'/started.json'))
    state = read(safe_path(root,folder+'/forward_checkpoint.json'))
    available = instant(record['finished_at_utc'])
    checkpoint = state['checkpoint_sha256']
    signed = {key:value for key,value in state.items() if key != 'checkpoint_sha256'}
    if (not CHECKSUM.fullmatch(checkpoint) or digest(signed) != checkpoint or state['real_money'] is not False or
            state['protocol_commit'] != PROTOCOL or
            before['checkpoint'] != initial['previous_checkpoint']
            or sha256(encoded(before)).hexdigest() != ready['previous_pointer_sha256']
            or after != dict(ready['pointer'],bundle_manifest_sha256=files[folder+'/manifest.json'])
            or after['bundle'] != folder or after['checkpoint'] != folder+'/forward_checkpoint.json'
            or through != after['as_of'] or through != state['as_of'] or through != record['account_through']
            or after['checkpoint_sha256'] != checkpoint or record['checkpoint_sha256'] != checkpoint
            or not instant(record['started_at_utc']) <= instant(initial['created_at_shanghai']) <= available):
        raise ValueError('Account checkpoint, operation or clock does not match the original bundle')
    admission = read(safe_path(root,folder+'/admission.json'))
    official = read(safe_path(root,folder+'/official_close.json'))
    inputs = ready['input_sha256']
    price_manifest = 'data/snapshots/'+admission['snapshot']+'/manifest.json'
    officials = [name for name,digest in inputs.items()
                 if name.startswith('data/snapshots/') and name.endswith('/manifest.json')
                 and digest == official['source_manifest_sha256']]
    if admission['admitted'] is not True or admission['through'] != through or len(officials) != 1:
        raise ValueError('Account publication has no unique admitted price and official evidence')
    for name in (price_manifest,officials[0]):
        parent = name.removesuffix('/manifest.json')
        parts = parent.split('/')
        if len(parts) != 3 or sha(safe_path(root,name)) != inputs[name]:
            raise ValueError('Source manifest does not match the publication')
        files.update(manifest_files(root,parent))
    files['PROTOCOL_V1.md'] = inputs['PROTOCOL_V1.md']
    return dict(operation=operation, operationReceiptSha256=files[source],
                checkpointSha256=checkpoint, valuationThrough=through,
                hostReadyAt=available.isoformat(), files=files)


def receipt_path(evidence):
    return f"{FORWARD_READBACKS}/{evidence['checkpointSha256']}-{evidence['operationReceiptSha256']}.json"


def checked_receipt(root, name, proof):
    check_readback_clock(proof)
    evidence = account_evidence(root,proof['operation'])
    if (name != receipt_path(evidence) or proof['schemaVersion'] != 1
            or proof['readbackTransport'] != 'git' or proof['establishesFirstGitHubAvailability'] is not False
            or not COMMIT.fullmatch(proof['commit']) or not COMMIT.fullmatch(proof['readbackBranchTip'])
            or instant(proof['verifiedAt']) < instant(evidence['hostReadyAt'])
            or any(proof[key] != value for key,value in evidence.items())):
        raise ValueError('Registered GitHub read-back does not match its account publication')
    return proof


def register(root, operation, commit, remote, *, clock_host=None, recheck=False):
    if not COMMIT.fullmatch(commit):
        raise ValueError('A full GitHub commit SHA is required')
    evidence = account_evidence(root,operation)
    name = receipt_path(evidence)
    path = safe_path(root,name)
    if recheck or not path.exists():
        from observation_public_readback import verify_fetched_objects

        transport = verify_fetched_objects(root,commit,sorted(evidence['files']),remote,
                                           expected_hashes=evidence['files'])
        clock = readback_time(clock_host)
        proof = dict(schemaVersion=1, commit=commit, establishesFirstGitHubAvailability=False,
                     **transport, **evidence, **clock)
        checked_receipt(root,name,proof)
        if recheck:
            return dict(status='verified_read_only',receipt=name,proof=proof)
        try:
            path.parent.mkdir(parents=True,exist_ok=True)
            with TemporaryDirectory(prefix='.forward-readback-',dir=path.parent.parent) as scratch:
                staged = Path(scratch)/'receipt.json'
                create(staged,proof)
                os.link(staged,path)
            return dict(status='recorded',receipt=name,proof=proof)
        except FileExistsError:
            pass
    proof = checked_receipt(root,name,read(path))
    if proof['commit'] != commit:
        raise ValueError('The original GitHub read-back already uses a different verified commit')
    return dict(status='already_recorded',receipt=name,proof=proof)


def status(root, observed, *, host_ready_through=None, operation=None):
    seen, invalid = {}, []
    for name in forward_readback_files(root):
        try:
            proof = read(safe_path(root,name))
            if (instant(proof['verifiedAt']) > observed
                    or operation is not None and proof['operation'] != operation):
                continue
            verified = checked_receipt(root,name,proof)
            if host_ready_through is not None and instant(verified['hostReadyAt']) > host_ready_through:
                continue
            seen.setdefault(verified['valuationThrough'],[]).append((name,verified))
        except (OSError,ValueError,KeyError,TypeError,ArithmeticError):
            invalid.append(name)
    if not seen:
        return dict(status='unverified' if invalid else 'awaiting_readback', invalidReceipts=invalid)
    latest = seen[max(seen)]
    if len({proof['checkpointSha256'] for _,proof in latest}) != 1:
        return dict(status='conflicting_evidence', invalidReceipts=invalid,
                    conflictingReceipts=sorted(name for name,_ in latest))
    name, proof = min(latest,key=lambda item:(instant(item[1]['verifiedAt']),item[0]))
    return dict(status='verified', receipt=name, invalidReceipts=invalid, proof=proof)


def public_summary(root, observed):
    try:
        recorded = status(root,observed)
    except (OSError,ValueError,KeyError,TypeError):
        return dict(status='unverified', invalidReceipts=1)
    summary = dict(status=recorded['status'], invalidReceipts=len(recorded['invalidReceipts']))
    if recorded['status']=='verified':
        proof = recorded['proof']
        summary.update({key:proof[key] for key in ('valuationThrough','verifiedAt','hostReadyAt','commit')})
        if 'verificationClock' in proof:
            summary['clockSource'] = proof['verificationClock']['source']
        summary['commitUrl'] = 'https://github.com/weiaijie/blog/commit/'+proof['commit']
        summary['receiptUrl'] = ('https://github.com/weiaijie/blog/blob/redesign-pc/'+PREFIX+recorded['receipt'])
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest='command', required=True)
    registration = command.add_parser('record', help='Read the pushed GitHub branch and record a verified receipt')
    registration.add_argument('--operation', required=True)
    registration.add_argument('--commit', required=True)
    registration.add_argument('--git-remote', default='origin')
    registration.add_argument('--clock-host', help='Sample a synchronized Ubuntu SSH clock after GitHub verification')
    registration.add_argument('--recheck', action='store_true', help='Verify again without changing the original receipt')
    query = command.add_parser('status', help='List the latest account date known remotely at the requested time')
    query.add_argument('--as-of', type=instant)
    query.add_argument('--clock-host', help='Use a synchronized Ubuntu SSH clock for the query ceiling')
    args = parser.parse_args()
    try:
        if args.command == 'record':
            result = register(ROOT,args.operation,args.commit,args.git_remote,
                              clock_host=args.clock_host,recheck=args.recheck)
        else:
            now = instant(readback_time(args.clock_host)['verifiedAt'])
            if args.as_of and args.as_of > now:
                parser.error('Read-back cutoff cannot be in the future')
            result = status(ROOT,args.as_of or now)
    except (OSError,ValueError,KeyError,TypeError,subprocess.CalledProcessError) as exc:
        parser.exit(1,str(exc)+'\n')
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))


if __name__ == '__main__':
    main()
