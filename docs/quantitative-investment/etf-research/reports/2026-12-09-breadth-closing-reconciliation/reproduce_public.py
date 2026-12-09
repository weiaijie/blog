"""Reconcile the December 8 and 9 Shanghai closes using only public Git evidence."""

from datetime import datetime, time, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from observation_breadth_status import eligible_slot, metrics
from reproduce import DAY, PRIOR, PROJECT, compare_directions, scope_turnover, stock_panel
from etf_research.evidence_archive import object_path, read_archive_manifest, restore, safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha, verify_bundle


REPORT = Path(__file__).resolve().parent
PREVIOUS_PACK = REPORT.parent / '2026-12-09-breadth-public-replay' / 'breadth-evidence.zip'
CURRENT_PACK = REPORT / 'breadth-evidence.zip'
PREVIOUS_SHA256 = '961d01dadc6ca60b79707769dbab750f1f845f14b5f092890ca4ded0d74c8e9a'
CURRENT_SHA256 = '3b31404fcf6e4aa4cfbfb9891c5933c1d57d68f0cfb002e54a6f51192e8eb28c'
VERIFICATION_SHA256 = 'bccd83bf3c51add7cf1581da6aeff2af7541747f5120d69987cd72050ec41c1e'
TURNOVER_CAPTURE = PROJECT / 'data/snapshots/20261209T095715Z-breadth-turnover-crosscheck'
MANUAL_VERIFICATION = REPORT.parent / '2026-12-08-breadth-suspension-audit' / 'manual-verification.json'


def unpack_snapshot(package, package_sha, snapshot, store, *, scheduled=False):
    if sha(package) != package_sha:
        raise ValueError(f'Public archive hash differs: {package.parent.name}')
    with ZipFile(package) as archive:
        def unpack(name):
            path = safe_path(store, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(archive.read(name))
            return path

        unpack(f'snapshots/{snapshot}.json.gz')
        manifest, _, inventory = read_archive_manifest(store, snapshot)
        delivery_name = f'delivery/{snapshot}.json'
        delivery = read(unpack(delivery_name))
        if delivery['snapshot'] != snapshot or delivery['mirrorStatus'] != 'verified':
            raise ValueError('Delivery does not identify the mirrored snapshot')
        objects = {object_path(store, row['sha256']).relative_to(store).as_posix()
                   for row in inventory['files'].values()}
        for name in sorted(objects):
            unpack(name)
        if scheduled:
            mirror_name = f"mirror-receipts/{snapshot}/{delivery['mirrorReceiptSha256']}.json"
            receipt = unpack(mirror_name)
            verify_mirror_receipt(receipt, manifest, inventory, delivery)
            expected_members = objects | {manifest.relative_to(store).as_posix(), delivery_name, mirror_name}
            if sorted(archive.namelist()) != sorted(expected_members):
                raise ValueError('Scheduled pack contains unexpected entries')
    return delivery


def verify_mirror_receipt(path, manifest, inventory, delivery):
    receipt = read(path)
    if (sha(path) != delivery['mirrorReceiptSha256'] or receipt['status'] != 'verified'
            or receipt['snapshot'] != delivery['snapshot'] or receipt['result']['snapshot'] != delivery['snapshot']
            or receipt['source_manifest_sha256'] != sha(manifest)
            or receipt['result']['verified_files'] != len(inventory['files'])
            or not instant(inventory['created_at_utc']) <= instant(receipt['started_at_utc'])
            <= instant(receipt['finished_at_utc']) <= instant(delivery['checkedAt'])):
        raise ValueError('Mirror receipt does not match delivery and snapshot')


def restored_close(package, digest, details, work, day, mode):
    side = work / day.isoformat()
    store = side / 'archive'
    snapshot = details['snapshot']
    delivery = unpack_snapshot(package, digest, snapshot, store, scheduled=mode == 'scheduled')
    target = side / 'restored'
    if restore(store, snapshot, target) != details:
        raise ValueError(f'Restoration does not match the original audit for {day}')
    evidence = target / 'evidence'
    verify_bundle(evidence)
    began = read(evidence / 'started.json')
    origin = read(evidence / 'result.json')
    if (sha(evidence / 'manifest.json') != delivery['evidenceManifestSha256'] or began['mode'] != mode
            or began['trigger'] != delivery['trigger'] or began['day'] != str(day)
            or not instant(began['startedAt']) <= instant(origin['checkedAt']) <= instant(delivery['checkedAt'])):
        raise ValueError(f'Delivery does not match the original sealed collection for {day}')
    collection = evidence / 'collection'
    proof, selected, control, amounts = stock_panel(collection, day)
    if proof != origin:
        raise ValueError(f'Collection does not reproduce its original result for {day}')
    return dict(proof=proof, selected=selected, control=control, amounts=amounts, delivery=delivery,
                started=began, collectionManifestSha256=sha(collection / 'manifest.json'))


def verify_scheduled_delivery(current, scheduled, observed):
    delivery = current['delivery']
    timer = read(REPORT / 'timer-receipt.json')
    event, = (event for event in timer['events'] if event.get('_TRANSPORT') == 'stdout')
    run = scheduled['run']
    ready = instant(delivery['checkedAt'])
    message = json.loads(event['MESSAGE'])
    expected_message = dict(day=str(DAY), run=run, mode='scheduled', status='verified_pilot', delivery=delivery)
    if (event.get('_SYSTEMD_INVOCATION_ID') != run or message != expected_message
            or timer['systemd']['Result'] != 'success' or timer['systemd']['ExecMainStatus'] != '0'
            or eligible_slot(current['started'], run) != scheduled['scheduledAt']
            or delivery['snapshot'] != scheduled['snapshot'] or ready != instant(scheduled['readyAt'])
            or ready - timedelta(microseconds=1) != instant(scheduled['beforeReadyAt']) or ready > observed):
        raise ValueError('Original scheduled sample and archived delivery do not agree')


def reproduce():
    report_path = REPORT / 'verification.json'
    if sha(report_path) != VERIFICATION_SHA256:
        raise ValueError('Use the original Git bytes of verification.json (preserve LF line endings)')
    expected = read(report_path)
    observed = instant(expected['asOf'])
    snapshots = expected['restoration']
    with TemporaryDirectory(prefix='etf-breadth-public-closing-') as temporary:
        work = Path(temporary)
        previous = restored_close(PREVIOUS_PACK, PREVIOUS_SHA256, snapshots['previous'], work, PRIOR, 'manual')
        current = restored_close(CURRENT_PACK, CURRENT_SHA256, snapshots['current'], work, DAY, 'scheduled')
    prior_delivery = previous['delivery']
    if (prior_delivery != read(MANUAL_VERIFICATION)['delivery']
            or prior_delivery['snapshot'] != expected['previousSnapshot']
            or instant(prior_delivery['checkedAt']) > datetime.combine(DAY, time(8, 52), TZ)):
        raise ValueError('Previous manual reference was not verified at the registered cutoff')
    verify_scheduled_delivery(current, expected['scheduled'], observed)
    comparison = compare_directions(previous['selected'], current['selected'])
    control = dict(previous=previous['control'], current=current['control'])
    turnover = scope_turnover(TURNOVER_CAPTURE, current['amounts'], observed)
    if (previous['proof'] != expected['previous'] or current['proof'] != expected['current']
            or current['collectionManifestSha256'] != expected['currentCollectionManifestSha256']
            or comparison != expected['comparison'] or control != expected['control']
            or turnover != expected['marketTurnoverDiagnostic']):
        raise ValueError('Offline reconciliation differs from the published audit')
    return dict(schemaVersion=1, researchOnly=True, asOf=expected['asOf'], originalVerificationSha256=VERIFICATION_SHA256,
                packageSha256=dict(previous=PREVIOUS_SHA256, current=CURRENT_SHA256),
                restoration=snapshots, scheduled=expected['scheduled'],
                samples=dict(previous=metrics(previous['proof']), current=metrics(current['proof'])),
                comparison=comparison, control=control, marketTurnoverDiagnostic=turnover)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, allow_nan=False, indent=2))
