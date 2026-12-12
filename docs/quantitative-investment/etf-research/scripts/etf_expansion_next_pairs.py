"""Prepare and read the verified second-cohort December 11 research release."""

import argparse
from datetime import date
from pathlib import Path

from etf_expansion_pilot_pairs import COMMIT, digest_value, fixed_file, require
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import create, read, sha, verify_bundle


THROUGH = date(2026, 12, 11)
SCOPE = "isolated_second_cohort_historical_research"
FOLDER = "reports/2026-12-12-next-cohort-dec11"
NOTICES = "reports/2026-12-12-next-cohort-notices"
CONFIG = "config/etf_expansion_comparisons.json"
REGISTRY = "config/etf_expansion_next_pair_releases.json"
MANIFEST = f"{FOLDER}/release-manifest.json"
READBACK = f"{FOLDER}/public-readback.json"
RESULTS = f"{FOLDER}/results.json"
VERIFICATION = f"{FOLDER}/verification.json"
REPLAY_INDEX = f"{FOLDER}/replays/index.json"
REPRODUCE = f"{FOLDER}/reproduce.py"
NOTICE = f"{NOTICES}/evidence.json"
NOTICE_REPRODUCE = f"{NOTICES}/reproduce.py"
NOTICE_MANIFEST = f"{NOTICES}/raw/manifest.json"
WINDOW_ENDPOINT = "/api/v1/research/etf-expansion/next-pair-window"
REGISTER = "etf-expansion-2026-12-11-register-20261212T001500Z-3235095b"
REGISTER_SHA = "1ce6e03d43810ce791e6e52fa273f2e2d52551861ada940186e4d41e0afd98b9"
CLOSE_SHA = "02434f694da922b5e76c3bd22b30a24ccda75f6e0e52f3ff32b8748c07315a09"
NOTICE_SHA = "a341ff73cdc3cddee20d0a9789dd06c3bc08b7c573b2ecdd63d94a70add22f78"
RESULTS_SHA = "8b274818872dabd0437c57a4d80a3ac06fd2e040f624d21169a8c13c6d3bd0e7"
INDEX_SHA = "49ddcbe90ac8680dcd91fc7f6212d76af1601a39151cbb99fb656dc5defdbc8b"
REPRODUCE_SHA = "cd5540c4c182e04912c43855c5acaa2320af443798d3b47743b950cb475ab694"
VERIFICATION_SHA = "1f40532317142f03346d41d5d9738f65e46f915e15d0b3ab6558e0e9bee90f3d"
PRE_GAP = "reports/2026-12-11-nasdaq-pre-gap/release/comparison.json"
PRE_GAP_SHA = "5f6a5e18200d405fb6e62dbe50e5b9421ad3c5b921ffea6da1e9e06d2f834ace"
HALT_FOLDER = "reports/2026-12-12-next-cohort-open-halts"
HALT_REPORT = f"{HALT_FOLDER}/results.json"
HALT_REPRODUCE = f"{HALT_FOLDER}/reproduce.py"
HALT_SHA = "49af3bb2d78b3ea4fa33bb4f401891e27e02268d60c0e8530e09c17abb86aeeb"
HALT_REPRODUCE_SHA = "ab3adb0df64ba0df88cf0dea8c96974bcf585b4c92e4ea144d483e53fed6e9f9"
CODE_TO_CASE = {"513180": "hang_seng_tech", "511130": "long_government", "518880": "gold", "513100": "nasdaq_100"}
CASE_TO_CODE = {case: code for code, case in CODE_TO_CASE.items()}
YEARS = ("1", "2")
SOURCE_ANCHORS = {
    "followupBaseline": "reports/2026-12-11-expansion-next-pairs/comparisons.json",
    "nasdaqBaseline": "reports/2026-12-11-nasdaq-post-gap/release/comparison.json",
    "scheduledClose": "data/snapshots/etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603/manifest.json",
    "scheduledRegister": f"data/snapshots/{REGISTER}/manifest.json",
    "supplement": "reports/2026-12-11-expansion-close-complete/complete.json",
    "v9NoticeManifest": "reports/2026-12-12-etf-v9-scheduled-release/notice-refresh/manifest.json",
}


def check_notice(root, result, files):
    notice = read(fixed_file(root, NOTICE, NOTICE_SHA))
    files[NOTICE] = NOTICE_SHA
    raw = safe_path(root, f"{NOTICES}/raw")
    files[NOTICE_MANIFEST] = sha(fixed_file(root, NOTICE_MANIFEST, notice["rawManifestSha256"]))
    verify_bundle(raw)
    raw_files = read(raw / "manifest.json")
    files.update({f"{NOTICES}/raw/{name}": value for name, value in raw_files.items()})
    start, receipt, reviewed = map(instant, (notice["startedAt"], notice["capturedAt"], notice["checkedAt"]))
    registration = notice["sourceRegistration"]
    expected = result["sourceSha256"]
    require(notice["marketDay"] == str(THROUGH) and notice["status"] in ("verified", "partial")
            and notice["researchAdmission"] is False and expected["postRegistrationReview"] == NOTICE_SHA
            and registration == {"receipt": REGISTER, "manifestSha256": REGISTER_SHA,
                                 "readyAt": result["scheduledPair"]["register"]}
            and notice["priorCloseManifestSha256"] == expected["scheduledClose"] == CLOSE_SHA
            and expected["scheduledRegister"] == REGISTER_SHA
            and instant(result["scheduledPair"]["close"]) < instant(registration["readyAt"])
            < start <= receipt <= reviewed == instant(result["inputsAsOf"])
            and set(notice["candidates"]) == set(CODE_TO_CASE),
            "The second cohort does not identify its exact notice review and scheduled receipts")
    for code, market in result["candidateEvidence"].items():
        evidence = notice["candidates"][code]
        catalogs, announcements = evidence["catalogs"], evidence["announcements"]
        require(evidence["state"] == "verified" and set(catalogs) == {"dec11", "publication_window"}
                and all(row["state"] == "verified" for row in catalogs.values()),
                "A published candidate has unverified notice evidence")
        for row in (*catalogs.values(), *announcements):
            src = row["source"]
            require(src["path"].startswith("raw/") and src["httpStatus"] == 200
                    and raw_files[src["path"].removeprefix("raw/")] == src["sha256"]
                    and start <= instant(src["requestedAt"]) <= instant(src["bundleReadyAt"]) <= receipt,
                    "A published notice body is unavailable or differs")
        halted = code == "513100"
        require(market["openingHaltUntil"] == ("10:30" if halted else None)
                and market["catalogRows"] == len(catalogs["dec11"]["rows"]) == (2 if halted else 0)
                and market["intersectingOfficialRegisterRows"] == (1 if halted else 0),
                "A published candidate differs from the reviewed opening restriction")
        require([row["openingHaltUntil"] for row in announcements if row["openingHaltUntil"]]
                == (["10:30"] if halted else [])
                and all(not row["distributions"] and not row["shareConversions"] for row in announcements),
                "An unreviewed notice could change the frozen research accounting")
    return reviewed


def check_windows(root, index, result, files):
    pairs = {row["name"]: row for row in result["pairs"]}
    require(len(pairs) == len(result["pairs"]) and index["schemaVersion"] == 1 and index["through"] == str(THROUGH)
            and index["sourceResultsSha256"] == files[RESULTS] and index["windows"].keys() == pairs.keys(),
            "The second-cohort report and replay index identify different candidates")
    for name, periods in index["windows"].items():
        candidate = pairs[name]["sides"]["candidate"]
        require(set(periods) == set(YEARS) == set(candidate), "Unknown second-cohort holding period")
        for year, item in periods.items():
            matured = candidate[year]["newWindows"]
            if not matured:
                require(item is None and candidate[year]["change"]["count"] == 0,
                        "An unavailable second-cohort holding period has a replay")
                continue
            require(len(matured) == 1 and candidate[year]["change"]["count"] == 1
                    and item is not None and set(item) == {"latest"},
                    "Unexpected new second-cohort maturity count")
            expected = matured[0]["outcome"]
            row = item["latest"]
            path = f"{FOLDER}/replays/{name}-{year}.json"
            require(row["path"] == path and row["start"] == expected["start"]
                    and row["end"] == expected["end"] == str(THROUGH)
                    and digest_value(row["sha256"]), "A replay index does not match the reported window")
            fixed_file(root, path, row["sha256"])
            files[path] = row["sha256"]
    return index["windows"]


def release_evidence(root):
    bound = (NOTICE_REPRODUCE, CONFIG)
    files = {name: sha(safe_path(root, name)) for name in bound}
    exact = {RESULTS: RESULTS_SHA, REPLAY_INDEX: INDEX_SHA, REPRODUCE: REPRODUCE_SHA,
             VERIFICATION: VERIFICATION_SHA, PRE_GAP: PRE_GAP_SHA,
             HALT_REPORT: HALT_SHA, HALT_REPRODUCE: HALT_REPRODUCE_SHA}
    for name, digest in exact.items():
        fixed_file(root, name, digest)
    files.update(exact)
    result = read(safe_path(root, RESULTS))
    proof = read(safe_path(root, VERIFICATION))
    index = read(safe_path(root, REPLAY_INDEX))
    for key, name in SOURCE_ANCHORS.items():
        digest = result["sourceSha256"][key]
        fixed_file(root, name, digest)
        files[name] = digest
    candidates = set(result["candidateEvidence"])
    blocked = result["blocked"]
    nasdaq = result["nasdaq"]
    post_gap = nasdaq["postGap"]
    pre_gap = nasdaq["preGap"]
    require(result["scope"] == SCOPE and proof["scope"] == "isolated_ubuntu_reproduction"
            and result["through"] == str(THROUGH)
            and result["priorThrough"] == "2026-12-10" and candidates
            and not candidates.intersection(blocked) and candidates.union(blocked) == CODE_TO_CASE.keys()
            and all(row["case"] == CODE_TO_CASE[code] for code, row in blocked.items())
            and {row["name"] for row in result["pairs"]} == {CODE_TO_CASE[code] for code in candidates}
            and all(result[key] is False for key in ("positionsPublished", "productionV9Changed",
                    "forwardAccountsChanged", "actualExecutionVerified", "independentIntradayCoverage"))
            and result["independentShenzhenRegister"] is None and nasdaq["fullHistory"] == "blocked"
            and nasdaq["gapDate"] == "2025-04-07" and nasdaq["preGapChanged"] is False
            and nasdaq["preGapSha256"] == PRE_GAP_SHA and pre_gap["sourcePath"] == PRE_GAP
            and pre_gap["lastSession"] == "2025-04-03" and post_gap["firstSession"] == "2025-04-08"
            and post_gap["lastSession"] == str(THROUGH) and post_gap["case"] == "nasdaq_100",
            "The second-cohort report scope or retained evidence gaps differ")
    verified = instant(proof["verificationFinishedAt"])
    reviewed = check_notice(root, result, files)
    require(proof["inputsAsOf"] == result["inputsAsOf"] and proof["resultsSha256"] == files[RESULTS]
            and proof["reproduceSha256"] == files[REPRODUCE] and proof["replayIndexSha256"] == files[REPLAY_INDEX]
            and proof["exitCode"] == 0 and proof["byteIdentical"] is True
            and reviewed < instant(proof["verificationStartedAt"]) <= verified
            and result["sourceSha256"]["config"] == files[CONFIG], "Independent replay verification differs")
    windows = check_windows(root, index, result, files)
    replay_count = sum(item is not None for durations in windows.values() for item in durations.values())
    require(proof["comparisonCount"] == len(candidates) and proof["newPairedWindows"] == replay_count
            and proof["verifiedOutputFiles"] == replay_count + 2, "Independently verified output set differs")
    halt = read(safe_path(root, HALT_REPORT))
    require(halt["scope"] == "post_gap_starts_only" and halt["through"] == str(THROUGH)
            and halt["matchedStudySha256"] == RESULTS_SHA and halt["fromDay"] == post_gap["firstSession"]
            and halt["starts"] == post_gap["sessionCount"] and halt["actualExecutionVerified"] is False
            and halt["resumeFillAt1030"] is None and set(halt["horizonCounts"]) == set(YEARS)
            and all(sum(row.values()) == halt["starts"] for row in halt["horizonCounts"].values()),
            "Opening-halt sensitivity is not the verified Nasdaq post-gap scope")
    manifest = dict(schemaVersion=1, scope=SCOPE, through=str(THROUGH), inputsAsOf=result["inputsAsOf"],
                    noticeReviewedAt=reviewed.isoformat(), resultsVerifiedAt=verified.isoformat(),
                    files=dict(sorted(files.items())))
    return manifest, result, windows, proof, halt


def prepare_manifest(root):
    return release_evidence(root)[0]


def release_entry(root, day, observed):
    path = safe_path(root, REGISTRY)
    registry = read(path) if path.is_file() else {"schemaVersion": 1, "releases": []}
    require(registry["schemaVersion"] == 1 and isinstance(registry["releases"], list) and len(registry["releases"]) <= 1,
            "Unknown second-cohort release registry")
    if not registry["releases"]:
        return None
    entry, = registry["releases"]
    require(entry["through"] == str(THROUGH) and entry["manifestPath"] == MANIFEST
            and entry["publicReadbackPath"] == READBACK and digest_value(entry["manifestSha256"])
            and digest_value(entry["publicReadbackSha256"]), "Invalid second-cohort release registration")
    published = instant(entry["publishedAt"])
    return entry if observed >= published and day >= published.astimezone(TZ).date() else None


def pair_report(root, day, observed, window=None):
    clock = dict(asOf=day.isoformat(), observedAt=observed.isoformat())
    entry = release_entry(root, day, observed)
    if entry is None:
        return dict(status="not_yet_available", through=str(THROUGH), publishedAt=None, **clock)
    manifest = read(fixed_file(root, MANIFEST, entry["manifestSha256"]))
    expected, result, windows, proof, halt = release_evidence(root)
    require(manifest == expected, "Published second-cohort support differs from its release manifest")
    receipt = read(fixed_file(root, READBACK, entry["publicReadbackSha256"]))
    published = instant(receipt["observedAt"])
    require(receipt["schemaVersion"] == 1 and receipt["repository"] == "weiaijie/blog"
            and receipt["branch"] == "redesign-pc" and isinstance(receipt["commit"], str)
            and COMMIT.fullmatch(receipt["commit"])
            and instant(manifest["resultsVerifiedAt"]) <= published == instant(entry["publishedAt"])
            and receipt["files"] == {**manifest["files"], MANIFEST: entry["manifestSha256"]},
            "The second cohort is not bound to the exact public Git readback")
    metadata = dict(**clock, through=str(THROUGH), publishedAt=entry["publishedAt"], inputsAsOf=result["inputsAsOf"],
                    noticeReviewedAt=manifest["noticeReviewedAt"], verificationFinishedAt=proof["verificationFinishedAt"])
    if window is not None:
        case, years = window
        code = CASE_TO_CODE[case]
        info = dict(comparison=case, duration=int(years), kind="latest", **metadata)
        if code in result["blocked"]:
            return dict(status="blocked", reason=result["blocked"][code]["reason"], **info)
        item = windows[case][years]
        if item is None:
            return dict(status="insufficient_mature_windows", **info)
        review = item["latest"]
        replay = read(fixed_file(root, review["path"], review["sha256"]))
        require(replay["comparison"] == case and replay["duration"] == int(years)
                and replay["start"] == review["start"] and replay["end"] == review["end"],
                "A paired replay differs from the verified window identity")
        return dict(replay, status="verified", kind="latest", **metadata)
    config = read(safe_path(root, CONFIG))
    settings = dict(capitalCny=config["capitalCny"], feeScenario=config["feeScenario"],
                    rebalance=config["rebalance"], annualTarget=config["targetAnnualizedReturn"])
    return {**result, **metadata, "status": "verified", "settings": settings,
            "windowEndpoint": WINDOW_ENDPOINT, "reportPath": RESULTS, "noticeEvidencePath": NOTICE,
            "verificationPath": VERIFICATION, "openingHaltStudy": halt, "openingHaltReportPath": HALT_REPORT,
            "releaseManifestSha256": entry["manifestSha256"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    create(args.output, prepare_manifest(args.root))
