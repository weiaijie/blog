"""Stage the sealed source files for one actual ETF expansion collection day."""
import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from collect_etf_expansion import ROOT, SLOTS
from etf_expansion_status import phase_summary, read_attempts
from etf_research.admission import sessions_between
from etf_research.evidence_archive import safe_path
from etf_research.exchange_calendar import calendar_at
from etf_research.policy_events import instant
from etf_research.publication import create, sha
from prepare_forward_publication import copy_bundle
from verify_etf_expansion_close import verify_close, verify_registration


def prepare(root, output, session, observed, *, require_pair=False):
    root, output = root.resolve(), output.resolve()
    if observed.utcoffset() is None:
        raise ValueError('The evidence cutoff requires a timezone')
    if output.is_relative_to(root) or root.is_relative_to(output) or output.exists():
        raise ValueError('Stage into a new directory separate from the active project')
    available = calendar_at(root, observed)
    if not sessions_between(available.ranges, session, session):
        raise ValueError('The requested date is not a verified exchange session')
    attempts = read_attempts(root, observed)[session]
    phases = {phase:phase_summary(session, phase, attempts, observed) for phase in SLOTS}
    selected = [item for item in attempts if item['scheduled'] and item.get('manifestSha256')]
    selected.sort(key=lambda item: instant(item['startedAt']))
    compared = {'close':verify_close, 'register':verify_registration}
    reports = {}
    for phase, summary in phases.items():
        if summary['state'] != 'captured':
            continue
        bundle = safe_path(root, f'data/snapshots/{summary["receipt"]}')
        reports[phase] = compared[phase](root, bundle, require_scheduled=True)
    complete = set(reports) == set(SLOTS)
    base = dict(day=str(session), asOf=observed.isoformat(), completeScheduledPair=complete,
                universeConfigSha256=sha(root/'config/etf_expansion.json'), calendarSha256=available.digest,
                phases=phases, scheduledAttempts=len(selected), comparisons=reports, researchAdmission=False)
    if not selected or (require_pair and not complete):
        return dict(status='awaiting_receipts', **base)
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(prefix='etf-receipt-stage-', dir=output.parent) as directory:
        staged = Path(directory)/'result'
        sources = {}
        for item in selected:
            bundle = safe_path(root, f'data/snapshots/{item["id"]}')
            sources.update(copy_bundle(root, staged/'project', bundle, item['manifestSha256']))
        report = dict(status='prepared', **base, fileSha256=sources)
        create(staged/'preparation.json', report)
        if output.exists():
            raise ValueError('The staging destination appeared during preparation')
        staged.rename(output)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT)
    parser.add_argument('--day', type=date.fromisoformat, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--as-of', type=instant)
    parser.add_argument('--require-pair', action='store_true')
    options = parser.parse_args()
    now = datetime.now(timezone.utc)
    observed = options.as_of or now
    if observed > now:
        parser.error('The evidence cutoff is in the future')
    result = prepare(options.source, options.output, options.day, observed, require_pair=options.require_pair)
    print(json.dumps({key:value for key,value in result.items() if key!='fileSha256'}, ensure_ascii=False, indent=2))
