"""Prepare the December 11 four-ETF replay from the real scheduled registration."""
import argparse
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from etf_expansion_status import daily_status
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import create, seal, sha, sync_dir, verify_bundle
from interactive_backtest import encode
from verify_dec11_replay_inputs import ROOT, CODES, DAY as THROUGH, checked_inputs


def admitted(register_bundle):
    if register_bundle is None:
        raise ValueError('A sealed December 11 scheduled registration is required')
    proof, prior, checked_bars, shares, volume_checks = checked_inputs(register_bundle)
    (base, calendar, old_bars, old_halts), prior_audit, (old_volume, _) = prior
    bars = {code: {**old_bars[code], THROUGH: checked_bars[code][THROUGH]} for code in CODES}
    sessions = (*calendar, THROUGH)
    halts = old_halts | {(THROUGH, code) for code in proof['replayOpeningBlocked']}
    domestic_bars = {code: bars[code] for code in base.bars}
    merged = replace(base, sessions=(*base.sessions, THROUGH), bars=domestic_bars,
                     provenance=dict(base.provenance, end=str(THROUGH), session_count=len(base.sessions) + 1))
    # The technical factor history already covers the two domestic funds.
    volume = {code: {**history, THROUGH: shares[code][THROUGH]} for code, history in old_volume.items()}
    audit = dict(
        proof,
        through=str(THROUGH), priorThrough=proof['previousThrough'], addedSessions=[str(THROUGH)],
        openingHalts=[str(THROUGH)] if proof['replayOpeningBlocked'] else [],
        unchangedOverlap={code: row['unchangedOverlap'] for code, row in proof['quotes'].items()},
        volumeChecks={code: volume_checks[code] for code in old_volume},
        offshoreVolumeChecks={
            code: dict(volume_checks[code], shares=shares[code][THROUGH])
            for code in CODES if code not in old_volume
        },
        unknown=prior_audit['unknown'],
    )
    return (merged, sessions, bars, halts), audit, (volume, audit['volumeChecks'])


def prepare(output, observed):
    output = output.resolve()
    if (output.exists() or output.is_relative_to(ROOT) or ROOT.is_relative_to(output)):
        raise ValueError('Use a new candidate directory outside the source project')
    if observed.utcoffset() is None:
        raise ValueError('The candidate cutoff must include a timezone')
    day = daily_status(ROOT, THROUGH, observed)
    registration = day['phases']['register']
    outcome = dict(through=str(THROUGH), observedAt=observed.isoformat(),
                   registration=registration, researchAdmission=False, replayVersionPublished=False)
    if registration['state'] != 'captured':
        blocked = registration['state'] in ('failed', 'not_captured')
        return dict(outcome, state='scheduled_registration_unavailable' if blocked else 'awaiting_scheduled_registration')
    bundle = safe_path(ROOT, f'data/snapshots/{registration["receipt"]}')
    (_, calendar, bars, _), audit, (_, volume_checks) = admitted(bundle)
    if (audit['registration']['readyAt'] != registration['readyAt']
            or instant(registration['readyAt']) > observed
            or audit['registration']['receiptManifestSha256'] != sha(bundle / 'manifest.json')):
        raise ValueError('The validated registration differs from the selected scheduled receipt')

    outcome.update(state='candidate_prepared', historicalSessionCount=len(calendar),
                   sourceRegisterManifestSha256=audit['registration']['receiptManifestSha256'],
                   fundCodes=sorted(bars), blockedAtOpening=audit['replayOpeningBlocked'])
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='etf-replay-candidate-', dir=output.parent) as parent:
        staged = Path(parent) / 'candidate'
        create(staged / 'candidate.json', outcome)
        create(staged / 'admission.json', audit)
        create(staged / 'volume.json', volume_checks)
        seal(staged)
        verify_bundle(staged)
        if output.exists():
            raise ValueError('The candidate destination appeared during preparation')
        staged.rename(output)
        sync_dir(output.parent)
    return outcome


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(encode(prepare(args.output, datetime.now(timezone.utc))).decode())
