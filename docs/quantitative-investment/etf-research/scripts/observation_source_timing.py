"""Compare scheduled source readiness with sealed decisions and an evening-only replay."""
import argparse
from collections import Counter
from datetime import date, datetime, time, timezone
import json
from pathlib import Path

from observation_continuity import audit as continuity
from observation_decision_status import SEALED_INPUT, decision_row
from observation_inputs import assemble
from observation_monthly import SOURCES, availability
from observation_status import archive_index, production_paths, view_attempt
from seal_observation_decision import feature_state, reproduce_decision
from etf_research.observation_decision_receipt import DECISIONS
from etf_research.policy_events import TZ, instant
from etf_research.publication import read

PROJECT = Path(__file__).resolve().parents[1]
EVENING = time(22, 20)


def source_timing(attempts, evening, decision, observed):
    verified = [attempt for attempt in attempts if
                attempt['qualificationEvidence']['timer']['state']=='scheduled_slot_verified']
    sources = {}
    for key in SOURCES:
        source = availability(verified,key,decision,observed)
        ready = instant(source['readyAt']).astimezone(TZ) if source['readyAt'] else None
        if ready is None:
            timing = 'unverified'
        elif ready <= evening:
            timing = 'same_evening'
        elif decision is None:
            timing = 'decision_not_verified'
        elif ready <= decision:
            timing = 'later_before_decision'
        else:
            timing = 'after_decision'
        sources[key] = dict(timing=timing,firstVerifiedAt=ready.isoformat() if ready else None,
                            archiveSha256=source['archiveSha256'])
    return sources


def replay_comparison(project, root, store, day, evening, observed):
    decision = decision_row(root,store,day,observed,planned=True)
    if decision['status'] not in SEALED_INPUT:
        return dict(status=decision['status'])
    latest = decision['latest']
    folder = root/DECISIONS/day.isoformat()/latest['id']
    real = reproduce_decision(root,project,store,folder)
    saved = read(folder/'records/inputs.json')
    actual_cutoff = instant(real['reproducedAtCutoff']).astimezone(TZ)
    if actual_cutoff<=evening or saved['anchorDay']!=evening.date().isoformat():
        raise ValueError('Decision timing does not match the preceding exchange session')
    reduced = assemble(project,root,store,day,evening,computed=evening,
                       recover_transport=saved.get('transportRecoveryVersion')==1)
    limits = dict(prices=project,observations=root,archive=store)
    evening_variants, actual_variants = feature_state(reduced,limits), real['availableVariants']
    return dict(status=decision['status'],entryDay=day.isoformat(),
                actualCutoffAt=actual_cutoff.isoformat(),
                decisionArchiveSha256=latest['archiveSha256'],decisionReceiptSha256=latest['receiptSha256'],
                eveningVariants=evening_variants,actualVariants=actual_variants,
                gainedVariants=[key for key in actual_variants if actual_variants[key] and not evening_variants[key]],
                lostVariants=[key for key in actual_variants if evening_variants[key] and not actual_variants[key]],
                newFeatures=[key for key,val in saved['cells'].items() if val is not None and reduced['cells'][key] is None],
                actualGaps=latest['featureGaps'])


def audit(project, root, store, observed):
    tracked = continuity(root,store,observed)['days']
    entries,_ = archive_index(root,store,read(root/'config/research_observation.json'),observed,
                              days=[row['day'] for row in tracked])
    rows = []
    for row in tracked:
        session = date.fromisoformat(row['day'])
        evening = datetime.combine(session,EVENING,TZ)
        cutoff = instant(row['cutoffAt']).astimezone(TZ) if row['cutoffAt'] else None
        decision = (replay_comparison(project,root,store,cutoff.date(),evening,observed)
                    if cutoff and evening<observed else dict(status='not_yet_auditable'))
        decision_cutoff = instant(decision['actualCutoffAt']) if 'actualCutoffAt' in decision else None
        attempts = [view_attempt(receipt,record) for receipt,record in entries.get(row['day'],())]
        rows.append(dict(session=row['day'],eveningCutoffAt=evening.isoformat(),
                         eveningSlot=row['slots'][0],qualification=row['qualification'],
                         sources=source_timing(attempts,evening,decision_cutoff,observed),
                         decision=decision,archiveIssues=row['archiveIssues']))
    paired = [row for row in rows if 'actualCutoffAt' in row['decision']]
    return dict(schemaVersion=1,asOf=observed.astimezone(TZ).isoformat(),pairedDecisions=len(paired),
                sourceTiming={key:dict(sorted(Counter(row['sources'][key]['timing'] for row in paired).items()))
                              for key in SOURCES},
                gainedVariants=dict(sorted(Counter(key for row in paired for key in row['decision']['gainedVariants']).items())),
                rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    root,store = production_paths()
    parser.add_argument('--observation-root',type=Path,default=root)
    parser.add_argument('--archive-store',type=Path,default=store)
    parser.add_argument('--as-of',type=instant)
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    observed = args.as_of or now
    if observed>now:
        parser.error('Audit cutoff cannot be in the future')
    print(json.dumps(audit(PROJECT,args.observation_root.resolve(),args.archive_store.resolve(),observed),
                     ensure_ascii=False,allow_nan=False,indent=2))


if __name__=='__main__':
    main()
