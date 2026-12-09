"""Rebuild actual training candidates at GitHub read-back and local evidence boundaries."""

from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import audit
from build_observation_closeout import from_evidence, public_readback_selection
from observation_labels import label_window
from observation_source_versions import audit_source_versions
from observation_training_coverage import training_coverage
from train_observation_models import admitted_row
from etf_research.policy_events import TZ, instant
from etf_research.publication import read


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
NIGHT = REPORT.parent/'2026-12-09-night-publication/verification.json'
LABEL = REPORT.parent/'2026-12-09-fourth-formal-label/verification.json'
ORIGINAL = REPORT.parent/'2026-12-09-original-cutoff-input-audit/verification.json'
EPSILON = timedelta(microseconds=1)


def local(when):
    return when.astimezone(TZ).isoformat()


def admitted_training(ledger, store, clock):
    preview = training_coverage(ledger, store, clock)
    rows = {}
    for row in preview['rows']:
        if row['reason'] is not None:
            continue
        day = row['entryDay']
        entry = date.fromisoformat(day)
        admitted, error = admitted_row(ledger, store, entry, label_window(ledger, entry, clock),
                                       preview['studyOrigin'], clock+EPSILON, clock)
        if error or admitted['decisionArchiveSha256'] != row['decisionArchiveSha256'] or (
                admitted['labelArchiveSha256'] != row['labelArchiveSha256']):
            raise ValueError(f'Training candidate does not match the phase inventory on {day}')
        rows[day] = admitted
    return dict(comparisons=preview['comparisons'], rows=rows)


def repeated_disclosures(restored, observed):
    original = {row['anchorDay']:row for row in read(ORIGINAL)['decisions']}
    versions = audit_source_versions(restored, observed)
    details = []
    for series in versions['series']:
        day = series['valuationDay']
        if day not in original:
            continue
        cutoff = instant(original[day]['evidenceCutoff'])
        late = [row for row in series['observations'] if row['targetDay'] > day
                and instant(row['receivedAt']) > cutoff and instant(row['archivedAt']) > cutoff]
        if late:
            details.append(dict(day=day, field=series['field'], symbol=series['symbol'],
                                states=dict(Counter(row['state'] for row in late))))
    representative, = [item for item in versions['series'] if item['valuationDay']=='2026-12-08'
                       and item['symbol']=='510300' and item['field']=='unitNavCny']
    original_proof, later_proof = representative['observations'][-2:]
    decision = original['2026-12-08']
    matching = {ref['sha256'] for ref in decision['cells']['stockShareFlow']['evidence'] if ref['root']=='archive'}
    cutoff = instant(decision['evidenceCutoff'])
    if (original_proof['archiveSha256'] not in matching or later_proof['archiveSha256'] in matching or
            later_proof['state'] != 'same_value_different_response' or
            not instant(original_proof['archivedAt']) < cutoff < instant(later_proof['receivedAt'])):
        raise ValueError('Representative late response does not match the original decision proof')
    return dict(totalSeries=len(versions['series']),
                totalObservations=sum(len(series['observations']) for series in versions['series']),
                numericChanges=versions['valueChanges'], lateSeries=len(details),
                lateStates=dict(sum((Counter(row['states']) for row in details), start=Counter())),
                example=dict(decisionDay=decision['day'], decisionArchive=decision['decisionArchive'],
                             decisionCutoff=decision['evidenceCutoff'], initiallyUsed=original_proof,
                             carriedForwardLater=later_proof))


def reproduce():
    release = read(NIGHT)['jobs']['export']['summary']['latest']
    history = read(REPORT.parent/'2026-12-09-night-publication/workbench-read-back.json')
    verified = history['ready']['publicEvidence']
    read_back = instant(verified['verifiedAt'])
    exported, sealed = map(instant, (release['asOf'], release['sealedAt']))
    label = read(LABEL)
    result, = label['process']['results']
    label_ready = instant(result['labelReadyAt'])
    if not label_ready < exported <= sealed < read_back:
        raise ValueError('Publication clocks do not follow the recorded five-day archive clock')
    observations = dict(labelReady=label_ready, batchCutoff=exported, batchSealed=sealed,
                        beforeReadBack=read_back-EPSILON, atReadBack=read_back, afterReadBack=read_back+EPSILON)
    with TemporaryDirectory(prefix='etf-closeout-public-time-') as directory:
        cache, public_rows = {}, {}
        for stage, clock in observations.items():
            proof, catalog = public_readback_selection(PROJECT, clock)
            if catalog is None:
                raise ValueError('Expected an independently verified publication at '+stage)
            manifest = proof['manifestSha256']
            if manifest not in cache:
                root = Path(directory)/str(proof['batchCount'])
                chain = audit(PROJECT, catalog, destination=root)
                ledger, store = root/'ledger', root/'pack/archive'
                limit = instant(chain['publishedThrough'])
                if limit != instant(proof['through']):
                    raise ValueError('Selected GitHub read-back and verified evidence cutoff differ')
                cache[manifest] = dict(root=root, chain=chain, rows=admitted_training(ledger, store, limit),
                                       closeout=from_evidence(PROJECT, ledger, store, chain))
            public_rows[stage] = dict(requestedAt=local(clock), readback=proof,
                                      candidates=len(cache[manifest]['rows']['rows']), closeout=cache[manifest]['closeout'])
        old_hash = public_rows['beforeReadBack']['readback']['manifestSha256']
        new_hash = public_rows['atReadBack']['readback']['manifestSha256']
        old, new = cache[old_hash], cache[new_hash]
        if (set(cache) != {old_hash,new_hash} or verified != public_rows['atReadBack']['readback'] or
                any(public_rows[stage]['readback']['manifestSha256']!=old_hash
                    for stage in ('labelReady','batchCutoff','batchSealed','beforeReadBack')) or
                public_rows['afterReadBack']['readback']['manifestSha256'] != new_hash):
            raise ValueError('Read-back boundary showed a different verified prefix')

        older, newer = old['rows']['rows'], new['rows']['rows']
        if any(newer.get(day) != row for day,row in older.items()):
            raise ValueError('An already released decision, vector or label changed in the next public prefix')
        extra = newer.keys()-older.keys()
        if extra != {'2026-12-03'}:
            raise ValueError('The public batch did not add exactly the fourth existing label')
        root = new['root']
        ledger, store = root/'ledger', root/'pack/archive'
        prior_pin = from_evidence(PROJECT, ledger, store, new['chain'],
                                  archive=old['closeout']['evaluationArchiveSha256'])
        if prior_pin['evaluationArchiveSha256'] != old['closeout']['evaluationArchiveSha256']:
            raise ValueError('The former evaluation archive could not be reproduced from the newer prefix')
        local_counts = {name:len(admitted_training(ledger, store, clock)['rows'])
                        for name,clock in (('beforeLabelArchive',label_ready-EPSILON), ('atLabelArchive',label_ready))}
        if local_counts != {'beforeLabelArchive':3,'atLabelArchive':4}:
            raise ValueError('The original local label was not gated at its actual archive time')
        disclosed = repeated_disclosures(root, instant(new['chain']['publishedThrough']))
    return dict(schemaVersion=1, public=public_rows, localEvidenceCandidateCounts=local_counts,
                unchangedTrainingRows=older, newlyVisible={day:newer[day] for day in sorted(extra)},
                previousEvaluationPinned=prior_pin, lateDisclosures=disclosed)


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
