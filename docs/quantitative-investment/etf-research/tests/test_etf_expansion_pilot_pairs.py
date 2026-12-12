"""Check publication boundaries for the isolated pilot pair research."""

from datetime import datetime, timedelta
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import etf_expansion_api as api
import etf_expansion_pilot_pairs as pilot
from etf_research.publication import create, read, sha
from interactive_backtest import InputError


# A fictional timestamp and commit for the isolated publication fixture only.
PUBLISHED = datetime.fromisoformat('2026-12-12T09:00:00+00:00')
NOW = PUBLISHED + timedelta(minutes=1)
SUMMARY = 'pilot-pairs'
WINDOW = 'pilot-pair-window'


def query(moment=PUBLISHED, **params):
    return urlencode(dict(observedAt=moment.isoformat(), **params))


def fixture(root, publish_at=PUBLISHED):
    manifest = pilot.prepare_manifest(ROOT)
    for name in manifest['files']:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    create(root / pilot.MANIFEST, manifest)
    manifest_sha = sha(root / pilot.MANIFEST)
    create(root / pilot.READBACK, dict(
        schemaVersion=1, repository='weiaijie/blog', branch='redesign-pc', commit='1' * 40,
        observedAt=publish_at.isoformat(), files={**manifest['files'], pilot.MANIFEST: manifest_sha},
    ))
    create(root / pilot.REGISTRY, dict(schemaVersion=1, releases=[
        dict(through=str(pilot.THROUGH), manifestPath=pilot.MANIFEST, manifestSha256=manifest_sha,
             publicReadbackPath=pilot.READBACK, publicReadbackSha256=sha(root / pilot.READBACK),
             publishedAt=publish_at.isoformat()),
    ]))


class PilotPairsTests(unittest.TestCase):
    def test_absent_release_or_early_queries_only_expose_metadata(self):
        self.assertEqual(api.PATHS[api.PREFIX + SUMMARY], SUMMARY)
        self.assertEqual(api.PATHS[api.PREFIX + WINDOW], WINDOW)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(api.answer(SUMMARY, '', root, NOW)['status'], 'not_yet_available')
            create(root / pilot.REGISTRY, dict(schemaVersion=1, releases=[
                dict(through=str(pilot.THROUGH), manifestPath=pilot.MANIFEST, manifestSha256='a' * 64,
                     publicReadbackPath=pilot.READBACK, publicReadbackSha256='b' * 64,
                     publishedAt=PUBLISHED.isoformat()),
            ]))
            args = dict(case='csi_500', years=1, kind='latest')
            for view, ask in ((SUMMARY, query(PUBLISHED - timedelta(microseconds=1))),
                              (WINDOW, query(PUBLISHED - timedelta(microseconds=1), **args)),
                              (WINDOW, query(asOf='2026-12-11', **args))):
                with self.subTest(view=view, query=ask):
                    response = api.answer(view, ask, root, NOW)
                    self.assertEqual(response['status'], 'not_yet_available')
                    self.assertEqual(set(response), {'status','through','publishedAt','asOf','observedAt'})
            with self.assertRaises(FileNotFoundError):
                api.answer(SUMMARY, query(), root, NOW)

    def test_exact_cutoff_reproduces_four_pairs_and_both_window_types(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            result = api.answer(SUMMARY, query(), root, NOW)
            self.assertEqual(result['status'], 'verified')
            self.assertEqual(result['publishedAt'], PUBLISHED.isoformat())
            self.assertEqual(result['inputsAsOf'], '2026-12-12T00:36:11.615072+00:00')
            self.assertEqual(result['noticeReviewedAt'], '2026-12-12T07:56:03.906825+00:00')
            self.assertEqual(result['settings']['capitalCny'], '100000')
            self.assertFalse(result['publishedVersionChanged'])
            self.assertFalse(result['actualExecutionVerified'])
            self.assertEqual(len(result['pairs']), 4)
            self.assertEqual(result['pairs'], read(ROOT / pilot.RESULTS)['pairs'])
            self.assertEqual(result['legacyWorst']['sse_dividend']['2']['through'], '2026-12-10')
            self.assertNotIn('2', result['legacyWorst']['short_government'])
            index = read(ROOT / pilot.REPLAY_INDEX)
            for case, horizons in index['windows'].items():
                for years, item in horizons.items():
                    for kind in pilot.KINDS:
                        with self.subTest(case=case, years=years, kind=kind):
                            response = api.answer(WINDOW, query(case=case, years=years, kind=kind), root, NOW)
                            if item is None:
                                self.assertEqual(response['status'], 'insufficient_mature_windows')
                                self.assertNotIn('lines', response)
                            else:
                                self.assertEqual(response['status'], 'verified')
                                stored = read(ROOT / item[kind]['path'])
                                self.assertEqual(response['lines'], stored['lines'])
                                self.assertEqual(response['summary'], stored['summary'])
                                self.assertEqual(response['end'], '2026-12-11' if kind == 'latest' else stored['end'])

    def test_rejects_backdated_publication_and_corrupt_catalog_or_replay(self):
        with TemporaryDirectory() as tmp:
            parent = Path(tmp)
            early = parent / 'early'
            fixture(early, datetime.fromisoformat('2026-12-12T07:56:03.906824+00:00'))
            with self.assertRaisesRegex(ValueError, 'public Git readback'):
                api.answer(SUMMARY, query(), early, NOW)
            normal = parent / 'normal'
            fixture(normal)
            replay = normal / f'{pilot.REPLAYS}/csi_500-1.json'
            replay.write_bytes(replay.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'Pilot pair file differs'):
                api.answer(WINDOW, query(case='csi_500', years=1, kind='latest'), normal, NOW)
            catalog = normal / f'{pilot.NOTICES}/candidates/catalogs/dec11/510500/catalog_510500.body'
            catalog.write_bytes(catalog.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'Pilot pair file differs'):
                api.answer(SUMMARY, query(), normal, NOW)

    def test_rejects_invalid_parameters_before_opening_evidence(self):
        bad = (
            (SUMMARY, query(NOW + timedelta(microseconds=1))),
            (SUMMARY, 'observedAt=2026-12-12T09%3A00%3A00'),
            (SUMMARY, query(asOf='2026-12-13')),
            (SUMMARY, query() + '&' + query()),
            (WINDOW, query(case='sp500', years=1, kind='latest')),
            (WINDOW, query(case='csi_500', years=3, kind='latest')),
            (WINDOW, query(case='csi_500', years=1, kind='fake')),
        )
        with TemporaryDirectory() as tmp:
            for view, ask in bad:
                with self.subTest(view=view, query=ask), self.assertRaises(InputError):
                    api.answer(view, ask, Path(tmp), NOW)


if __name__ == '__main__':
    unittest.main()
