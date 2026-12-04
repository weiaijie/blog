from datetime import date
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from pathlib import Path

from etf_research.policy_events import instant
from etf_research.publication import read, sha

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from audit_policy_discovery import compare_csrc_home, reconcile
from policy_source_watch import INDEXES, candidate, index_candidates
from research_day_coverage import cover, verify

SNAP = ROOT/'data/snapshots'
POLICY = (SNAP/'20261127T085055Z-13503987-policy-etf-day',
          SNAP/'20261127T085053Z-9ea3f925-policy-etf-day')
MARKET = (SNAP/'20261127T084226Z-10828286-sse-research-day',
          SNAP/'20261127T084227Z-669d6f01-sse-research-day')
REPORT = ROOT/'reports/2026-11-27-research-day-coverage'


class ResearchDayCoverageTests(unittest.TestCase):
    def test_homepage_regional_change_does_not_change_registered_candidates(self):
        with TemporaryDirectory() as temp:
            before, after = Path(temp)/'first', Path(temp)/'second'
            central = ('<meta name="others" content="页面生成时间 2026-12-04">'
                       '<a href="/csrc/c100028/c7680000/content.shtml">ETF policy</a>')
            for folder,area in ((before,'sichuan'),(after,'xiamen')):
                folder.mkdir()
                (folder/'csrc_home.body').write_text(
                    central+f'<a href="/{area}/c100001/c7670000/content.shtml">ETF event</a>',encoding='utf-8')
            rows = [{'csrc_home':dict(url=INDEXES['csrc_home'],receivedAt=f'2026-12-04T0{hour}:00:00+00:00',
                                      sha256=sha(folder/'csrc_home.body'))}
                    for hour,folder in ((4,before),(5,after))]
            with patch('audit_policy_discovery.manual_capture',side_effect=rows):
                result = compare_csrc_home(before,after)
            self.assertNotEqual(result['previous']['sha256'],result['current']['sha256'])
            self.assertEqual(result['addedHomepageLinks'][0]['url'],'https://www.csrc.gov.cn/xiamen/c100001/c7670000/content.shtml')
            self.assertEqual(result['addedRegisteredCandidates'],[])
            self.assertEqual(result['removedRegisteredCandidates'],[])

    def test_late_data_is_unknown_instead_of_zero(self):
        day = cover(POLICY[1], MARKET[1], '2026-11-27T12:25:00+08:00')
        self.assertEqual(day['market']['status'], 'unknown_at_cutoff')
        self.assertIsNone(day['policy']['candidateCount'])
        self.assertEqual(day['etf']['510300']['status'], 'unknown_at_cutoff')
        self.assertFalse(day['forwardEligible'])

        intermediate = cover(POLICY[1], MARKET[1], '2026-11-27T16:45:00+08:00')
        self.assertEqual(intermediate['market']['status'], 'partial_capture')
        self.assertEqual(intermediate['policy']['status'], 'unknown_at_cutoff')

    def test_published_days_and_partial_capture(self):
        positive = verify(REPORT/'2026-11-26.json')
        partial = verify(REPORT/'2026-11-27.json')
        self.assertEqual(positive['etf']['510300']['estimatedNetSubscriptionCny'], '708184620.000000')
        self.assertEqual(positive['etf']['511010']['estimatedNetSubscriptionCny'], '46652430.00000')
        self.assertEqual(partial['market']['turnoverCny'], '930379000000.00')
        self.assertIsNone(partial['market']['margin'])
        self.assertIsNone(partial['etf']['511010']['featureReadyAt'])
        self.assertEqual(partial['policy']['signalEligibleCount'], 0)
        with self.assertRaisesRegex(ValueError, 'different exchange sessions'):
            cover(POLICY[0], MARKET[1], '2026-11-27T16:51:00+08:00')

    def test_official_revision_identity_and_stale_index(self):
        archived = read(POLICY[1]/'result.json')['policy']['candidates']
        gov = next(row for row in archived if row['index']=='gov_list')
        body = (POLICY[1]/gov['evidence']).read_bytes()
        fields = {k:gov[k] for k in ('index','url','title','indexDate')}
        receipt, checked = (instant(gov[k]) for k in ('receivedAt','candidateCheckedAt'))
        self.assertEqual(candidate(body,fields,receipt,checked)['revisionKey'], gov['revisionKey'])
        self.assertNotEqual(candidate(body+b' ',fields,receipt,checked)['revisionKey'], gov['revisionKey'])
        self.assertFalse(gov['signalEligible'])
        self.assertEqual(gov['published_at'], '2026-11-27T12:25:00+08:00')
        with self.assertRaisesRegex(ValueError, 'stale'):
            index_candidates('gov_list',(POLICY[1]/'gov_list.body').read_bytes(),
                             instant('2026-12-31T12:00:00+08:00').date())


    def test_policy_discovery_replay_uses_the_local_disclosure_date(self):
        received = '2026-12-03T17:05:00+00:00'
        with TemporaryDirectory() as temp:
            root = Path(temp)
            index, detail, articles = (root/name for name in ('index', 'detail', 'articles'))
            for folder in (index, detail, articles):
                folder.mkdir()
            (index/'gov_list.body').write_text(json.dumps([{
                'DOCRELPUBTIME': '2026-12-04',
                'URL': '/yaowen/liebiao/202612/content_1000.htm',
                'TITLE': 'ETF policy',
            }]), encoding='utf-8')
            homepage = (
                '<meta name="others" content="页面生成时间 2026-12-04">'
                '<a href="/csrc/c100028/c7680000/content.shtml">ETF policy</a>'
            )
            (index/'csrc_home.body').write_text(homepage, encoding='utf-8')
            (detail/'csrc_news_feed.body').write_text('{"data":{"results":[]}}', encoding='utf-8')
            captured = {'receivedAt': received}
            with patch('audit_policy_discovery.manual_capture', side_effect=[
                {'gov_list': captured, 'csrc_home': captured},
                {'csrc_news_feed': captured},
                {},
            ]):
                audited = reconcile(index, detail, articles, date(2026, 12, 4), {})
            self.assertEqual(audited['registeredArticleCoverage'],{'not_captured':2})

            gov_url = 'https://www.gov.cn/yaowen/liebiao/202612/content_1000.htm'
            csrc_url = 'https://www.csrc.gov.cn/csrc/c100028/c7680000/content.shtml'
            gov = articles/'gov.body'
            gov.write_text('<title>ETF policy</title><meta name="firstpublishedtime" content="2026-12-04 00:01:00">',
                           encoding='utf-8')
            (articles/'csrc.body').write_text('<meta name="articletitle" content="ETF policy">'
                                            '<meta name="pubdate" content="2026-12-04 00:02:00">',encoding='utf-8')
            with patch('audit_policy_discovery.manual_capture', side_effect=[
                {'gov_list': captured, 'csrc_home': captured},
                {'csrc_news_feed': captured},
                {'gov':dict(captured,name='gov',url=gov_url),'csrc':dict(captured,name='csrc',url=csrc_url)},
            ]):
                reviewed = {(gov_url,sha(gov)):{'disposition':'event'},(csrc_url,'0'*64):{}}
                rebuilt = reconcile(index, detail, articles, date(2026, 12, 4), reviewed)
            self.assertEqual(rebuilt['registeredArticleCoverage'], {'exact_review':1,'changed_version':1})
            entries = {row['url']:row for row in rebuilt['registeredArticles']}
            self.assertEqual(entries[gov_url]['article']['exactArchivedReview'],{'disposition':'event'})
            self.assertIsNone(entries[csrc_url]['article']['exactArchivedReview'])
            self.assertFalse(rebuilt['forwardEligible'])
        self.assertEqual(audited['governmentNewest'], '2026-12-04')
        self.assertEqual(audited['registeredIndexCandidates'], {'gov_list': 1, 'csrc_home': 1})
