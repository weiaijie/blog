"""Read a sealed December 11 candidate through an isolated, version-shaped provider."""

import argparse
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re

from collect_etf_expansion import clock
from dec11_market_data import CODES, ROOT, THROUGH, admitted
from etf_expansion_status import daily_status
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import encoded, read, sha, verify_bundle
from verify_etf_expansion_close import verify_registration


RECEIPT_ID = re.compile(r'etf-expansion-2026-12-11-register-\d{8}T\d{6}Z-[a-f0-9]{8}')
CANDIDATE_MEMBERS = {'candidate.json', 'admission.json', 'volume.json'}


@dataclass(frozen=True)
class CandidateProvider:
    """The no-argument provider interface used by existing backtest callers."""

    inputs: tuple
    THROUGH = THROUGH

    def admitted(self):
        return self.inputs


def prepare_provider(candidate: Path | None, observed: datetime):
    if observed.utcoffset() is None or observed > clock():
        raise ValueError('The candidate cutoff needs a timezone and cannot be in the future')
    day = daily_status(ROOT, THROUGH, observed)
    registration = day['phases']['register']
    result = dict(through=str(THROUGH), observedAt=observed.isoformat(), registration=registration,
                  researchAdmission=False, replayVersionPublished=False)
    if registration['state'] != 'captured':
        failed = registration['state'] in ('failed', 'invalid_receipt', 'not_captured')
        state = 'scheduled_registration_unavailable' if failed else 'awaiting_scheduled_registration'
        return dict(result, state=state), None

    blocked = [code for code in CODES if day['evidence']['funds'][code]['admission'] == 'blocked']
    if blocked:
        raise ValueError('Four-ETF candidate has a market evidence conflict: ' + ', '.join(blocked))
    if candidate is None:
        return dict(result, state='awaiting_sealed_candidate'), None

    folder = candidate.resolve()
    if candidate.is_symlink() or folder.is_relative_to(ROOT) or ROOT.is_relative_to(folder):
        raise ValueError('Use the sealed candidate directory outside the source project')
    verify_bundle(folder)
    if set(read(folder / 'manifest.json')) != CANDIDATE_MEMBERS:
        raise ValueError('Candidate sealed file set differs')
    record = read(folder / 'candidate.json')
    receipt = registration['receipt']
    if not isinstance(receipt, str) or not RECEIPT_ID.fullmatch(receipt):
        raise ValueError('Expected the sealed December 11 scheduled registration path')
    bundle = safe_path(ROOT, f'data/snapshots/{receipt}')
    receipt_digest = sha(bundle / 'manifest.json')
    candidate_cutoff = instant(record['observedAt'])
    ready = instant(registration['readyAt'])
    if (record['state'] != 'candidate_prepared' or record['through'] != str(THROUGH)
            or record['registration'] != registration or record['sourceRegisterManifestSha256'] != receipt_digest
            or record['fundCodes'] != sorted(CODES) or not ready <= candidate_cutoff <= observed
            or record['researchAdmission'] is not False or record['replayVersionPublished'] is not False):
        raise ValueError('Candidate date, registration path, cutoff or manifest differs')

    verified = verify_registration(ROOT, bundle, require_scheduled=True)
    if (verified['scheduled'] is not True or verified['day'] != str(THROUGH)
            or verified['readyAt'] != registration['readyAt']
            or verified['receiptManifestSha256'] != receipt_digest
            or verified['registrationChecks']['registrationVersion'] != 2
            or verified['coveredFundIntervals']['159920'] is not None):
        raise ValueError('The verified registration differs from the selected scheduled receipt')

    inputs = admitted(bundle)
    (_, calendar, _, _), audit, (_, volume_checks) = inputs
    if (audit['registration'] != verified or audit['researchAdmission'] is not False
            or audit['replayVersionPublished'] is not False
            or record['historicalSessionCount'] != len(calendar)
            or record['blockedAtOpening'] != audit['replayOpeningBlocked']
            or (folder / 'admission.json').read_bytes() != encoded(audit)
            or (folder / 'volume.json').read_bytes() != encoded(volume_checks)):
        raise ValueError('The sealed candidate differs from independently checked history or volume')
    summary = dict(result, state='isolated_provider_ready', sourceRegisterManifestSha256=receipt_digest,
                   candidateManifestSha256=sha(folder / 'manifest.json'), historicalSessionCount=len(calendar))
    return summary, CandidateProvider(inputs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--as-of', type=instant, default=clock())
    args = parser.parse_args()
    result, _ = prepare_provider(args.candidate, args.as_of)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
