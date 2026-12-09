"""Trace the policy event inventory and the registered sample counts to source reviews."""
from collections import defaultdict

from review_policy_observations import event_ledger, reviews_as_of
from etf_research.observation_experiment import MIN_EVENTS, VARIANTS
from etf_research.policy_events import instant, publication_bound, select_as_of


def first_available(event, cutoff):
    sources = {source['source_version_id']:source for source in event['sources']}
    times = []
    for version in event['versions']:
        dependencies = [version['received_at'],version['feature_ready_at'],*version['dependency_ready_at']]
        if version['signal_eligible'] is not True or not all(dependencies) or not version['source_version_ids']:
            continue
        evidence = [sources[key] for key in version['source_version_ids']]
        publications = [publication_bound(source) for source in evidence]
        if any(bound is None for bound in publications):
            continue
        times.append(max(*map(instant, dependencies), *publications,
                         *(instant(source['captured_at']) for source in evidence)))
    if not times or min(times)>cutoff:
        raise ValueError('Visible policy event has no first availability: '+event['event_id'])
    return min(times)


def audit_policy_events(root, store, report):
    cutoff = instant(report['asOf'])
    start = instant(report['studyOrigin']['archiveVerifiedAt'])
    reviews = list(reviews_as_of(root,store,cutoff))
    ledger = event_ledger(review for _,review in reviews)
    visible = {row['event_id']:row for row in select_as_of(ledger,cutoff.isoformat())}
    reviewed = defaultdict(list)
    for path,review in reviews:
        identities = {row['decision']['eventId'] for row in review['entries']
                      if row['decision']['disposition']=='event'}
        for identity in identities:
            reviewed[identity,instant(review['sealedAt'])].append(dict(
                receipt=path.relative_to(root).as_posix(),manifestSha256=review['manifestSha256'],
                sealedAt=review['sealedAt'],captureArchivedAt=review['archiveVerifiedAt']))

    origins = {}
    for event in sorted(ledger['events'],key=lambda row:row['event_id']):
        identity = event['event_id']
        if identity not in visible:
            continue
        available = first_available(event,cutoff)
        original, = select_as_of(dict(events=[event]),available.isoformat())
        proof = reviewed[identity,instant(original['feature_ready_at'])]
        if not proof:
            raise ValueError('Missing receipt for the first eligible policy event version: '+identity)
        origins[identity] = dict(firstAvailableAt=available.isoformat(), firstRevision=original['revision'],
                                 latestRevision=visible[identity]['revision'], reviewReceipts=proof,
                                 firstSources=original['sources'])

    during = {identity for identity,proof in origins.items() if instant(proof['firstAvailableAt'])>=start}
    comparisons = {}
    for variant,group in report['comparisons'].items():
        if 'policyActiveCount' not in VARIANTS[variant]:
            continue
        linked = defaultdict(list)
        for row in group['coverage']:
            if row['reason'] is not None:
                continue
            for identity in row['eventIds']:
                if (identity not in during
                        or instant(origins[identity]['firstAvailableAt'])>instant(row['forecastSealedAt'])):
                    raise ValueError(f'Unverified paired policy event {identity} for {variant} on {row["entryDay"]}')
                linked[identity].append(dict(entryDay=row['entryDay'],fold=row['fold'],
                                             forecastArchiveSha256=row['forecastArchiveSha256']))
        if (len(linked)!=group['score']['independentEvents']
                or max(0,MIN_EVENTS-len(linked))!=group['shortfall']['policyEvents']):
            raise ValueError('Paired policy event count differs for '+variant)
        if any(len({row['fold'] for row in rows})>1 for rows in linked.values()):
            raise ValueError('Paired policy event was reused across folds for '+variant)
        comparisons[variant] = dict(eventDays=dict(sorted(linked.items())),
                                    independentEvents=len(linked),missingEvents=max(0,MIN_EVENTS-len(linked)))
    return dict(asOf=report['asOf'],studyOriginAt=report['studyOrigin']['archiveVerifiedAt'],
                reviewedBeforeOrigin=[identity for identity in origins if identity not in during],
                reviewedDuringStudy=sorted(during),events=origins,comparisons=comparisons)
