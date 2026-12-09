"""Reproduce the first-fold training candidates from their original public evidence."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import audit, reproduce_training_labels
from observation_public_readback import public_readback_selection
from observation_training_coverage import training_coverage
from etf_research.evidence_archive import safe_path
from etf_research.observation_experiment import VARIANTS
from etf_research.policy_events import instant
from etf_research.publication import read


def missing_features(root, row, decision):
    inputs = read(safe_path(root, decision['path'] + '/records/inputs.json'))
    unavailable = {name for name, vector in row['vectors'].items() if vector is None}
    absent = {name for variant in unavailable for name in VARIANTS[variant] if decision['cells'][name] is None}
    missing = {}
    for name in sorted(absent):
        info = inputs['gaps'].get(name)
        if not isinstance(info, dict):
            missing[name] = dict(reason=info or 'not_available_at_decision')
            continue
        missing[name] = dict(reason=info['reason'])
        policy = info.get('reviewedScope')
        if policy is not None:
            missing[name]['coverage'] = {key: policy[key] for key in ('coveredIntervals', 'expectedIntervals')}
    return dict(groups=sorted(unavailable), features=missing)


def audit_candidates(project, root, store, observed):
    coverage = training_coverage(root, store, observed, include_calendar_capacity=True, include_candidate_inputs=True)
    cohort = coverage.pop('candidateInputs', None)
    if cohort is None:
        return dict(coverage=coverage, verifiedCandidates=0, candidates=[])
    decisions = {}
    proof = reproduce_training_labels(project, root, store, cohort, {}, decision_features=decisions)
    for original, checked in zip(cohort['rows'], proof['windows'], strict=True):
        decision = decisions[original['decisionArchiveSha256']]
        checked['availableGroups'] = [name for name, vector in original['vectors'].items() if vector is not None]
        checked['unavailableInputs'] = missing_features(root, original, decision)
    return dict(coverage=coverage, verifiedCandidates=proof['verified'], candidates=proof['windows'],
                candidateCutoff=cohort['trainingCutoff'])


def reconcile(project, observed, *, manifest=None):
    readback, catalog = public_readback_selection(project, observed)
    if catalog is None:
        raise ValueError('No verified GitHub evidence is available at the selected time')
    if manifest is not None and readback['manifestSha256'] != manifest:
        raise ValueError('The verified GitHub read-back selected a different manifest')
    with TemporaryDirectory(prefix='etf-training-candidates-') as directory:
        restored = Path(directory)/'evidence'
        publication = audit(project, catalog, destination=restored)
        cutoff = instant(publication['publishedThrough'])
        proof = audit_candidates(project, restored/'ledger', restored/'pack/archive', cutoff)
    return dict(schemaVersion=1, publicReadbackAsOf=observed.isoformat(), publication=readback, **proof)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--public-readback-as-of', type=instant, required=True)
    parser.add_argument('--manifest', help='Require this exact manifest at the selected read-back time')
    args = parser.parse_args()
    if args.public_readback_as_of > datetime.now(timezone.utc):
        parser.error('The evidence cutoff cannot be in the future')
    try:
        proof = reconcile(args.project.resolve(), args.public_readback_as_of, manifest=args.manifest)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, str(error)+'\n')
    print(json.dumps(proof, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
