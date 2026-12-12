"""Verify the original Dec 13 timer and restore the 90 previously published paths."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo

SCHEDULED = datetime(2026, 12, 13, 17, 45, tzinfo=ZoneInfo("Asia/Shanghai"))
UNIT = "etf-research-archive.service"
TIMER = "etf-research-archive.timer"
PRIOR_COMMIT = "3c80583d572a15a9a35953f710d61209b4a9b96a"
PRIOR_PROOF_SHA = "51f2ad8bab167d47360eb95414d93b9dce43af3f48a9606dbc5142a18df1a3bb"
STARTED = "7d4958e842da4a758f6c1cdc7b36dcc5"
FINISHED = "39f53479d3a045ac8e11786248231fbf"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def actual_time(row):
    return datetime.fromtimestamp(int(row["__REALTIME_TIMESTAMP"]) / 1_000_000, timezone.utc)


def journal(scheduled):
    raw = subprocess.check_output([
        "journalctl", "--user", "-u", UNIT, "--since", "@" + str(int(scheduled.timestamp())),
        "-o", "json", "--no-pager"])
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def timer_usec(interface, key):
    unit = "/org/freedesktop/systemd1/unit/etf_2dresearch_2darchive_2etimer"
    raw = subprocess.check_output(["busctl", "--user", "get-property", "org.freedesktop.systemd1",
                                   unit, "org.freedesktop.systemd1." + interface, key], text=True)
    kind, value = raw.split()
    require(kind == "t", "Unexpected D-Bus timer type: " + key)
    return int(value)


def observe_trigger(scheduled):
    if datetime.now(timezone.utc) < scheduled:
        raise ValueError("The scheduled archive timer occurrence is still in the future")
    due = int(scheduled.timestamp() * 1_000_000)
    last = timer_usec("Timer", "LastTriggerUSec")
    active_since = timer_usec("Unit", "ActiveEnterTimestamp")
    accuracy = timer_usec("Timer", "AccuracyUSec")
    args = ["systemctl", "--user", "show", TIMER, "-p", "Unit", "-p", "TimersCalendar", "-p", "TimersMonotonic"]
    unit = subprocess.check_output(args, text=True)
    require("Unit=" + UNIT in unit and "OnCalendar=*-*-* 17:45:00 Asia/Shanghai" in unit
            and "OnActiveUSec=1min " in unit, "Original timer configuration differs")
    # A reactivation one minute before the scheduled occurrence can also fire the
    # OnActiveSec trigger. It does not establish the original calendar invocation.
    require(0 < active_since < due - 60_000_000, "Unable to separate calendar and activation triggers")
    require(accuracy > 0 and due <= last < due + 86_400_000_000, "The last date is a different timer occurrence")
    rows = journal(scheduled)
    starts = [row for row in rows if row.get("MESSAGE_ID") == STARTED and row.get("USER_UNIT") == UNIT
              and int(row["__REALTIME_TIMESTAMP"]) >= last]
    require(starts, "No service start after the timer's actual trigger yet")
    start = min(starts, key=lambda row: int(row["__REALTIME_TIMESTAMP"]))
    invocation = start["USER_INVOCATION_ID"]
    require(re.fullmatch(r"[a-f0-9]{32}", invocation), "Invalid systemd invocation")
    return {"scheduledAt":scheduled.isoformat(), "observedAt":datetime.now(timezone.utc).isoformat(),
            "actualTriggerUsec":last, "accuracyUsec":accuracy, "activeSinceUsec":active_since,
            "journalStartUsec":int(start["__REALTIME_TIMESTAMP"]), "invocation":invocation,
            "bootId":start["_BOOT_ID"]}


def service_evidence(scheduled, ticket=None):
    if datetime.now(timezone.utc) < scheduled:
        raise ValueError("The scheduled archive timer occurrence is still in the future")
    observed = ticket if ticket is not None else observe_trigger(scheduled)
    due = int(scheduled.timestamp() * 1_000_000)
    require(observed["scheduledAt"] == scheduled.isoformat()
            and 0 < observed["activeSinceUsec"] < due - 60_000_000 and observed["accuracyUsec"] > 0
            and due <= observed["actualTriggerUsec"] < due + 86_400_000_000
            and observed["actualTriggerUsec"] <= observed["journalStartUsec"]
            and observed["journalStartUsec"] <= datetime.fromisoformat(observed["observedAt"]).timestamp() * 1_000_000
            and datetime.fromisoformat(observed["observedAt"]) <= datetime.now(timezone.utc)
            and re.fullmatch(r"[a-f0-9]{32}", observed["invocation"]), "Unexpected timer observation")
    invocation = observed["invocation"]
    rows = journal(scheduled)
    # Reopen the original invocation through the current journal tail. It may finish
    # long after its nominal trigger. A later retry never substitutes for its result.
    starts = [r for r in rows if r.get("MESSAGE_ID") == STARTED and r.get("USER_UNIT") == UNIT
              and int(r["__REALTIME_TIMESTAMP"]) >= observed["actualTriggerUsec"]]
    require(starts, "Original start is no longer in the journal")
    first = min(starts, key=lambda row: int(row["__REALTIME_TIMESTAMP"]))
    require(first.get("USER_INVOCATION_ID") == invocation and first["_BOOT_ID"] == observed["bootId"]
            and int(first["__REALTIME_TIMESTAMP"]) == observed["journalStartUsec"], "Original journal start changed")
    ends = [r for r in rows if r.get("MESSAGE_ID") == FINISHED and r.get("USER_UNIT") == UNIT
            and r.get("USER_INVOCATION_ID") == invocation and r.get("JOB_RESULT") == "done"]
    sources = [r for r in rows if r.get("_SYSTEMD_USER_UNIT") == UNIT
               and r.get("_SYSTEMD_INVOCATION_ID") == invocation and r.get("MESSAGE", "").startswith('{"snapshot":')]
    require(len(ends) == len(sources) == 1, "This scheduled invocation has no unique successful completion and receipt")
    require(actual_time(first) <= actual_time(sources[0]) <= actual_time(ends[0]), "Archive log times are unordered")
    return observed, actual_time(ends[0]), json.loads(sources[0]["MESSAGE"])


def restore_paths(source, destination, identity, expected):
    from etf_research.evidence_archive import object_path, read_archive_manifest, safe_path
    _, manifest_bytes, manifest = read_archive_manifest(source, identity)
    restored = {}
    for name, expected_sha in expected.items():
        row = manifest["files"].get(name)
        require(row is not None and row["sha256"] == expected_sha, "Scheduled archive does not match old path: " + name)
        file = safe_path(destination, name)
        file.parent.mkdir(parents=True, exist_ok=True)
        content = object_path(source, expected_sha).read_bytes()
        require(len(content) == row["bytes"] and digest(content) == expected_sha, "Archive content changed: " + name)
        with file.open("xb") as handle:
            handle.write(content)
        restored[name] = digest(file.read_bytes())
    require(restored == expected, "Restored old path or content differs")
    return digest(manifest_bytes), len(manifest["files"]), len(restored)


def verify_scheduled_archive(root, previous_report, scratch, trigger_record=None):
    ticket = json.loads(trigger_record.read_bytes()) if trigger_record else None
    observation, finished, receipt = service_evidence(SCHEDULED, ticket)
    invocation = observation["invocation"]
    sys.path[:0] = [str(root / "src"), str(root / "scripts")]
    from archive_evidence import mirror_receipt_dir
    from etf_research.evidence_archive import safe_path
    from etf_research.publication import sha
    original = (previous_report / "deployment-github-readback.json").read_bytes()
    require(digest(original) == PRIOR_PROOF_SHA, "Unknown previous release readback")
    proof = json.loads(original)
    expected = proof["runtimeFiles"]
    require(proof["commit"] == PRIOR_COMMIT and len(expected) == 90, "Unexpected previous release")
    primary = Path.home() / "projects/etf-research-evidence-archive"
    mirror = Path.home() / ".local/share/etf-research-recovery/archive"
    require(primary.stat().st_dev != mirror.stat().st_dev, "Mirror is on the primary filesystem")
    snapshot = receipt["snapshot"]
    require(re.fullmatch(r"[a-f0-9]{64}", snapshot), "Invalid archive identity")
    m = receipt["mirror"]
    require(m["snapshot"] == m["result"]["snapshot"] == snapshot and m["status"] == "verified"
            and receipt["files"] == m["result"]["verified_files"], "Scheduled mirror did not verify all primary paths")
    receipt_digest = m["receipt_sha256"]
    require(re.fullmatch(r"[a-f0-9]{64}", receipt_digest), "Invalid mirror receipt digest")
    receipt_path = safe_path(mirror_receipt_dir(primary, snapshot), receipt_digest + ".json")
    require(sha(receipt_path) == receipt_digest and json.loads(receipt_path.read_bytes()) ==
            {k: v for k,v in m.items() if k != "receipt_sha256"}, "Mirror receipt differs from the original journal")
    detail = {}
    for label, store in (("primary",primary),("mirror",mirror)):
        with tempfile.TemporaryDirectory(dir=scratch, prefix="recover-prior-" + label + "-") as tmp:
            sha256, count, recovered = restore_paths(store, Path(tmp), snapshot, expected)
        require(sha256 == m["source_manifest_sha256"] and count == receipt["files"], "Disk manifests disagree")
        detail[label] = {"manifestSha256":sha256, "filesInSnapshot":count, "restoredOriginalPaths":recovered}
    return {"state":"verified", "archiveSnapshot":snapshot, "originalArchiveInvocation":invocation,
            "triggerObservation":observation,"timerScheduledAt":SCHEDULED.isoformat(), "finishedAt":finished.isoformat(),
            "verifiedAt":datetime.now(timezone.utc).isoformat(), "previousCommit":PRIOR_COMMIT,
            "previousGithubProofSha256":PRIOR_PROOF_SHA,"mirrorReceiptSha256":receipt_digest,"disks":detail}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", type=Path, required=True)
    p.add_argument("--scratch",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--record-trigger", action="store_true", help="save the actual trigger while the known instance is running")
    p.add_argument("--use-trigger", type=Path, help="reopen the already observed original invocation after later triggers")
    args = p.parse_args()
    if args.record_trigger:
        data = observe_trigger(SCHEDULED)
    else:
        data = verify_scheduled_archive(args.project, Path(__file__).resolve().parent.parent / "2026-12-12-next-cohort-workbench",
                                        args.scratch, args.use_trigger)
    with args.out.open("x",encoding="utf8") as f:
        f.write(json.dumps(data,indent=2) + "\n")
