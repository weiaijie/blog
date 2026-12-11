"""Later-session proof and the original first-day collection are independent."""
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest

from etf_expansion_day import (DAILY_EVIDENCE, daily_review_dependencies, fund_evidence, notices_reviewed,
                               price_followup)
from etf_research.policy_events import instant
from etf_research.publication import sha
from reconcile_etf_expansion_close import reconcile


ROOT = Path(__file__).resolve().parents[1]
DAY = '2026-12-14'  # Isolated test date, no registration or source data is published.
CLOSE = 'etf-expansion-2026-12-14-close-20261214T093000Z-87654321'
READY = '2026-12-14T09:30:03+00:00'
CUTOFF = '2026-12-14T10:40:00+00:00'
BODY = 'reports/fixture/batch/opening.body'
NOTICE = dict(date=DAY, title='Test announcement', url='https://www.sse.com.cn/fixture.pdf')


class DailyEvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.close = dict(id=CLOSE, finishedAt=READY, manifestSha256='a' * 64, checks={
            '510300': dict(threeSourceOhlc=True),
            '513500': dict(threeSourceOhlc=False, catalog=dict(status='complete', count=1, rows=[NOTICE]),
                           volume=dict(status='confirmed')),
        })
        self.before = instant(CUTOFF) - timedelta(microseconds=1)
        self.at = instant(CUTOFF)

    def put(self, path, content):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())
        return sha(file)

    def index(self, price, notices):
        self.put(DAILY_EVIDENCE, dict(schemaVersion=1, days={DAY: dict(price=price, notices=notices)}))

    def entry(self, name, content, when=CUTOFF):
        relative = 'reports/fixture/' + name + '.json'
        digest = self.put(relative, dict(content, verifiedAt=when, closeReceipt=CLOSE))
        return dict(verifiedAt=when, closeReceipt=CLOSE, closeManifestSha256=self.close['manifestSha256'],
                    report=relative, sha256=digest)

    def price(self, state):
        return dict(day=DAY, scheduledClose=dict(day=DAY, scheduled=True, readyAt=READY, funds=2, priceAgreement=1,
                                                receiptManifestSha256=self.close['manifestSha256']),
                    funds={'513500': dict(state=state)}, crossReceiptMatches=int(state == 'matched'),
                    supplementalSeals={}, researchAdmission=False)

    def notice(self):
        digest = self.put(BODY, b'%PDF- fixture')
        request_at = '2026-12-14T09:45:00+00:00'
        requests = self.put('reports/fixture/batch/requests.json', [
            dict(name='opening', url=NOTICE['url'], effective_url=NOTICE['url'], status=200,
                 exit_code=0, error='', bytes=13, sha256=digest, requested_at_utc=request_at)
        ])
        self.put('reports/fixture/batch/manifest.json', {'opening.body': digest, 'requests.json': requests})
        return dict(day=DAY, actualScheduledComparison=dict(scheduledClose=True, actualReadyAtUtc=READY,
                                                           actualRunManifestSha256=self.close['manifestSha256'],
                                                           requiresNewBodyReview=False),
                    notices=[dict(NOTICE, code='513500', archivedBody=BODY, bodySha256=digest,
                                  requestTimeUtc=request_at)], researchAdmission=False)

    def test_real_cutoff_uses_each_later_report_without_admitting_the_fund(self):
        price = self.entry('price', self.price('matched'))
        notices = self.entry('notices', self.notice())
        self.index([price], [notices])
        self.assertIsNone(price_followup(self.root, DAY, self.close, self.before))
        self.assertEqual(notices_reviewed(self.root, DAY, self.close, self.before), {})
        self.assertEqual(daily_review_dependencies(self.root, DAY, self.close, self.before), {DAILY_EVIDENCE})

        followup = price_followup(self.root, DAY, self.close, self.at)
        reviewed = notices_reviewed(self.root, DAY, self.close, self.at)
        self.assertEqual((followup['scheduledAgreement'], followup['reconciledAgreement']), (1, 2))
        self.assertEqual(reviewed, {NOTICE['url']: sha(self.root / BODY)})
        result = fund_evidence('513500', self.close['checks']['513500'], followup, 'pending', reviewed, None)
        self.assertEqual((result['price'], result['admission'], result['reasons']),
                         ('supplemental', 'unreviewed', ['register_waiting']))
        deps = daily_review_dependencies(self.root, DAY, self.close, self.at)
        self.assertEqual(deps, {DAILY_EVIDENCE, price['report'], notices['report'], BODY,
                                'reports/fixture/batch/requests.json', 'reports/fixture/batch/manifest.json'})

    def test_revision_only_changes_views_after_its_own_review(self):
        original = self.entry('price', self.price('matched'))
        newer_at = instant('2026-12-14T11:03:15+00:00')
        revised = self.entry('revision', self.price('blocked_conflict'), newer_at.isoformat())
        self.index([original, revised], [])
        before = price_followup(self.root, DAY, self.close, newer_at - timedelta(microseconds=1))
        after = price_followup(self.root, DAY, self.close, newer_at)
        self.assertEqual(before['reconciledAgreement'], 2)
        self.assertEqual(after['reconciledAgreement'], 1)
        result = fund_evidence('513500', self.close['checks']['513500'], after, 'pending', {}, None)
        self.assertIn('price_conflict', result['reasons'])
        self.assertEqual(result['admission'], 'blocked')

    def test_rejects_a_different_close_report_or_notice_body(self):
        original = self.entry('price', self.price('matched'))
        notices = self.entry('notices', self.notice())
        self.index([dict(original, closeManifestSha256='b' * 64)], [notices])
        with self.assertRaisesRegex(ValueError, 'different scheduled close'):
            price_followup(self.root, DAY, self.close, self.at)
        self.index([dict(original, sha256='b' * 64)], [notices])
        with self.assertRaisesRegex(ValueError, 'digest differs'):
            price_followup(self.root, DAY, self.close, self.at)
        self.put(BODY, b'%PDF- revised')
        with self.assertRaisesRegex(ValueError, 'Captured response identity differs'):
            notices_reviewed(self.root, DAY, self.close, self.at)

    def test_reconciles_three_real_supplemental_batches(self):
        result = reconcile(
            ROOT, 'etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603',
            ('20261211T094048Z-expansion-close-sohu-followup', '20261211T094124Z-expansion-close-sohu-followup',
             '20261211T102506Z-sohu-513180-source-diagnostic'),
            instant('2026-12-11T10:26:34+00:00'),
        )
        self.assertEqual(result['scheduledClose']['priceAgreement'], 7)
        self.assertEqual(result['crossReceiptMatches'], 3)
        self.assertEqual({code for code, row in result['funds'].items() if row['state'] == 'matched'},
                         {'511160', '512100', '513180'})
        self.assertFalse(result['researchAdmission'])
