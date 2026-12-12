"""Check the second candidate release's data and publication boundaries."""

from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import sys
import unittest
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import etf_expansion_api as api
import etf_expansion_next_pairs as next_pairs
from etf_research.publication import create, read, sha
from interactive_backtest import InputError


PUBLISHED = datetime.fromisoformat("2026-12-12T09:30:00+00:00")
NOW = PUBLISHED + timedelta(minutes=1)
SUMMARY = "next-pairs"
WINDOW = "next-pair-window"
DETAIL = {"case": "gold", "years": 1}


def query(moment=PUBLISHED, **params):
    return urlencode(dict(observedAt=moment.isoformat(), **params))


def registry(root, *, published=PUBLISHED, manifest_sha="a" * 64, readback_sha="b" * 64):
    target = root / next_pairs.REGISTRY
    target.parent.mkdir(exist_ok=True)
    create(target, dict(schemaVersion=1, releases=[dict(
        through=str(next_pairs.THROUGH), manifestPath=next_pairs.MANIFEST, manifestSha256=manifest_sha,
        publicReadbackPath=next_pairs.READBACK, publicReadbackSha256=readback_sha, publishedAt=published.isoformat(),
    )]))


def fixture(root, *, published=PUBLISHED):
    manifest = next_pairs.prepare_manifest(ROOT)
    for name in manifest["files"]:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    path = root / next_pairs.MANIFEST
    create(path, manifest)
    manifest_sha = sha(path)
    readback_path = root / next_pairs.READBACK
    create(readback_path, dict(schemaVersion=1, repository="weiaijie/blog", branch="redesign-pc", commit="1" * 40,
                               observedAt=published.isoformat(), files={**manifest["files"], next_pairs.MANIFEST: manifest_sha}))
    registry(root, published=published, manifest_sha=manifest_sha, readback_sha=sha(readback_path))


class NextPairTimeTests(unittest.TestCase):
    def test_early_time_or_date_releases_only_metadata(self):
        self.assertEqual(api.PATHS[api.PREFIX + SUMMARY], SUMMARY)
        self.assertEqual(api.PATHS[api.PREFIX + WINDOW], WINDOW)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(api.answer(SUMMARY, "", root, NOW)["status"], "not_yet_available")
            registry(root)
            early = PUBLISHED - timedelta(microseconds=1)
            for view, params in ((SUMMARY, query(early)), (WINDOW, query(early, **DETAIL)),
                                 (SUMMARY, query(asOf="2026-12-11")),
                                 (WINDOW, query(asOf="2026-12-11", **DETAIL))):
                with self.subTest(view=view, query=params):
                    result = api.answer(view, params, root, NOW)
                    self.assertEqual(result["status"], "not_yet_available")
                    self.assertEqual(set(result), {"status", "through", "publishedAt", "asOf", "observedAt"})
            # Reaching the marker alone does not admit a result without its sealed materials.
            with self.assertRaises(FileNotFoundError):
                api.answer(SUMMARY, query(), root, NOW)

    def test_bad_queries_do_not_open_sealed_business_files(self):
        invalid = ((SUMMARY, query(NOW + timedelta(microseconds=1))),
                   (SUMMARY, query(asOf="2026-12-13")), (SUMMARY, query() + "&" + query()),
                   (WINDOW, query(case="csi_500", years=1)), (WINDOW, query(case="gold", years=3)),
                   (WINDOW, query(kind="worst", **DETAIL)))
        with TemporaryDirectory() as directory:
            for view, params in invalid:
                with self.subTest(view=view, query=params), self.assertRaises(InputError):
                    api.answer(view, params, Path(directory), NOW)

    def test_release_preserves_the_nasdaq_gap_and_serves_each_verified_window(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root)
            result = api.answer(SUMMARY, query(), root, NOW)
            stored = read(ROOT / next_pairs.RESULTS)
            self.assertEqual(result["status"], "verified")
            self.assertEqual(result["publishedAt"], PUBLISHED.isoformat())
            self.assertEqual(result["pairs"], stored["pairs"])
            self.assertEqual(result["nasdaq"], stored["nasdaq"])
            self.assertEqual(result["nasdaq"]["fullHistory"], "blocked")
            self.assertEqual(result["nasdaq"]["gapDate"], "2025-04-07")
            self.assertFalse(result["forwardAccountsChanged"])
            self.assertFalse(result["productionV9Changed"])
            self.assertEqual(result["settings"]["capitalCny"], "100000")
            self.assertEqual(result["openingHaltReportPath"], next_pairs.HALT_REPORT)
            self.assertEqual(result["openingHaltStudy"], read(ROOT / next_pairs.HALT_REPORT))
            self.assertIsNone(result["openingHaltStudy"]["resumeFillAt1030"])
            self.assertEqual(result["openingHaltStudy"]["affected"]["candidate"][0]["blockedRequested"], 23700)
            index = read(ROOT / next_pairs.REPLAY_INDEX)
            for case, horizons in index["windows"].items():
                for year, row in horizons.items():
                    with self.subTest(case=case, years=year):
                        response = api.answer(WINDOW, query(case=case, years=year), root, NOW)
                        if row is None:
                            self.assertEqual(response["status"], "insufficient_mature_windows")
                            self.assertNotIn("lines", response)
                        else:
                            self.assertEqual(response["status"], "verified")
                            body = read(ROOT / row["latest"]["path"])
                            self.assertEqual({name: response[name] for name in body}, body)
                            self.assertEqual(response["end"], "2026-12-11")
            for blocked in stored["blocked"].values():
                response = api.answer(WINDOW, query(case=blocked["case"], years=1), root, NOW)
                self.assertEqual(response["status"], "blocked")
                self.assertEqual(response["reason"], blocked["reason"])
                self.assertNotIn("lines", response)

    def test_tampering_and_backdating_fail(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            early = root / "early"
            early.mkdir()
            proof = read(ROOT / next_pairs.VERIFICATION)
            published = datetime.fromisoformat(proof["verificationFinishedAt"]) - timedelta(microseconds=1)
            fixture(early, published=published)
            with self.assertRaisesRegex(ValueError, "public Git readback"):
                api.answer(SUMMARY, query(), early, NOW)
            good = root / "good"
            good.mkdir()
            fixture(good)
            raw = good / next_pairs.NOTICES / "raw/dec11/catalog_513100.body"
            raw.write_bytes(raw.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "Bundle hash mismatch"):
                api.answer(SUMMARY, query(), good, NOW)


if __name__ == "__main__":
    unittest.main()
