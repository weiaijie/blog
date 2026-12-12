"""Check the scheduled mirror and restore the approved research scope separately."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
FORWARD = "config/active_run.json"
V9 = "config/etf_backtest_v9.json"
REGISTRY = "config/etf_expansion_releases.json"
BASIS = "2026-12-12-v9-archive-closure/dependency-hashes.json"
RELEASE = "2026-12-12-pilot-pairs-workbench/deployment-github-readback.json"
RECOVERY = "2026-12-12-pilot-pairs-workbench/supplemental-recovery.json"
SEMANTICS = """
from datetime import date, datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

root = Path.cwd()
sys.path[:0] = [str(root / 'scripts'), str(root / 'src')]
from etf_expansion_pilot_pairs import pilot_pair_report
from interactive_backtest import encode
from recent_backtest import DEC11, options

checks = {}
if 'v9' in sys.argv[2:]:
    result = options(DEC11)
    checks['v9'] = {'profile': result['dataVersion'], 'through': result['last'],
                    'optionsSha256': sha256(encode(result)).hexdigest()}
if 'pilot' in sys.argv[2:]:
    clock = datetime.fromisoformat(sys.argv[1])
    result = pilot_pair_report(root, date(2026, 12, 12), clock)
    checks['pilot'] = {'status': result['status'], 'through': result['through'],
                       'cases': len(result['pairs']), 'windowEndpoint': result['windowEndpoint']}
print(json.dumps(checks, ensure_ascii=False))
"""


def digest(body):
    return sha256(body).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_bytes())


def current(root, name):
    from etf_research.evidence_archive import safe_path

    path = safe_path(root, name)
    return {"sha256": digest(path.read_bytes()), "bytes": path.stat().st_size}


def bundle_from(get, prefix):
    members = json.loads(get(prefix + "/manifest.json"))
    return {prefix + "/manifest.json": digest(get(prefix + "/manifest.json")),
            **{prefix + "/" + name: sha for name, sha in members.items()}}


def select(project, published_reports):
    from etf_research.evidence_archive import inventory, safe_path
    from etf_research.publication import verify_bundle

    prior = load(published_reports / BASIS)
    published = load(published_reports / RELEASE)
    recovery = load(published_reports / RECOVERY)
    applications = published["runtimeFiles"]
    raw = {name: record["sha256"] for name, record in recovery["sourceReadback"]["files"].items()}
    v9_before = {name: sha for name, sha, _ in prior["rows"]}
    get = lambda name: safe_path(project, name).read_bytes()
    pointer = json.loads(get(FORWARD))
    v9_marker = json.loads(get(V9))
    v9 = {V9: digest(get(V9)), REGISTRY: digest(get(REGISTRY))}
    for name in ("releaseDirectory", "noticeRefreshDirectory"):
        verify_bundle(safe_path(project, v9_marker[name]))
        v9.update(bundle_from(get, v9_marker[name]))
    runtime_release = json.loads(get(v9_marker["releaseDirectory"] + "/release.json"))
    register = "data/snapshots/" + runtime_release["registration"]["receipt"]
    verify_bundle(safe_path(project, register))
    v9.update(bundle_from(get, register))
    if runtime_release["sourceRegisterManifestSha256"] != v9[register + "/manifest.json"]:
        raise ValueError("Registered evidence differs from the exact v9 runtime package")
    if v9_marker["releaseManifestSha256"] != v9[v9_marker["releaseDirectory"] + "/manifest.json"]:
        raise ValueError("Running v9 marker differs from the exact v9 runtime package")
    forward = {FORWARD: digest(get(FORWARD)), **bundle_from(get, pointer["bundle"])}
    verify_bundle(safe_path(project, pointer["bundle"]))
    require(forward[pointer["bundle"] + "/manifest.json"] == pointer["bundle_manifest_sha256"]
            and pointer["checkpoint"] in forward,
            "The active 18-account checkpoint does not share its published bundle")
    groups = {"pilotSohuEvidence": raw, "pilotWorkbench": applications, "v9Current": v9, "forward18": forward}
    archive_pool = set(inventory(project))
    names = set().union(*[group.keys() for group in groups.values()], v9_before.keys())
    missing = sorted(name for name in names if not safe_path(project, name).is_file())
    scope = {name: current(project, name) for name in sorted(names - set(missing))}
    for label, members in groups.items():
        require(all(scope.get(name, {}).get("sha256") == sha for name, sha in members.items()),
                "An exact named source group differs: " + label)
    changes = {name: {"prior": sha, "current": scope.get(name, {}).get("sha256")}
               for name, sha in v9_before.items() if scope.get(name, {}).get("sha256") != sha}
    groups = {name: sorted(members) for name, members in groups.items()}
    groups["v9PriorObservedClosure"] = sorted(v9_before)
    return {"observedAt": datetime.now(timezone.utc).isoformat(), "groups": groups,
            "files": scope, "notAvailableInProduction": missing,
            "notInAutomaticInventory": sorted(names - archive_pool),
            "earlierV9ScopeChanges": changes, "workbenchGitCommit": published["commit"],
            "sohuGitCommit": recovery["sourceCommit"], "publishedReportDigests": {
                name: digest((published_reports / name).read_bytes()) for name in (BASIS, RELEASE, RECOVERY)
            }}


def check_archives(stores, snapshot, expected, receipt, restore_to):
    from archive_evidence import mirror_status
    from etf_research.evidence_archive import (
        object_path, read_archive_manifest, safe_path, verify_snapshot_files,
    )
    from etf_research.forward import digest as checkpoint_digest
    from etf_research.publication import sync_dir, verify_bundle

    primary, mirror = stores
    require(primary.stat().st_dev != mirror.stat().st_dev, "Mirror is on the same disk filesystem")
    _, primary_bytes, archive = read_archive_manifest(primary, snapshot)
    _, mirror_bytes, mirror_archive = read_archive_manifest(mirror, snapshot)
    require(primary_bytes == mirror_bytes and archive == mirror_archive, "Dual snapshot manifests differ")
    require(receipt["snapshot"] == snapshot and receipt["files"] == len(archive["files"])
            and receipt["mirror"]["status"] == "verified"
            and receipt["mirror"]["result"]["verified_files"] == len(archive["files"])
            and receipt["mirror"]["source_manifest_sha256"] == digest(primary_bytes),
            "Scheduled mirror receipt does not cover this exact snapshot")
    require(mirror_status(primary, snapshot) == receipt["mirror"], "Sealed mirror receipt differs from the journal")
    files = archive["files"]
    groups = expected["groups"]
    absent = sorted(set.union(*(set(names) for names in groups.values())) - files.keys())
    differing = {name: {"prepared": value, "archive": files[name]}
                 for name, value in expected["files"].items() if name in files and value != files[name]}
    selection = {name: files[name] for name in expected["files"] if name in files}
    for disk in stores:
        verify_snapshot_files(disk, {"files": selection}, {})
    require(not restore_to.exists() and all(not restore_to.resolve().is_relative_to(path.resolve()) for path in stores),
            "Restore destination must be separate and unused")
    restore_to.mkdir(parents=True, exist_ok=False)
    for name, entry in selection.items():
        target = safe_path(restore_to, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        body = object_path(mirror, entry["sha256"]).read_bytes()
        require(len(body) == entry["bytes"] and digest(body) == entry["sha256"], "Mirror object differs: " + name)
        with target.open("xb") as stream:
            stream.write(body)
        require(current(restore_to, name) == entry, "Restored bytes differ: " + name)
    sync_dir(restore_to)
    coverage = {name: {"files": len(members), "restored": len(set(members) & selection.keys()),
                       "changedAfterPreparation": len(set(members) & differing.keys())}
                for name, members in groups.items()}
    check = {"status": "unknown"}
    if not set(groups["forward18"]) & (set(absent) | differing.keys()):
        active = load(restore_to / FORWARD)
        verify_bundle(safe_path(restore_to, active["bundle"]))
        checkpoint = load(safe_path(restore_to, active["checkpoint"]))
        value = checkpoint_digest({key: val for key, val in checkpoint.items() if key != "checkpoint_sha256"})
        require(value == active["checkpoint_sha256"] == checkpoint["checkpoint_sha256"]
                and checkpoint["as_of"] == active["as_of"] and checkpoint["real_money"] is False
                and len(checkpoint["portfolios"]) == 18,
                "The restored 18-account checkpoint semantics differ")
        check = {"status": "verified", "through": active["as_of"], "portfolios": len(checkpoint["portfolios"]),
                 "forwardSessions": checkpoint["forward_sessions"], "checkpointSha256": value}
    issues = set(absent) | differing.keys()
    modes = []
    if not set(groups["v9Current"] + groups["v9PriorObservedClosure"]) & issues:
        modes.append("v9")
    if not set(groups["pilotWorkbench"]) & issues:
        modes.append("pilot")
    semantics = {}
    if modes:
        verification = subprocess.check_output(
            [sys.executable, "-B", "-c", SEMANTICS, archive["created_at_utc"], *modes],
            cwd=restore_to, text=True,
        )
        semantics = json.loads(verification)
        if "v9" in semantics:
            require(semantics["v9"] == {"profile": "verified-2026-12-11", "through": "2026-12-11",
                    "optionsSha256": "9dad8d99f3caf54ae97a84fe306528e7442b4c8978aee61ef87e1feda02247e3"},
                    "Restored v9 options differ from the verified production response")
        if "pilot" in semantics:
            require(semantics["pilot"]["status"] == "verified" and semantics["pilot"]["cases"] == 4,
                    "Restored candidate summary does not meet its published scope")
    return {"state": "verified" if not absent and not differing else "issues_retained",
            "observedAt": datetime.now(timezone.utc).isoformat(), "snapshot": snapshot,
            "manifestCreatedAt": archive["created_at_utc"], "mirrorStatus": receipt["mirror"]["status"],
            "mirrorReceiptSha256": receipt["mirror"]["receipt_sha256"],
            "compressedManifestSha256": digest(primary_bytes), "differentFilesystems": True,
            "archiveFiles": len(files), "archiveLogicalBytes": sum(row["bytes"] for row in files.values()),
            "objectAndRecoveryFiles": len(selection), "scopeResults": coverage,
            "absentFromSnapshot": absent, "changedAfterPreparation": differing, "forward18": check,
            "restoredResearchReadback": semantics,
            "fullArchiveRestored": False, "servicesActivated": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "verify"))
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--reports", type=Path)
    parser.add_argument("--primary", type=Path)
    parser.add_argument("--mirror", type=Path)
    parser.add_argument("--snapshot")
    parser.add_argument("--prepared", type=Path)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--restore", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sys.path[:0] = [str(args.project / "src"), str(args.project / "scripts")]
    if args.mode == "prepare":
        report = select(args.project, args.reports)
    else:
        require(not args.restore.resolve().is_relative_to(args.project.resolve()),
                "Restore destination cannot be inside the active project")
        report = check_archives((args.primary, args.mirror), args.snapshot, load(args.prepared),
                                load(args.receipt), args.restore)
    with args.output.open("xb") as output:
        output.write((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
