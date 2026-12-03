"""Verify and restore the off-host record of scheduled ETF evidence exports."""
import argparse
from datetime import date
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha
from pack_observation_evidence import merge_packs, restore_ledger, verify
from run_observation_export import BATCH, chain, verify_batch, verify_export_link

ROOT = Path(__file__).resolve().parents[1]
CATALOG = 'reports/research-observation-publication/catalog.json'


def verified_cutoff(published, requested):
    if requested is None:
        return published
    if requested > published:
        raise ValueError('Requested cutoff is later than verified public evidence: ' + published.isoformat())
    return requested


def audit(root, catalog, *, live_spool=None, destination=None, audit_as_of=None):
    if catalog['schemaVersion'] != 1:
        raise ValueError('Unknown public observation catalog version')
    seed = safe_path(root,catalog['seed']['pack'])
    seed_sha = catalog['seed']['manifestSha256']
    if sha(safe_path(seed,'manifest.json')) != seed_sha:
        raise ValueError('Pinned public seed archive manifest changed')
    ceiling = instant(verify(seed)['asOf'])
    previous = seed_sha
    exported = []
    packs = [seed]
    for row in catalog['batches']:
        batch = row['batchId']
        if not BATCH.fullmatch(batch) or (exported and batch <= exported[-1][0]):
            raise ValueError('Public batch IDs must be unique and in chronological order')
        receipt_path = safe_path(root,row['receipt'])
        checksum = sha(receipt_path)
        if checksum != row['receiptSha256']:
            raise ValueError('Public batch receipt changed: '+batch)
        receipt = read(receipt_path)
        pack = safe_path(root,row['pack'])
        previous,ceiling = verify_export_link(pack,receipt,batch,previous,ceiling)
        verify_batch(pack,receipt)
        exported.append((batch,checksum))
        packs.append(pack)
    if catalog['head'] != dict(batchId=exported[-1][0] if exported else None,manifestSha256=previous):
        raise ValueError('Public catalog head does not match the verified chain')
    verified_cutoff(ceiling, audit_as_of)
    result = dict(schemaVersion=1,publishedBatchCount=len(exported),publishedThrough=ceiling.isoformat(),
                  publishedManifestSha256=previous,liveComparison=None)
    if live_spool is not None:
        live = chain(seed,seed_sha,live_spool,full=True)
        batches = live_spool/'batches'
        actual = sorted((path.name,sha(path/'receipt.json')) for path in batches.iterdir()) if batches.exists() else []
        if len(actual) != live['batchCount']:
            raise ValueError('Production export spool advanced during audit; retry after sealing')
        if actual[:len(exported)] != exported:
            raise ValueError('Public evidence is not the exact prefix of the production export chain')
        result['liveComparison'] = dict(sealedBatchCount=live['batchCount'],sealedThrough=live['through'],
                                        unpublishedBatchIds=[batch for batch,_ in actual[len(exported):]])
    if destination is not None:
        directory = destination.resolve()
        if any(directory.is_relative_to(pack.resolve()) for pack in packs):
            raise ValueError('Restore outside public evidence packs')
        directory.mkdir(parents=True,exist_ok=False)
        merged = directory/'pack'
        if len(packs) == 1:
            copytree(seed,merged)
        else:
            merge_packs(packs,merged)
        result['restored'] = restore_ledger(merged,directory/'ledger')
    return result


def verify_session(project, destination, day, through, *, as_of=None):
    """Recompute a scheduled decision and verify opening receipts available by the cutoff."""
    observed = verified_cutoff(instant(through), as_of)
    result = dict(session=str(day), asOf=observed.isoformat(), decision=None, opening=None)
    if day > observed.astimezone(TZ).date():
        status = 'after_requested_cutoff' if as_of is not None else 'after_publication_cutoff'
        return dict(result, status=status)

    from observation_decision_status import FIRST_DECISION, SEALED_INPUT, decision_row
    from observation_labels import check_opens
    from seal_observation_decision import reproduce_decision
    from etf_research.admission import sessions_between
    from etf_research.exchange_calendar import calendar_at
    from etf_research.observation_decision_receipt import DECISIONS

    if day < FIRST_DECISION:
        return dict(result, status='prelaunch')
    root = destination / 'ledger'
    store = destination / 'pack/archive'
    calendar = calendar_at(root, observed)
    if not sessions_between(calendar.ranges, day, day):
        return dict(result, status='not_scheduled')
    decision = decision_row(root, store, day, observed, planned=True)
    if decision['status'] in SEALED_INPUT:
        folder = root / DECISIONS / str(day) / decision['latest']['id']
        result['decision'] = reproduce_decision(root, project, store, folder)
    quotes, references, issues = check_opens(root, store, day, observed)
    result['opening'] = dict(quotes=quotes, receipts=references, issues=issues)
    return dict(result, status=decision['status'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-spool',type=Path,help='Compare with the Ubuntu production export spool')
    parser.add_argument('--restore-to',type=Path,help='Recover a combined pack and ledger in a new directory')
    parser.add_argument('--decision-day', type=date.fromisoformat,
                        help='Recompute one scheduled decision and verify opening receipts from public evidence')
    parser.add_argument('--as-of', type=instant,
                        help='Use an explicit research cutoff within the verified public evidence chain')
    args = parser.parse_args()
    if args.as_of is not None and args.decision_day is None:
        parser.error('--as-of requires --decision-day')
    catalog = read(ROOT/CATALOG)

    def run(destination):
        result = audit(ROOT, catalog, live_spool=args.live_spool, destination=destination, audit_as_of=args.as_of)
        if args.decision_day is not None:
            result['sessionEvidence'] = verify_session(ROOT, destination, args.decision_day,
                                                       result['publishedThrough'], as_of=args.as_of)
        return result

    try:
        if args.decision_day is not None and args.restore_to is None:
            with TemporaryDirectory(prefix='etf-session-evidence-') as working:
                result = run(Path(working) / 'evidence')
        else:
            result = run(args.restore_to)
    except ValueError as error:
        parser.exit(2, str(error) + '\n')
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
