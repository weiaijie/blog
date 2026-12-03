from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from observation_policy_input_audit import slot_rows
from etf_research.observation_slots import TIMER
from etf_research.policy_events import instant


class PolicySlotAuditTests(unittest.TestCase):
    def test_archived_incomplete_timer_and_late_archive_cannot_supply_the_policy_count(self):
        evening = '2026-12-03T19:40:00+08:00'
        morning = '2026-12-04T08:25:00+08:00'
        scope = dict(intervals=[dict(startAt='2026-12-03T08:55:00+08:00',endAt='2026-12-04T08:55:00+08:00',
                                     missingPolls=[evening,morning],upcomingPolls=[],pendingReviews=[])])
        attempts = {
            evening:[dict(verifiedAt='2026-12-03T19:40:01+08:00',verifiedSlot=None,
                          triggerUnit=TIMER,sourceStatus='archived')],
            morning:[dict(verifiedAt='2026-12-04T08:53:01+08:00',verifiedSlot=morning,
                          triggerUnit=TIMER,sourceStatus='archived')],
        }
        rows = slot_rows(scope, instant('2026-12-04T08:52:00+08:00'), attempts)
        self.assertEqual([row['status'] for row in rows], ['timer_proof_invalid','archive_after_cutoff'])
        self.assertEqual(rows, slot_rows(scope, instant('2026-12-04T00:52:00+00:00'), attempts))
        self.assertTrue(all(row['attempts'][0]['sourceStatus']=='archived' for row in rows))
        attempts[evening][0]['triggerUnit'] = None
        self.assertEqual(slot_rows(scope, instant('2026-12-04T08:52:00+08:00'), attempts)[0]['status'],
                         'manual_only')
