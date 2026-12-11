"""Verify immutable sub-bundles from interrupted ETF expansion attempts."""

from datetime import datetime, timezone
from hashlib import sha256
import json
from os import fsync, link
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from etf_research.policy_events import instant
from etf_research.publication import create, read, sha, sync_dir, verify_bundle

STAGES = ('primary', 'retries')
BODY = re.compile(r'[a-z0-9_]+\.body')
DIGEST = re.compile(r'[a-f0-9]{64}')


def _file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'Invalid capture fragment file: {path.name}')
    return path


def _directory(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f'Invalid capture fragment directory: {path.name}')
    return path


def _start(attempt):
    path = _file(_directory(attempt) / 'started.json')
    content = path.read_bytes()
    return instant(json.loads(content)['startedAt']), sha256(content).hexdigest()


def _members(attempt, stage):
    folder = _directory(attempt / stage)
    manifest_path = _file(folder / 'manifest.json')
    manifest_sha = sha(manifest_path)
    manifest = read(manifest_path)
    if (not isinstance(manifest, dict) or 'requests.json' not in manifest
            or any(name != 'requests.json' and not BODY.fullmatch(name) for name in manifest)
            or any(not isinstance(digest, str) or not DIGEST.fullmatch(digest) for digest in manifest.values())):
        raise ValueError(f'Invalid capture fragment manifest: {stage}')
    members = {_file(path).name for path in folder.iterdir()}
    if members != {*manifest, 'manifest.json'}:
        raise ValueError(f'Capture fragment membership changed: {stage}')
    verify_bundle(folder)
    requests = read(folder / 'requests.json')
    if not isinstance(requests, list):
        raise ValueError(f'Invalid capture fragment requests: {stage}')
    bodies = {row['name'] + '.body': row['sha256'] for row in requests}
    if (len(bodies) != len(requests)
            or bodies != {name: digest for name, digest in manifest.items() if name != 'requests.json'}
            or sha(manifest_path) != manifest_sha):
        raise ValueError(f'Capture fragment original request proof changed: {stage}')
    if any((folder / (row['name'] + '.body')).stat().st_size != row['bytes'] for row in requests):
        raise ValueError(f'Capture fragment response sizes differ: {stage}')
    requested = tuple(instant(row['requested_at_utc']) for row in requests)
    return manifest_sha, tuple(f'{stage}/{name}' for name in sorted(members)), requested


def write_fragment(attempt, stage, *, clock=lambda: datetime.now(timezone.utc)):
    """Witness a complete capture stage without sealing or promoting the attempt."""
    if stage not in STAGES:
        raise ValueError('Unknown capture fragment stage')
    started, started_sha = _start(attempt)
    manifest_sha, members, requested = _members(attempt, stage)
    for name in members:
        with (attempt / name).open('rb') as member:
            fsync(member.fileno())
    sync_dir(attempt / stage)
    ready = clock()
    if ready.utcoffset() is None or ready < started or any(not started <= at <= ready for at in requested):
        raise ValueError('Invalid capture fragment readiness time')
    witness = dict(schemaVersion=1, stage=stage, readyAt=ready.isoformat(),
                   manifestSha256=manifest_sha, startedSha256=started_sha)
    filename = f'capture-{stage}.json'
    # Publish the complete file without replacing a prior witness or adding a transient
    # file to the attempt that another reader might mistake for raw evidence.
    with TemporaryDirectory(prefix='.etf-capture-proof-', dir=attempt.parent) as temporary:
        draft = Path(temporary) / filename
        create(draft, witness)
        link(draft, attempt / filename)
        sync_dir(attempt)
    return witness


def read_fragments(attempt, observed):
    """Return only immutable request fragments verifiable at the supplied cutoff."""
    if observed.utcoffset() is None:
        raise ValueError('Capture fragment cutoff requires a timestamp with offset')
    try:
        started, started_sha = _start(attempt)
    except (OSError, ValueError, TypeError, KeyError):
        return {}
    result = {}
    for stage in STAGES:
        filename = f'capture-{stage}.json'
        try:
            proof = read(_file(attempt / filename))
            ready = instant(proof['readyAt'])
            if (type(proof['schemaVersion']) is not int or proof['schemaVersion'] != 1
                    or proof['stage'] != stage or proof['startedSha256'] != started_sha
                    or not started <= ready <= observed):
                continue
            manifest_sha, members, requested = _members(attempt, stage)
            if proof['manifestSha256'] == manifest_sha and all(started <= at <= ready for at in requested):
                result[stage] = (filename, *members)
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return result
