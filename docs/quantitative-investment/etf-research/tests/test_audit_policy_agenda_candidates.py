from datetime import date
import json
import unittest

from audit_policy_agenda_candidates import additional_candidates


OBSERVED = date(2026, 12, 8)
OFFICIAL = 'https://www.gov.cn/yaowen/liebiao/202612/content_'


def entry(number, title, published='2026-12-07', url=None):
    return dict(URL=url or f'{OFFICIAL}{number}.htm', TITLE=title, DOCRELPUBTIME=published)


def screen(*rows):
    return additional_candidates(json.dumps(rows).encode(), OBSERVED)


class AgendaCandidateTests(unittest.TestCase):
    def test_finds_official_meeting_titles_and_preserves_revisions(self):
        original = entry(1, '中共中央政治局召开会议 分析研究2027年经济工作')
        revised = entry(1, '中共中央政治局召开会议 研究部署2027年经济工作')
        annual = entry(2, '中央经济工作会议在北京举行')
        hits = screen(original, revised, original, annual)
        self.assertEqual(
            [(hit['url'], hit['title'], hit['kind']) for hit in hits],
            [
                (original['URL'], original['TITLE'], 'politburo_economic_agenda'),
                (revised['URL'], revised['TITLE'], 'politburo_economic_agenda'),
                (annual['URL'], annual['TITLE'], 'central_economic_work_conference'),
            ],
        )

    def test_filters_legacy_matches_commentary_older_entries_and_other_hosts(self):
        self.assertEqual(screen(
            entry(1, '中共中央政治局召开会议 研究经济工作和资本市场'),
            entry(2, '评论：中央经济工作会议在北京举行'),
            entry(3, '中共中央政治局召开会议 研究审计工作'),
            entry(4, '中央经济工作会议在北京举行', '2026-11-30'),
            entry(5, '中央经济工作会议在北京举行', url='https://example.org/content_5.htm'),
        ), [])

    def test_rejects_stale_future_and_conflicting_dates(self):
        title = '中央经济工作会议在北京举行'
        for rows in ([entry(1, title, '2026-11-30')], [entry(1, title, '2026-12-09')],
                     [entry(1, title), entry(1, title, '2026-12-08')]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                screen(*rows)


if __name__ == '__main__':
    unittest.main()
