"""Serve the second cohort's lowest ending P&L windows at their own publication time."""
import argparse
from pathlib import Path

from etf_expansion_next_pairs import (
    INDEX_SHA as LATEST_INDEX_SHA,
    READBACK as LATEST_READBACK, REPLAY_INDEX as LATEST_INDEX, RESULTS, RESULTS_SHA, THROUGH,
)
from etf_expansion_pilot_pairs import COMMIT, digest_value, fixed_file, require
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import create, read
from readback_clock import check_readback_clock


FOLDER = "reports/2026-12-12-next-cohort-worst"
INDEX = f"{FOLDER}/index.json"
VERIFY = f"{FOLDER}/verification.json"
REPRODUCE = f"{FOLDER}/reproduce.py"
MANIFEST = f"{FOLDER}/release-manifest.json"
READBACK = f"{FOLDER}/public-readback.json"
REGISTRY = "config/etf_expansion_next_worst_releases.json"
OLD = "reports/2026-12-11-expansion-next-pairs"
OLD_MANIFEST = f"{OLD}/manifest.json"
OLD_SHA = "3168e697b949ceac5da8debbdee1945f4cca8a4e57db882c70d57825374f2773"
LATEST_READBACK_SHA = "d644a1ba2f462a6efd8ffdbd2063161a2ce353d6855bd9b4199c6ddd46ebe266"
WINDOW_ENDPOINT = "/api/v1/research/etf-expansion/next-worst-window"


def prepare_manifest(root):
    # The isolated market replay independently selected each window and verified its ledger.
    files = {
        RESULTS: RESULTS_SHA, OLD_MANIFEST: OLD_SHA, LATEST_INDEX: LATEST_INDEX_SHA,
        LATEST_READBACK: LATEST_READBACK_SHA,
        INDEX: "ed5450cce88d1439762349ddcb17e3c1520eb075181083066fab3f944ab7303e",
        VERIFY: "134e3a044ebfe451b7359967c40fb8d997d2e399f162b872e9c4694aa403805a",
        REPRODUCE: "f154bf1b81db458f6f5bcaa1f726cff8ed90eafbdeed8ed77926b21049dca988",
    }
    for name, digest in files.items():
        fixed_file(root, name, digest)
    proof = read(root / VERIFY)
    index = read(root / INDEX)
    checked_at = proof["verificationFinishedAt"]
    require(proof["indexSha256"] == files[INDEX] and proof["reproduceSha256"] == files[REPRODUCE]
            and proof["exitCode"] == 0 and proof["ntpSynchronized"] is True
            and instant(checked_at) >= instant(read(root / LATEST_READBACK)["observedAt"])
            and index["through"] == str(THROUGH) and index["sourceResultsSha256"] == RESULTS_SHA,
            "Worst-window selection is not bound to the verified cohort")
    for periods in index["windows"].values():
        for item in periods.values():
            if item is not None:
                link = item["worst"]
                fixed_file(root, link["path"], link["sha256"])
                files[link["path"]] = link["sha256"]
    return dict(schemaVersion=1, through=str(THROUGH), verificationFinishedAt=checked_at, files=files)


def worst_report(root, day, observed, window=None):
    clock = dict(asOf=day.isoformat(), observedAt=observed.isoformat(), through=str(THROUGH))
    unavailable = dict(status="not_yet_available", publishedAt=None, **clock)
    path = safe_path(root, REGISTRY)
    if not path.is_file():
        return unavailable
    registry = read(path)
    require(registry["schemaVersion"] == 1 and len(registry["releases"]) == 1,
            "Invalid worst-window publication registry")
    entry, = registry["releases"]
    require(entry["through"] == str(THROUGH) and entry["manifestPath"] == MANIFEST
            and entry["publicReadbackPath"] == READBACK and digest_value(entry["manifestSha256"])
            and digest_value(entry["publicReadbackSha256"]), "Unknown worst-window publication")
    published = instant(entry["publishedAt"])
    if observed < published or day < published.astimezone(TZ).date():
        return unavailable
    manifest = read(fixed_file(root, MANIFEST, entry["manifestSha256"]))
    require(manifest == prepare_manifest(root), "Worst-window evidence differs from the release manifest")
    receipt = read(fixed_file(root, READBACK, entry["publicReadbackSha256"]))
    check_readback_clock(receipt)
    require(receipt["repository"] == "weiaijie/blog" and receipt["branch"] == "redesign-pc"
            and receipt["schemaVersion"] == 1 and COMMIT.fullmatch(receipt["commit"])
            and receipt.get("verificationClock", {}).get("ntpSynchronized") is True
            and instant(manifest["verificationFinishedAt"]) <= published == instant(receipt["observedAt"])
            and published == instant(receipt["verifiedAt"])
            and receipt["files"] == {**manifest["files"], MANIFEST: entry["manifestSha256"]},
            "Worst-window public readback differs")
    windows = read(root / INDEX)["windows"]
    clock.update(publishedAt=entry["publishedAt"], verificationFinishedAt=manifest["verificationFinishedAt"])
    if window is None:
        return dict(status="verified", windows=windows, windowEndpoint=WINDOW_ENDPOINT, indexPath=INDEX,
                    selection="minimum_candidate_ending_pnl", **clock)
    case, years = window
    meta = dict(kind="worst", comparison=case, duration=int(years), **clock)
    item = windows[case][years]
    if item is None:
        return dict(status="insufficient_mature_windows", **meta)
    replay = read(fixed_file(root, item["worst"]["path"], item["worst"]["sha256"]))
    return {**replay, **meta, "status": "verified"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    create(args.output, prepare_manifest(args.root))