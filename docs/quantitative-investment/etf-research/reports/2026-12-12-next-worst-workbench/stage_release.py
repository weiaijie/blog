"""Deploy an independently read-back workbench release with rollback."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import fcntl
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen
from zoneinfo import ZoneInfo


ROOT = Path("/home/ubuntu/projects/etf-research-git-snapshot/docs/quantitative-investment/etf-research")
BASE = "http://10.1.1.120:18766"
SERVICE = "etf-research-dashboard.service"
API = "/api/v1/research/etf-expansion/"
NEW_ROUTES = (API + "next-worst", API + "next-worst-window")
ENTRY = "site/workbench/index.html"
MANIFEST = "site/workbench/.vite/manifest.json"
INVENTORY = "config/archive_inventory.json"
API_SOURCE = "scripts/etf_expansion_api.py"
PAIR_REGISTRY = "config/etf_expansion_next_worst_releases.json"
COMPARISON_CONFIG = "config/etf_expansion_comparisons.json"
PAIR_MANIFEST = "reports/2026-12-12-next-cohort-worst/release-manifest.json"
PAIR_READBACK = "reports/2026-12-12-next-cohort-worst/public-readback.json"
REPLACEABLE = {ENTRY, MANIFEST, INVENTORY, API_SOURCE}
PROTECTED_FILES = (
    "config/active_run.json", "config/etf_backtest_v9.json", "config/etf_expansion_releases.json",
    "config/a_share_research.json", "site/operation_status.json", "site/stock-research.json",
    "scripts/etf_expansion_pilot_pairs.py", "config/etf_expansion_pilot_pair_releases.json",
    "scripts/etf_expansion_next_pairs.py", "config/etf_expansion_next_pair_releases.json",
)
CODE_PATHS = {API_SOURCE, "scripts/etf_expansion_next_worst.py"}
PREVIOUS_REPORT = Path(__file__).resolve().parent.parent / "2026-12-12-next-cohort-workbench"
RELEASE_COMMIT = "f877458863ab332bca16e324dd5798273fada774"
RUNTIME_DIGEST = "19197a7e0bc7b52d89728a51de48df4d746181a7915252a7859554533aebf973"
CONTRACT_DIGEST = "79ea2174c3569dcc0d4ce65c5297cad83d9b24f4b8dbc84a2e9d9825c9cd0ba1"
ASSET = re.compile(r"site/workbench/assets/[A-Za-z0-9_.-]+\.[A-Za-z0-9]+")
SHA = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
FIXED = urlencode({"asOf": "2026-12-12T08:20:00+08:00"})
PROTECTED_ROUTES = (
    "/api/v7/backtest/options", "/api/v8/backtest/options", "/api/v9/backtest/options",
    "/api/v9/backtest/data-change", "/api/v9/market-data",
    "/market-data.json", "/stock-research.json",
    "/api/v1/research/forward-milestones?" + FIXED,
    "/api/v1/research/observation?" + FIXED,
    API + "day?day=2026-12-11&" + FIXED, API + "status?" + FIXED,
    API + "review?period=1&" + FIXED, API + "common-windows",
    API + "recovery-windows", API + "qualifications",
    API + "pilot-pairs?asOf=2026-12-12&observedAt=2026-12-12T08%3A20%3A14.711128%2B00%3A00",
    API + "pilot-pair-window?asOf=2026-12-12&observedAt=2026-12-12T08%3A20%3A14.711128%2B00%3A00&case=csi_500&years=2&kind=latest",
)
ZONE = ZoneInfo("Asia/Shanghai")


# Check the same fixed-clock, already-published second-cohort responses as the prior release.
for _row in json.loads((PREVIOUS_REPORT / "agent-contract.json").read_bytes())["probes"]:
    if _row["status"] == 200:
        PROTECTED_ROUTES += (_row["path"],)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def utc_now():
    return datetime.now(timezone.utc)


def system(*parts):
    return subprocess.check_output(["systemctl", "--user", *parts], text=True).strip()


def response(path, timeout=45):
    try:
        with urlopen(BASE + path, timeout=timeout) as reply:
            return reply.status, reply.read()
    except HTTPError as error:
        return error.code, error.read()


def hashes(routes, timeout=45):
    with ThreadPoolExecutor(max_workers=5) as executor:
        results = dict(zip(routes, executor.map(lambda path: response(path, timeout), routes), strict=True))
    return {route: {"status": status, "sha256": digest(body)} for route, (status, body) in results.items()}


def verify_protected(expected):
    warmed = {}
    durations = {}
    for route in ("/api/v9/backtest/options", "/api/v9/backtest/data-change", "/api/v9/market-data"):
        began = time.monotonic()
        status, body = response(route, timeout=180)
        warmed[route] = {"status": status, "sha256": digest(body)}
        durations[route] = round(time.monotonic() - began, 6)
        require(warmed[route] == expected[route], "Protected v9 response differs: " + route)
    remaining = [route for route in PROTECTED_ROUTES if route not in warmed]
    require({**warmed, **hashes(remaining, 180)} == expected, "A protected live route changed")
    return durations


def write(path, value):
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    atomic(path, raw)


def exact_target(path):
    logical = PurePosixPath(path)
    target = ROOT / path
    require(not logical.is_absolute() and ".." not in logical.parts and str(logical) == path
            and target.resolve() == target, "Invalid or symlinked deployment target: " + path)
    return target


def atomic(target, body):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix="." + target.name + ".", delete=False) as handle:
        candidate = Path(handle.name)
        handle.write(body)
        os.fchmod(handle.fileno(), 0o644)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        candidate.replace(target)
    finally:
        candidate.unlink(missing_ok=True)


def timers():
    listed = system("list-unit-files", "etf-research-*.timer", "--no-legend", "--no-pager").splitlines()
    entries = {}
    for line in listed:
        name, enabled, *_ = line.split()
        entries[name] = {"enabled": enabled, "active": system("is-active", name),
                         "unitSha256": digest(system("cat", name).encode()),
                         "next": system("show", name, "-p", "NextElapseUSecRealtime", "--value")}
    require(len(entries) == 15 and all(row["enabled"] == "enabled" and row["active"] == "active"
                                      for row in entries.values()), "ETF timer health differs")
    return entries


def live_workbench():
    require(system("show", SERVICE, "-p", "WorkingDirectory", "--value") == str(ROOT)
            and system("is-active", SERVICE) == "active", "Not the expected enabled dashboard")
    body = exact_target(ENTRY).read_bytes()
    require(response("/workbench/") == (200, body), "Unconfirmed active workbench entry")
    return digest(body)


def current_baseline(expected=None):
    entry = live_workbench()
    if expected is None:
        control = hashes(PROTECTED_ROUTES, 180)
        warmed = {}
    else:
        warmed = verify_protected(expected)
        control = expected
    require(all(item["status"] == 200 for item in control.values()), "Control route unavailable: " + str(control))
    require(all(status["status"] == 404 for status in hashes(NEW_ROUTES).values()), "Candidate route already served")
    pointers = {name: digest(exact_target(name).read_bytes()) for name in
                {*REPLACEABLE, *PROTECTED_FILES, "site/health_status.json"}}
    require(pointers[ENTRY] == entry, "Workstation entry changed during baseline")
    return {"observedAt": utc_now().isoformat(), "pid": system("show", SERVICE, "-p", "MainPID", "--value"),
            "protectedResponses": control, "activePointers": pointers, "timers": timers(),
            "protectedWarmupSeconds": warmed}


def vites(files):
    manifest = json.loads(files[MANIFEST])
    index = manifest["index.html"]
    require(index.get("isEntry") is True, "Invalid Vite entry")
    assets = set()
    for row in manifest.values():
        assets.update("site/workbench/" + path for path in (row["file"], *row.get("css", []), *row.get("assets", [])))
        require(all(key in manifest for key in (*row.get("imports", []), *row.get("dynamicImports", []))),
                "Missing manifest import")
    require(all(ASSET.fullmatch(name) for name in assets), "Unexpected Vite artifact path")
    require(all(("/workbench/" + name).encode() in files[ENTRY] for name in (index["file"], *index.get("css", []))),
            "The HTML and manifest have different index assets")
    return assets


def valid_path(name):
    path = PurePosixPath(name)
    if not name or path.is_absolute() or ".." in path.parts or str(path) != name:
        return False
    if name in CODE_PATHS | {PAIR_REGISTRY, ENTRY, MANIFEST} or ASSET.fullmatch(name):
        return True
    if name in {"config/etf_expansion_comparisons.json", "config/etf_expansion_next_pair_releases.json"}:
        return True
    if name.startswith("reports/2026-12-") and path.suffix in {".json", ".body"}:
        return True
    if name.startswith("reports/2026-12-") and path.name in {"reproduce.py", "reproduce_windows.py", "verify.py"}:
        return True
    return name.startswith("data/snapshots/etf-expansion-2026-12-") and path.name == "manifest.json"


def read_approved(tar_path, proof_path, commit, contract):
    proof = json.loads(proof_path.read_bytes())
    require(proof["ref"] in ("redesign-pc", "refs/heads/redesign-pc") and commit == RELEASE_COMMIT
            and proof["commit"] == commit, "GitHub proof is for the wrong commit")
    require(digest(tar_path.read_bytes()) == proof["tarSha256"] == RUNTIME_DIGEST, "Runtime package SHA differs")
    stable = json.dumps(contract, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    require(digest(stable) == CONTRACT_DIGEST, "Fixed Agent test contract differs")
    expected = proof["runtimeFiles"]
    changed = proof["changedFileSha256"]
    require(all(valid_path(name) and SHA.fullmatch(value) for name, value in expected.items()),
            "Unexpected approved runtime path")
    require(all(expected[name] == changed[name] for name in expected.keys() & changed.keys()),
            "Read-back proofs disagree")
    files = {}
    with tarfile.open(tar_path, "r:*") as tar:
        for item in tar:
            require(item.isfile() and item.name in expected and item.name not in files,
                    "Non-file, unknown or duplicate tar member")
            with tar.extractfile(item) as stream:
                files[item.name] = stream.read()
    require({name: digest(body) for name, body in files.items()} == expected, "Runtime package file hashes differ")
    assets = vites(files)
    manifest_files = json.loads(files[PAIR_MANIFEST])["files"]
    require(set(contract["nonBuildFiles"]) == set(manifest_files) | CODE_PATHS | {PAIR_MANIFEST, PAIR_READBACK, PAIR_REGISTRY}
            and all(expected[name] == shade for name, shade in manifest_files.items()),
            "GitHub readback differs from the exact study evidence manifest")
    require(set(files) == set(contract["nonBuildFiles"]) | assets | {ENTRY, MANIFEST},
            "Approved runtime package differs from release file contract")
    require({MANIFEST, ENTRY} <= changed.keys(), "Missing changed Vite release pointers")
    for name in (key for key in files if key.endswith(".py")):
        compile(files[name], name, "exec")
    return files, assets, proof


def local_stage(files, scratch):
    staged = scratch / "stage"
    staged.mkdir(exist_ok=False)
    for name, body in files.items():
        path = staged / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        live = exact_target(name)
        if live.exists() and name not in REPLACEABLE:
            require(live.is_file() and live.read_bytes() == body, "Immutable live path differs: " + name)
    sys.path.insert(0, str(ROOT / "src"))
    from etf_research.workbench_assets import workbench_assets
    return workbench_assets(staged / "site")


def isolated_checks(contract, staged):
    for name, sha in contract.get("immutableLiveDependencies", {}).items():
        require(valid_path(name) and SHA.fullmatch(sha), "Unexpected immutable semantic dependency")
        target = staged / name
        body = exact_target(name).read_bytes()
        require(digest(body) == sha, "An existing semantic dependency differs: " + name)
        if target.is_file():
            require(target.read_bytes() == body, "Existing semantic dependency is ambiguous: " + name)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
    sys.path[:0] = [str(staged / "scripts"), str(ROOT / "scripts")]
    api = importlib.import_module("etf_expansion_api")
    inter = importlib.import_module("interactive_backtest")
    require(Path(api.__file__).is_relative_to(staged), "Staged API was not loaded")

    def fetch(path):
        request = urlsplit(path)
        route = api.PATHS[request.path]
        try:
            return 200, inter.encode(api.answer(route, request.query, staged, utc_now()))
        except inter.InputError as error:
            return 400, inter.encode({"error": str(error)})

    return checks(contract, fetch)


def lock(handle, name):
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        raise ValueError("Wait for the existing collector or archive: " + name) from error


def quiet(snapshot):
    for timer, data in snapshot.items():
        next_run = datetime.strptime(data["next"].rsplit(" ", 1)[0], "%a %Y-%m-%d %H:%M:%S").replace(tzinfo=ZONE)
        require((next_run - utc_now()).total_seconds() >= 180, "Wait for the existing timer: " + timer)
        status = system("show", timer.removesuffix(".timer") + ".service", "-p", "ActiveState", "--value")
        require(status not in ("active", "activating", "deactivating"), "Wait for the existing timed instance: " + timer)


def reopened(expected):
    for attempt in range(28):
        try:
            if response("/workbench/") == (200, expected):
                return
        except (URLError, TimeoutError, ConnectionError):
            if attempt == 27:
                raise
        time.sleep(0.5)
    raise ValueError("Dashboard failed to reopen")


def checks(contract, fetch):
    results = {}
    for row in contract["probes"]:
        allowed = any(row["path"] == route or row["path"].startswith(route + "?") for route in NEW_ROUTES)
        require(allowed, "Candidate probe path outside release")
        status, raw = fetch(row["path"])
        require(status == row["status"], f"Unexpected HTTP {status} for {row['label']}")
        payload = json.loads(raw)
        for key, value in row.get("equals", {}).items():
            current = payload
            for component in key.split("/"):
                current = current[int(component)] if isinstance(current, list) else current[component]
            require(current == value, f"Candidate probe differs for {row['label']}: {key}")
        require(not (payload.keys() & set(row.get("absent", []))), "Early response exposed unavailable data")
        if "jsonSha256" in row:
            stable = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            require(digest(stable) == row["jsonSha256"], "Candidate HTTP and offline full JSON differ")
        results[row["label"]] = {"httpStatus": status, "responseSha256": digest(raw)}
    return results


def remove_release(changed, members, backup):
    for name, existed in reversed(changed):
        target = exact_target(name)
        if existed:
            atomic(target, (backup / name).read_bytes())
        elif name == PAIR_REGISTRY and target.is_file():
            require(digest(target.read_bytes()) == members[name], "Live candidate registry changed during rollback")
            preserved = target.parent / ".runtime" / backup.parent.name
            preserved.mkdir(parents=True, exist_ok=True)
            require(target.stat().st_dev == preserved.stat().st_dev, "Rollback target is on a different filesystem")
            target.replace(preserved / target.name)


def verify_rollback(old_entry, protected, old_assets):
    system("restart", SERVICE)
    reopened(old_entry)
    require(all(row["status"] == 404 for row in hashes(NEW_ROUTES).values()), "Rollback route check failed")
    verify_protected(protected)
    require(all(digest(exact_target(name).read_bytes()) == sha for name, sha in old_assets.items()),
            "Old build files differ after rollback")


def verify_previous_files():
    from previous_archive_gate import PRIOR_COMMIT, PRIOR_PROOF_SHA
    raw = (PREVIOUS_REPORT / "deployment-github-readback.json").read_bytes()
    require(digest(raw) == PRIOR_PROOF_SHA, "Unexpected previous release proof")
    previous = json.loads(raw)
    expected = previous["runtimeFiles"]
    require(previous["commit"] == PRIOR_COMMIT and len(expected) == 90, "Unexpected previous release inventory")
    for name, shade in expected.items():
        require(digest(exact_target(name).read_bytes()) == shade, "Previous live path changed: " + name)
    return len(expected)


def install(files, route_assets, snapshot, contract, scratch, commit, isolated):
    from etf_research.evidence_archive import inventory as archive_inventory
    from etf_research.workbench_assets import workbench_assets

    old_routes = workbench_assets(ROOT / "site")
    old_assets = {"site/" + name: digest(exact_target("site/" + name).read_bytes())
                  for name, _ in old_routes.values() if "assets/" in name}
    backup = scratch / "rollback"
    backup.mkdir()
    with ExitStack() as stack:
        quiet(snapshot["timers"])
        for value in ("health", "expansion"):
            handle = stack.enter_context((ROOT / ".runtime" / (value + ".lock")).open("r+b"))
            lock(handle, value)
        require({name: digest(exact_target(name).read_bytes()) for name in snapshot["activePointers"]}
                == snapshot["activePointers"], "Live pointers changed after the preflight")
        require(verify_previous_files() == 90, "Unexpected previous runtime file count")
        require(hashes(PROTECTED_ROUTES, 180) == snapshot["protectedResponses"], "Protected endpoints changed after preflight")
        old_entry = exact_target(ENTRY).read_bytes()
        before = exact_target(INVENTORY).read_bytes()
        inventory = json.loads(before)
        previous_members = set(inventory["files"])
        inventory["files"] = sorted(previous_members | files.keys())
        members = {**files, INVENTORY: (json.dumps(inventory, ensure_ascii=False, indent=2) + "\n").encode()}
        member_digests = {name: digest(body) for name, body in members.items()}
        changed = []
        restarted = False
        try:
            order = sorted(set(members) - {API_SOURCE, ENTRY}) + [API_SOURCE, ENTRY]
            for name in order:
                target = exact_target(name)
                old = target.read_bytes() if target.is_file() else None
                if old == members[name]:
                    continue
                require(old is None or name in REPLACEABLE, "Existing immutable deploy member changed")
                if old is not None:
                    atomic(backup / name, old)
                atomic(target, members[name])
                changed.append((name, old is not None))
            restarted = True
            system("restart", SERVICE)
            reopened(files[ENTRY])
            cold_durations = verify_protected(snapshot["protectedResponses"])
            for route, (name, _) in route_assets.items():
                require(response(route) == (200, files["site/" + name]), "HTTP build asset differs: " + route)
            live_probes = checks(contract, response)
            require(live_probes == isolated, "Isolated and live candidate response bytes differ")
            after = timers()
            require(after == snapshot["timers"], "ETF timer integrity or scheduled times changed")
            require(all(digest(exact_target(name).read_bytes()) == snapshot["activePointers"][name]
                        for name in PROTECTED_FILES), "Existing pointers changed")
            require(all(exact_target(name).read_bytes() == body for name, body in members.items()),
                    "Installed files differ or archive inventory was changed")
            archive_members = set(archive_inventory(ROOT))
            require(files.keys() <= archive_members, "The real evidence inventory omitted deployed artifacts")
            require(all(digest(exact_target(name).read_bytes()) == sha for name, sha in old_assets.items()),
                    "Existing immutable workbench assets differ")
            write(scratch / "rollback-state.json", {
                "commit": commit, "changed": changed, "members": member_digests,
                "oldAssets": old_assets, "protectedResponses": snapshot["protectedResponses"],
            })
        except Exception:
            remove_release(changed, member_digests, backup)
            if restarted:
                verify_rollback(old_entry, snapshot["protectedResponses"], old_assets)
            raise
    return {"state": "deployed", "observedAt": utc_now().isoformat(), "timerCount": len(after),
            "timersUnchanged": after == snapshot["timers"], "protectedResponses": snapshot["protectedResponses"],
            "preservedPointers": {name: snapshot["activePointers"][name] for name in PROTECTED_FILES},
            "previousEntrySha256": digest(old_entry), "currentEntrySha256": digest(files[ENTRY]),
            "previousPid": snapshot["pid"], "pid": system("show", SERVICE, "-p", "MainPID", "--value"),
            "archiveInventorySha256": digest(members[INVENTORY]), "archiveCoverageMembers": len(files),
            "archiveInventoryResolvedMembers": len(archive_members),
            "archiveInventoryNewPaths": len(files.keys() - previous_members),
            "servedAssetRoutes": len(route_assets), "candidateProbes": live_probes,
            "preservedOldAssetPaths": len(old_assets), "protectedColdStartSeconds": cold_durations}


def roll_back(state_path, commit):
    state = json.loads(state_path.read_bytes())
    old_assets = state["oldAssets"]
    timers_before = timers()
    require(COMMIT.fullmatch(commit) and commit == state["commit"], "Rollback release differs")
    members, changed = state["members"], state["changed"]
    require(all((name in REPLACEABLE or valid_path(name)) and SHA.fullmatch(sha) for name, sha in members.items())
            and {name for name, _ in changed} <= members.keys(), "Unexpected rollback member")
    backup = state_path.parent / "rollback"
    with ExitStack() as stack:
        quiet(timers_before)
        for value in ("health", "expansion"):
            handle = stack.enter_context((ROOT / ".runtime" / (value + ".lock")).open("r+b"))
            lock(handle, value)
        require(all(digest(exact_target(name).read_bytes()) == members[name] for name, _ in changed),
                "Installed state changed; automatic rollback would overwrite later changes")
        old_entry = (backup / ENTRY).read_bytes()
        remove_release(changed, members, backup)
        verify_rollback(old_entry, state["protectedResponses"], old_assets)
        require(timers() == timers_before, "Rollback timer comparison failed")
    return {"state": "rolled_back", "observedAt": utc_now().isoformat(), "commit": commit}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("baseline", "preflight", "apply", "rollback"))
    parser.add_argument("--tar", type=Path)
    parser.add_argument("--proof", type=Path)
    parser.add_argument("--commit")
    parser.add_argument("--contract", type=Path)
    parser.add_argument("--preflight", type=Path)
    parser.add_argument("--trigger-record", type=Path, help="saved original timer observation if verifying on a later day")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--rollback-state", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    require(not args.out.exists(), "Choose a new receipt filename")
    if args.mode == "rollback":
        write(args.out, roll_back(args.rollback_state, args.commit))
        return
    expected_before = json.loads(args.reference.read_bytes())["protectedResponses"] if args.reference else None
    snapshot = current_baseline(expected_before)
    if args.mode == "baseline":
        write(args.out, snapshot)
        return
    contract = json.loads(args.contract.read_bytes())
    verified_previous_files = verify_previous_files()
    files, assets, proof = read_approved(args.tar, args.proof, args.commit, contract)
    require(digest(files[API_SOURCE]) != snapshot["activePointers"][API_SOURCE],
            "The approved candidate module already matches production")
    archive_gate = None
    if args.mode == "apply":
        from previous_archive_gate import verify_scheduled_archive
        archive_gate = verify_scheduled_archive(ROOT, PREVIOUS_REPORT, args.out.parent, args.trigger_record)
        preflight = json.loads(args.preflight.read_bytes())
        prior = preflight["baseline"]
        require(preflight["state"] == "verified" and preflight["release"] == args.commit
                and preflight["runtimeFiles"] == proof["runtimeFiles"]
                and prior["pid"] == snapshot["pid"]
                and prior["protectedResponses"] == snapshot["protectedResponses"]
                and all(prior["activePointers"][name] == shade for name, shade in snapshot["activePointers"].items()
                        if name not in {"site/health_status.json", INVENTORY}),
                "An active release pointer changed after the approved preflight")
    with tempfile.TemporaryDirectory(prefix="next-worst-preflight-", dir=args.out.parent) as staging:
        route_assets = local_stage(files, Path(staging))
        isolated = isolated_checks(contract, Path(staging) / "stage")
        if args.mode == "preflight":
            result = {"state": "verified", "observedAt": utc_now().isoformat(), "baseline": snapshot,
                      "priorLiveFilesVerified": verified_previous_files,
                      "release": args.commit, "runtimeFiles": proof["runtimeFiles"], "assetCount": len(assets),
                      "archiveCaptureTargets": sorted(files), "candidateProbes": isolated}
        else:
            require(preflight["candidateProbes"] == isolated, "Candidate semantics differ after preflight")
            with tempfile.TemporaryDirectory(prefix="next-worst-rollback-", dir=args.out.parent,
                                             delete=False) as rollback:
                result = install(files, route_assets, snapshot, contract, Path(rollback), args.commit, isolated)
                print("Rollback state retained at " + str(Path(rollback) / "rollback-state.json"))
            result.update(commit=args.commit, runtimeFiles=proof["runtimeFiles"], runtimeTarSha256=proof["tarSha256"])
            result["priorArchive"] = archive_gate
    write(args.out, result)


if __name__ == "__main__":
    main()
