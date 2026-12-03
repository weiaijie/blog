from datetime import date
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

import prepare_research_release as release
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha

OBSERVED = instant('2026-12-03T22:30:00+08:00')


class CombinedResearchReleaseTests(unittest.TestCase):
    def test_only_the_published_checkpoint_prefix_may_be_extended(self):
        published = dict(as_of='2026-11-30', checkpoint='published')
        unrelated = dict(as_of='2026-11-30', checkpoint='other')
        active = dict(as_of='2026-12-02', checkpoint='newest')
        first = dict(as_of='2026-12-01', checkpoint='first')
        sources = {date(2026, 12, 1):dict(account_after=first, account_before=published),
                   date(2026, 12, 2):dict(account_after=active, account_before=first)}

        def locate(root, day, observed, **options):
            return sources.get(day, {}), root

        with (patch.object(release, 'admitted_operation', side_effect=locate),
              patch.object(release, 'published_account_bundle', return_value=(published,))):
            self.assertEqual(list(release.account_days(ROOT, ROOT, published, active, OBSERVED)), list(sources))
            sources[date(2026, 12, 1)]['account_before'] = unrelated
            with self.assertRaisesRegex(ValueError, 'does not extend'):
                list(release.account_days(ROOT, ROOT, published, active, OBSERVED))

    def test_independent_delta_can_advance_without_an_account_day(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project, source, spool = [root/name for name in ('published', 'running', 'spool')]
            pointer = dict(as_of='2026-12-03', checkpoint='published')
            for tree in (project,source):
                create(tree/release.ACTIVE, pointer)
            create(project/release.CATALOG, {'old': True})
            leaf = 'reports/research-observation-publication/batches/demo/receipt.json'
            create(project/leaf, {'body':'original'})
            spool.mkdir()

            def prepare_observations(project, spool, independent):
                create(independent/release.CATALOG, {'old': False})
                create(independent/leaf, {'body':'original'})
                return dict(status='prepared', baseCatalogSha256=sha(project/release.CATALOG),
                            unpublishedBatchIds=['demo'])

            output = root/'candidate'
            with patch.object(release,'prepare_observations',side_effect=prepare_observations):
                result = release.prepare(project, source, spool, output, OBSERVED)
            self.assertEqual(result['accountDays'], [])
            self.assertEqual(set(result['fileSha256']), {release.CATALOG})
            self.assertTrue((output/'preparation.json').exists())
            self.assertFalse((output/'project'/release.ACTIVE).exists())
            self.assertEqual(read(project/release.CATALOG), {'old': True})
            self.assertEqual(read(output/'project'/release.CATALOG), {'old': False})

            create(project/'existing.json', {'body':'original'})
            create(root/'different.json', {'body':'changed'})
            with self.assertRaisesRegex(ValueError, 'Published immutable evidence differs'):
                release.include_file(project, output/'project', root/'different.json', 'existing.json',
                                     sha(root/'different.json'), {})
