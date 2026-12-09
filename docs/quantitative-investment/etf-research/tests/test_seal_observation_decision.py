from datetime import date, datetime, timedelta
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from etf_research.policy_events import TZ, instant
from etf_research.publication import create, read, seal, sha
from etf_research.evidence_archive import restore

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

import seal_observation_decision as decision
from observation_inputs import FEATURES
from etf_research.observation_experiment import BASE, VARIANTS

DAY = date(2026,11,30)


class ObservationDecisionTests(unittest.TestCase):
    def test_only_real_timed_schedule_and_archive_can_qualify(self):
        start = datetime(2026,11,30,8,52,tzinfo=TZ)
        cutoff = decision.deadline(DAY)
        source = decision.trigger_from(dict(TRIGGER_UNIT=decision.TIMER,INVOCATION_ID='a'*32,
                                      TRIGGER_TIMER_REALTIME_USEC=str(int(start.timestamp()*1_000_000))))
        record = dict(mode='scheduled',entryDay=str(DAY),startedAt=start.isoformat(),
                      finishedAt=(cutoff-timedelta(seconds=1)).isoformat(),trigger=source,
                      failure=None,studyOrigin=dict(date='2026-11-27', archiveVerifiedAt='2026-11-27T19:40:40+08:00'),
                      availableVariants=dict.fromkeys(VARIANTS,True))
        self.assertEqual(decision.decision_status(record,cutoff),'eligible_inputs')
        self.assertEqual(decision.decision_status(record,cutoff+timedelta(microseconds=1)),'missed_deadline')
        self.assertEqual(decision.decision_status(dict(record,trigger=None),cutoff),'missed_deadline')
        self.assertEqual(decision.decision_status(dict(record,mode='probe'),cutoff),'validation_only')
        self.assertEqual(decision.decision_status(dict(record,studyOrigin=None),cutoff),'study_origin_pending')
        future_origin = dict(date=str(DAY),archiveVerifiedAt=cutoff.isoformat())
        self.assertEqual(decision.decision_status(dict(record,studyOrigin=future_origin),cutoff),'study_origin_pending')
        self.assertEqual(decision.decision_status(dict(record,availableVariants={'baseline':False}),cutoff),
                         'missing_inputs')

    def test_manual_probe_archives_restores_and_retains_source_clocks(self):
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory)
            root, store = prefix/'obs', prefix/'store'
            calendar = root/decision.CALENDAR
            calendar.parent.mkdir(parents=True)
            shutil.copyfile(ROOT/decision.CALENDAR,calendar)
            create(root/'config/research_observation.json', {'observationEarliestDate':'2026-11-27'})
            now = decision.now()
            cutoff = min(instant('2026-11-30T08:55:00+08:00'),now)
            valid = dict(value=0,verified=True,asOf='2026-11-27',
                         receivedAt=(cutoff-timedelta(minutes=5)).isoformat(),
                         readyAt=now.isoformat(),dependencyReadyAt=[cutoff.isoformat()],
                         evidence=[dict(root='prices',path=decision.CALENDAR,sha256=sha(calendar))])
            fields = {k:valid if k in BASE else None for k in FEATURES}
            fields['stockFinancingBuyShare'] = dict(valid,value='0.06385012')
            inputs = dict(entryDay=str(DAY),anchorDay='2026-11-27',observedAt=now.isoformat(),computedAt=now.isoformat(),
                          runKind='validation',deadline=decision.deadline(DAY).isoformat(),
                          evidenceCutoff=cutoff.isoformat(),cells=fields)
            actual_clock = decision.now
            clocks = iter([now])
            with (
                patch.object(decision,'CODE',(decision.CALENDAR,)),
                patch.object(decision,'assemble',return_value=inputs),
                patch.object(decision,'now',side_effect=lambda:next(clocks,None) or actual_clock()),
            ):
                result = decision.run(root,root,store,probe=DAY)
            self.assertEqual(result['status'],'validation_only')
            self.assertTrue(result['availableVariants']['baseline'])
            self.assertTrue(result['availableVariants']['margin'])
            self.assertFalse(result['availableVariants']['combined'])
            self.assertFalse(result['forecastProduced'])
            self.assertFalse((root/decision.DECISIONS).exists())

            restored = prefix/'restored'
            restore(store,result['archiveSha256'],restored)
            folder = root/result['decisionPath']
            restored_folder = restored/result['decisionPath']
            shutil.copyfile(folder/'receipt.json',restored_folder/'receipt.json')
            self.assertEqual(decision.verify_decision(restored,store,restored_folder),result)

            with patch.object(decision,'assemble',return_value=inputs) as assemble:
                replay = decision.reproduce_decision(restored,restored,store,restored_folder)
                self.assertEqual(replay['reproducedFeatures'],len(BASE)+1)
                self.assertEqual(replay['reproducedAtCutoff'],cutoff.isoformat())
                assemble.assert_called_once_with(restored,restored,store,DAY,now,computed=now,recover_transport=False)
            different = dict(inputs,cells=dict(fields,stockFinancingBuyShare=dict(valid,value='0.05')))
            with patch.object(decision,'assemble',return_value=different):
                with self.assertRaisesRegex(ValueError,'do not reproduce'):
                    decision.reproduce_decision(restored,restored,store,restored_folder)

            record = read(restored_folder/'records/decision.json')
            self.assertEqual(record['inputSha256'],sha(restored_folder/'records/inputs.json'))
            (restored_folder/'records/inputs.json').write_bytes(b'{}')
            with self.assertRaisesRegex(ValueError,'Bundle hash mismatch'):
                decision.verify_decision(restored,store,restored_folder)

    def test_sealed_receipts_still_reject_evidence_after_the_actual_snapshot_cutoff(self):
        started = instant('2026-11-30T08:52:05.000000+08:00')
        computed = started+timedelta(seconds=1)
        finished = computed+timedelta(seconds=1)
        one_late = (started+timedelta(microseconds=1)).isoformat()
        variants = {name:set(columns)<=set(BASE) for name,columns in VARIANTS.items()}
        origin = dict(date='2026-11-27',archiveVerifiedAt='2026-11-27T19:40:40+08:00')
        cell = dict(asOf='2026-11-27',value='0.01',verified=True,receivedAt=started.isoformat(),
                    readyAt=computed.isoformat(),dependencyReadyAt=[started.isoformat()],
                    evidence=[dict(root='prices',path='source.json',sha256='d'*64)])
        changes = ({}, {'receivedAt':one_late}, {'dependencyReadyAt':[one_late]})
        for index, change in enumerate(changes, 1):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as directory:
                root,store = Path(directory)/'observations',Path(directory)/'archive'
                invocation = str(index)*32
                folder = root/decision.DECISIONS/str(DAY)/invocation
                records = folder/'records'
                inputs = dict(entryDay=str(DAY),anchorDay='2026-11-27',runKind='decision_input',
                              observedAt=started.isoformat(),deadline=decision.deadline(DAY).isoformat(),
                              evidenceCutoff=started.isoformat(),
                              computedAt=computed.isoformat(),
                              cells={key:dict(cell,**change) if key in BASE else None for key in FEATURES})
                create(records/'inputs.json',inputs)
                trigger = dict(unit=decision.TIMER,invocationId=invocation,
                               timerRealtimeUsec=int(started.timestamp()*1_000_000))
                record = dict(mode='scheduled',entryDay=str(DAY),startedAt=started.isoformat(),
                              finishedAt=finished.isoformat(),deadline=decision.deadline(DAY).isoformat(),
                              trigger=trigger,studyOrigin=origin,codeSha256={},failure=None,
                              availableVariants=variants,inputSha256=sha(records/'inputs.json'))
                create(records/'decision.json',record)
                seal(records)
                with patch('etf_research.evidence_archive.datetime') as archive_clock:
                    archive_clock.now.return_value = finished
                    archive = decision.capture(root,store,[p.relative_to(root).as_posix() for p in records.iterdir()])
                create(folder/'receipt.json',dict(schemaVersion=1,status='eligible_inputs',archiveSha256=archive['snapshot'],
                                                  archiveVerifiedAt=finished.isoformat(),
                                                  decisionPath=folder.relative_to(root).as_posix(),
                                                  recordManifestSha256=sha(records/'manifest.json')))
                result = decision.decision_row(root,store,DAY,finished,planned=True)
                if change:
                    self.assertEqual(result['status'],'unverified')
                    with self.assertRaisesRegex(ValueError,'outside the original evidence cutoff'):
                        decision.verify_decision(root,store,folder,observed=finished)
                else:
                    self.assertEqual(result['status'],'eligible_inputs')
                    self.assertEqual(decision.verify_decision(root,store,folder,observed=finished)['status'],
                                     'eligible_inputs')


    def test_manual_invocation_cannot_write_production_history(self):
        with patch.dict(decision.os.environ,{},clear=True), self.assertRaisesRegex(ValueError,'timer provenance'):
            decision.run(ROOT,ROOT,ROOT)
