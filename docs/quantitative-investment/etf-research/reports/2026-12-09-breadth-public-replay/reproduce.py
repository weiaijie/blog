"""Restore the three published 2026-12-08 breadth attempts and reconcile outputs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from audit_sse_market_breadth import replay
from observation_breadth_status import metrics
from run_sse_market_breadth_pilot import SERVICE, SLOTS, TIMER
from etf_research.evidence_archive import restore
from etf_research.forward_timer import confirmed_service_activation
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha, verify_bundle


REPORT = Path(__file__).resolve().parent
PREVIOUS = REPORT.parent / '2026-12-08-breadth-suspension-audit'
PACK_SHA256 = '961d01dadc6ca60b79707769dbab750f1f845f14b5f092890ca4ded0d74c8e9a'


def verify_attempt(store, working, expected, mode):
    receipt = expected['delivery']
    snapshot = receipt['snapshot']
    receipt_path = store / 'delivery' / f'{snapshot}.json'
    if receipt != read(receipt_path) or receipt['mirrorStatus'] != 'verified':
        raise ValueError('Pack delivery differs from the original report')
    target = working / snapshot
    restored = restore(store, snapshot, target)
    evidence = target / 'evidence'
    verify_bundle(evidence)
    began, captured = (read(evidence / name) for name in ('started.json', 'result.json'))
    if (sha(evidence / 'manifest.json') != receipt['evidenceManifestSha256']
            or began['mode'] != mode or began['trigger'] != receipt['trigger']
            or not instant(began['startedAt']) <= instant(captured['checkedAt']) <= instant(receipt['checkedAt'])):
        raise ValueError('Run mode, manifest or clocks differ from the archived delivery')

    activated = None
    if mode == 'scheduled':
        activated = confirmed_service_activation(
            began['trigger'], expected['run'], began['startedAt'], timer=TIMER, service=SERVICE,
        )
        if activated is None or activated.astimezone(TZ).time().replace(second=0, microsecond=0) not in SLOTS:
            raise ValueError('Archive does not confirm the scheduled invocation')

    collection = evidence / 'collection'
    if replay(collection) != captured:
        raise ValueError('Original saved collection does not replay')
    review = None
    if mode == 'scheduled':
        if captured != expected['original']:
            raise ValueError('Scheduled failure differs from the original report')
        review = replay(collection, recheck_blocked=True)
        without_recheck_clock = {key: value for key, value in review.items() if key != 'recheckedAt'}
        if without_recheck_clock != {key: value for key, value in expected['rechecked'].items() if key != 'recheckedAt'}:
            raise ValueError('Offline counters differ from the documented recheck')
    sample = metrics(review or captured)
    if mode == 'manual':
        selected = expected['after']['referenceSample']
        if captured['status'] != 'verified_pilot' or sample != {key: selected[key] for key in sample}:
            raise ValueError('Verified manual sample differs from the documented reference')

    return dict(run=expected['run'], snapshot=snapshot, mode=mode, restoredFiles=restored['verified_files'],
                deliverySha256=sha(receipt_path), readyAt=receipt['checkedAt'],
                timerActivatedAt=activated.isoformat() if activated else None,
                originalStatus=captured['status'], originalFailure=captured.get('failure'),
                replayStatus=(review or captured)['status'], sample=sample)


def reproduce():
    package = REPORT / 'breadth-evidence.zip'
    if sha(package) != PACK_SHA256:
        raise ValueError('Public breadth archive SHA256 differs')
    existing = read(PREVIOUS / 'verification.json')
    manual = read(PREVIOUS / 'manual-verification.json')
    with TemporaryDirectory(prefix='etf-breadth-public-') as folder:
        working = Path(folder)
        store = working / 'archive'
        with ZipFile(package) as archive:
            archive.extractall(store)
        attempts = [verify_attempt(store, working, entry, 'scheduled') for entry in existing['originalAttempts']]
        attempts.append(verify_attempt(store, working, manual, 'manual'))
    attempts.sort(key=lambda row: instant(row['readyAt']))
    if len(attempts) != 3 or any(row['sample'] != attempts[-1]['sample'] for row in attempts):
        raise ValueError('Three public breadth attempts must agree after recheck')
    return dict(schemaVersion=1, packageSha256=PACK_SHA256, attempts=attempts, researchOnly=True)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, allow_nan=False, indent=2))
