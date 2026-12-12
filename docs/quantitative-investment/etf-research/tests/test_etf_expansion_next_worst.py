"""Exercise the independent publication gate and the selected candidate's worst window."""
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
import etf_expansion_next_worst as worst
from etf_research.publication import create, read, sha
from interactive_backtest import InputError


def fixture(root, *, backdated=False):
    manifest = worst.prepare_manifest(ROOT)
    for name in manifest["files"]:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, path)
    create(root / worst.MANIFEST, manifest)
    verified = datetime.fromisoformat(manifest["verificationFinishedAt"])
    when = verified + timedelta(seconds=-1 if backdated else 1)
    stamp = when.isoformat(timespec="microseconds")
    clock = dict(source="ssh_ntp", ntpSynchronized=True, sampledAt=stamp,
                 requestStartedAt=stamp, responseReceivedAt=stamp, roundTripMs=0)
    manifest_sha = sha(root / worst.MANIFEST)
    create(root / worst.READBACK, dict(schemaVersion=1, repository="weiaijie/blog", branch="redesign-pc",
                                      commit="a" * 40, observedAt=stamp, verifiedAt=stamp, verificationClock=clock,
                                      files={**manifest["files"], worst.MANIFEST: manifest_sha}))
    target = root / worst.REGISTRY
    target.parent.mkdir(parents=True, exist_ok=True)
    create(target, dict(schemaVersion=1, releases=[dict(through=str(worst.THROUGH), publishedAt=stamp,
                      manifestPath=worst.MANIFEST, manifestSha256=manifest_sha,
                      publicReadbackPath=worst.READBACK, publicReadbackSha256=sha(root / worst.READBACK))]))
    return when


def answer(root, moment, detail=None, **parameters):
    query = dict(observedAt=moment.isoformat(), **parameters)
    if detail:
        query.update(case=detail[0], years=detail[1])
    view = "next-worst-window" if detail else "next-worst"
    return api.answer(view, urlencode(query), root, moment + timedelta(minutes=1))


class WorstWindowTests(unittest.TestCase):
    def test_original_source_and_both_time_cutoffs(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            when = fixture(root)
            for kwargs, at in (({}, when - timedelta(microseconds=1)),
                               ({"asOf": "2026-12-11"}, when)):
                for detail in (None, ("gold", 2)):
                    early = answer(root, at, detail, **kwargs)
                    self.assertEqual(early["status"], "not_yet_available")
                    self.assertTrue({"lines", "windows", "orders"}.isdisjoint(early))
            info = answer(root, when)
            self.assertEqual(info["selection"], "minimum_candidate_ending_pnl")
            self.assertEqual(info["windowEndpoint"], worst.WINDOW_ENDPOINT)
            for case, periods in info["windows"].items():
                for years, item in periods.items():
                    result = answer(root, when, (case, years))
                    with self.subTest(case=case, years=years):
                        if item is None:
                            self.assertEqual((case, years, result["status"]),
                                             ("nasdaq_100", "2", "insufficient_mature_windows"))
                            self.assertNotIn("lines", result)
                        else:
                            archived = read(ROOT / item["worst"]["path"])
                            self.assertEqual(result["kind"], "worst")
                            self.assertEqual(result["status"], "verified")
                            self.assertEqual({k: result[k] for k in archived}, archived)

    def test_original_replay_corruption_and_early_publication_fail(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            when = fixture(root)
            path = root / worst.OLD / "worst/gold-2.json"
            path.write_bytes(path.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                answer(root, when)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            when = fixture(root, backdated=True)
            with self.assertRaisesRegex(ValueError, "readback"):
                answer(root, when)

    def test_unknown_parameters_and_unpublished_checkout(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            when = datetime.fromisoformat("2026-12-12T21:00:00+08:00")
            self.assertEqual(answer(root, when)["status"], "not_yet_available")
            for detail, extra in ((("other", 1), {}), (("gold", 3), {}), (("gold", 2), {"kind": "latest"})):
                with self.subTest(detail=detail, extra=extra), self.assertRaises(InputError):
                    answer(root, when, detail, **extra)


if __name__ == "__main__":
    unittest.main()