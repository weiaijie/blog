"""Stage an ETF release registry update from an immutable production readback."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from etf_expansion_release import (
    PRODUCTION_BASE, REGISTRY, ROOT, RUNTIME_RELEASE_DIGEST, check_receipt, check_response, digest,
    registry_sessions, runtime_release_digest, session_dates,
)
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import create, encoded, read, seal, sha, sync_dir, verify_bundle


READBACK_MEMBERS = {'receipt.json', 'response.body'}
PLAN_MEMBERS = {'preparation.json', 'registry.json'}


def proposal(root, profile, admission, readback, observed):
    if not admission.startswith('reports/') or not readback.startswith('reports/'):
        raise ValueError('Use release evidence filed under reports')
    report_blob = safe_path(root, admission).read_bytes()
    report = json.loads(report_blob)
    folder = safe_path(root, readback)
    verify_bundle(folder)
    manifest = read(folder / 'manifest.json')
    if set(manifest) != READBACK_MEMBERS:
        raise ValueError('Readback bundle file set differs')
    receipt = read(folder / 'receipt.json')
    ready = instant(receipt['observedAt'])
    if observed.utcoffset() is None or ready > observed:
        raise ValueError('The release readback is after the verification cutoff')
    if receipt.get('productionBase') != PRODUCTION_BASE:
        raise ValueError('ETF readback does not identify the production workbench')
    funds = check_receipt(root, report, receipt, profile)
    body = (folder / 'response.body').read_bytes()
    if digest(body) != receipt['bodySha256']:
        raise ValueError('The recorded response digest differs')
    check_response(body, report, profile, funds)

    entry = dict(profile=profile, observedAt=receipt['observedAt'], addedSessions=report['addedSessions'],
                 admissionFile=admission, admissionSha256=digest(report_blob),
                 readbackFile=readback+'/receipt.json', readbackSha256=manifest['receipt.json'],
                 responseFile=readback+'/response.body')
    runtime_digest = runtime_release_digest(report, profile)
    if runtime_digest is not None:
        entry[RUNTIME_RELEASE_DIGEST] = runtime_digest
    current_blob = safe_path(root, REGISTRY).read_bytes()
    registry = json.loads(current_blob)
    days = registry_sessions(registry)
    existing = entry in registry['releases']
    proposed = registry
    if not existing:
        if any(instant(release['observedAt']) >= ready for release in registry['releases']):
            raise ValueError('The new ETF readback must follow every existing release')
        if any(day in days for day in session_dates(entry['addedSessions'])):
            raise ValueError('The proposed ETF sessions overlap an existing release')
        proposed = dict(registry, releases=[*registry['releases'], entry])
        registry_sessions(proposed)
    result = dict(status='already_registered' if existing else 'prepared',
                  profile=profile, admission=admission, readback=readback,
                  entry=entry, sourceRegistrySha256=digest(current_blob),
                  proposedRegistrySha256=digest(current_blob if existing else encoded(proposed)),
                  readbackManifestSha256=sha(folder / 'manifest.json'))
    return result, proposed


def prepare(root, output, profile, admission, readback, observed):
    root, output = root.resolve(), output.resolve()
    if output.exists() or output.is_relative_to(root) or root.is_relative_to(output):
        raise ValueError('Stage into a new directory outside the source project')
    result, proposed = proposal(root, profile, admission, readback, observed)
    if result['status'] == 'already_registered':
        return result
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='etf-release-registry-', dir=output.parent) as parent:
        stage = Path(parent) / 'proposal'
        create(stage / 'registry.json', proposed)
        create(stage / 'preparation.json', result)
        seal(stage)
        verify_bundle(stage)
        if output.exists():
            raise ValueError('Registry staging destination appeared during preparation')
        stage.rename(output)
        sync_dir(output.parent)
    return result


def verify(root, stage, observed):
    verify_bundle(stage)
    if set(read(stage / 'manifest.json')) != PLAN_MEMBERS:
        raise ValueError('Registry proposal file set differs')
    result = read(stage / 'preparation.json')
    current, registry = proposal(root, result['profile'], result['admission'], result['readback'], observed)
    if current != result or (stage / 'registry.json').read_bytes() != encoded(registry):
        raise ValueError('The staged ETF registry no longer matches the source registry or verified readback')
    return current


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--output', type=Path)
    mode.add_argument('--verify', type=Path)
    parser.add_argument('--profile')
    parser.add_argument('--admission')
    parser.add_argument('--readback')
    args = parser.parse_args()
    observed = datetime.now(timezone.utc)
    if args.verify:
        if any((args.profile, args.admission, args.readback)):
            parser.error('Verification obtains the evidence names from the sealed proposal')
        result = verify(args.source, args.verify, observed)
    else:
        if not all((args.profile, args.admission, args.readback)):
            parser.error('Staging requires --profile, --admission and --readback')
        result = prepare(args.source, args.output, args.profile, args.admission, args.readback, observed)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
