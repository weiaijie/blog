"""Compare scheduled source readiness with sealed decisions and an evening-only replay."""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

from observation_continuity import EVENING, audit as continuity, source_timing
from observation_decision_status import SEALED_INPUT, decision_row
from observation_inputs import assemble, date_context
from observation_monthly import SOURCES
from observation_status import archive_index, production_paths, view_attempt
from seal_observation_decision import feature_state, reproduce_decision
from etf_research.observation_decision_receipt import DECISIONS, deadline
from etf_research.policy_events import TZ, instant
from etf_research.publication import read

PROJECT = Path(__file__).resolve().parents[1]
BASELINE_PATH = 'reports/2026-12-04-source-decision-timing/verification.json'
BASELINE_SHA256 = '2d9ef93e453fef7c1be66ee11900d128cdc37f707032f953963b3f98591a0671'
BASELINE_COMMIT = '5bd151a8b90f0335252b4aea20d6e0f245ee65d5'


def baseline_view(project, observed):
    """Serve the verified replay with its original evidence cutoff and sample size."""
    raw = (project/BASELINE_PATH).read_bytes()
    if sha256(raw).hexdigest()!=BASELINE_SHA256:
        raise ValueError('The source timing baseline differs from the published proof')
    proof = json.loads(raw)['comparison']
    if instant(proof['asOf'])>observed:
        return None
    rows = [row['decision'] for row in proof['rows'] if 'actualCutoffAt' in row['decision']]
    names = rows[0]['actualVariants']
    if len(rows)!=proof['pairedDecisions']:
        raise ValueError('The source timing baseline has inconsistent decision counts')
    variants = {name:dict(evening=sum(row['eveningVariants'][name] for row in rows),
                          actual=sum(row['actualVariants'][name] for row in rows)) for name in names}
    github = f'https://github.com/weiaijie/blog/blob/{BASELINE_COMMIT}/docs/quantitative-investment/etf-research'
    return dict(asOf=proof['asOf'], pairedDecisions=len(rows), variants=variants,
                proofSha256=BASELINE_SHA256, reportUrl=f'{github}/{BASELINE_PATH.rsplit("/",1)[0]}/README.md')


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


def variant_readiness(project, root, store, day, observed):
    """Replay which groups were available around verified anchor receipts."""
    decision = decision_row(root,store,day,observed,planned=True)
    ceiling = min(observed,deadline(day))
    formal = None
    recovery = True
    if decision['status'] in SEALED_INPUT:
        latest = decision['latest']
        folder = root/DECISIONS/day.isoformat()/latest['id']
        saved = read(folder/'records/inputs.json')
        ceiling = instant(saved['evidenceCutoff'])
        recovery = saved.get('transportRecoveryVersion')==1
        formal = dict(status=decision['status'], archiveSha256=latest['archiveSha256'],
                      cutoffAt=saved['evidenceCutoff'], availableVariants=latest['availableVariants'])

    anchor = date_context(project,day,ceiling)[-1]
    config = read(root/'config/research_observation.json')
    archives, issues = archive_index(root,store,config,ceiling,days=[anchor])
    roots = dict(prices=project,observations=root,archive=store)
    verified = archives.get(str(anchor),[])
    clocks = {ceiling}
    for receipt,_ in verified:
        at = instant(receipt['archiveVerifiedAt'])
        clocks.update((at-timedelta(microseconds=1),at))

    states = {}
    for cutoff in sorted(clocks):
        inputs = assemble(project,root,store,day,cutoff,computed=cutoff,recover_transport=recovery)
        variants = feature_state(inputs,roots)
        reasons = {name:gap.get('reason') if isinstance(gap,dict) else gap
                   for name,gap in inputs['gaps'].items()}
        states[cutoff] = dict(at=cutoff.astimezone(TZ).isoformat(), availableVariants=variants,
                             missingFeatures=reasons, transportRecoveries=inputs.get('transportRecoveries',{}))
    if formal and states[ceiling]['availableVariants']!=formal['availableVariants']:
        raise ValueError('Decision variants do not reproduce at the original cutoff')
    boundaries = []
    for receipt,_ in verified:
        at = instant(receipt['archiveVerifiedAt'])
        boundaries.append(dict(archiveSha256=receipt['archive'],forwardEligible=receipt['forwardEligible'],
                               before=states[at-timedelta(microseconds=1)],at=states[at]))
    return dict(schemaVersion=1,entryDay=str(day),anchorDay=str(anchor),queriedAt=observed.isoformat(),
                formalDecision=formal,cutoffReplay=states[ceiling],archiveBoundaries=boundaries,
                archiveIssues=issues.get(str(anchor),[]))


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
    parser.add_argument('--decision-day',type=date.fromisoformat,help='Replay group readiness around the anchor archives')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    observed = args.as_of or now
    if observed>now:
        parser.error('Audit cutoff cannot be in the future')
    root,store = args.observation_root.resolve(),args.archive_store.resolve()
    result = (audit(PROJECT,root,store,observed) if args.decision_day is None else
              variant_readiness(PROJECT,root,store,args.decision_day,observed))
    print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))


if __name__=='__main__':
    main()
