"""Reconcile the 08:05 scheduled calendar capture with its archive and runtime."""
import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def get(path):
    return json.loads((ROOT / path).read_bytes())


def digest(path):
    return sha256((ROOT / path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.parse_args()
    runtime = get("runtime.json")
    receipt = get("receipt.json")
    archive = get("archive-manifest.json")
    start = get("records/started.json")
    result = get("records/result.json")
    manifest = get("records/manifest.json")
    require(receipt["archiveSha256"] == digest("archive-manifest.json")
            and receipt["manifestSha256"] == digest("records/manifest.json"),
            "Run receipt disagrees with archive or collected records")
    fields = {p.name for p in (ROOT / "records").iterdir() if p.is_file()}
    require(fields == set(manifest) | {"manifest.json"}, "Record inventory changed")
    for name in fields:
        rel = f"records/{name}"
        entry = archive["files"][f"{receipt['path']}/{rel}"]
        actual = digest(rel)
        require(actual == entry["sha256"] and (ROOT / rel).stat().st_size == entry["bytes"],
                f"Archive entry mismatch: {rel}")
        if name in manifest:
            require(actual == manifest[name], f"Data manifest entry mismatch: {rel}")
    require(runtime["archiveVerifiedFilesOnUbuntu"] == len(archive["files"]) == 18 and len(fields) == 10,
            "Archive coverage changed")
    require(result["year"] == receipt["year"] == start["year"] == 2027
            and result["status"] == receipt["status"] == "waiting_for_both_exchanges"
            and result["annualManifestSha256"] is None, "Annual calendar should remain unavailable")
    for exchange, current in result["sources"].items():
        rel = f"records/{exchange}.body"
        require(current["httpStatus"] == 200 and current["status"] == "not_listed"
                and current["candidates"] == [] and current["sha256"] == digest(rel)
                and digest(runtime["preservedPriorBodies"][exchange]) == digest(rel),
                f"Response scope or prior body differs: {exchange}")

    require(receipt["trigger"] == start["trigger"]
            and receipt["trigger"]["invocationId"] == runtime["serviceInvocationId"]
            and receipt["trigger"]["unit"] == runtime["timerUnit"]
            and receipt["trigger"]["timerRealtimeUsec"] == runtime["inheritedTimerRealtimeUsec"],
            "Invocation marker or inherited timing changed")
    journal = runtime["journal"]
    require(len(journal) == 3 and journal[1]["invocationId"] == runtime["serviceInvocationId"],
            "Journal does not identify the original service")
    logged = json.loads(journal[1]["message"])
    require(logged == {**result, "receipt": receipt}, "Journal output differs from the sealed records")
    require(runtime["serviceResult"] == "success" and runtime["serviceExitStatus"] == 0
            and runtime["serviceAfterState"] == "inactive", "Terminal service status differs")
    require(runtime["agent"]["calendarVerifiedThrough"] == "2026-12-31", "Public calendar through date differs")
    inherited = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(
        microseconds=runtime["inheritedTimerRealtimeUsec"])
    require(inherited == datetime.fromisoformat(runtime["inheritedTimerRealtime"])
            and inherited < datetime.fromisoformat(runtime["timerLastTriggerAt"]),
            "Inherited last trigger was mistaken for this scheduled run")
    sequence = [runtime["timerLastTriggerAt"], journal[0]["observedAt"], start["startedAt"],
                result["sources"]["sse"]["receivedAt"], result["sources"]["szse"]["receivedAt"],
                result["checkedAt"], receipt["archiveVerifiedAt"], journal[1]["observedAt"], journal[2]["observedAt"]]
    times = [datetime.fromisoformat(x) for x in sequence]
    require(times == sorted(times), "Scheduled collection timeline is out of order")
    print("08:05 original invocation, 10 record files and both missing 2027 calendars verified")


if __name__ == "__main__":
    main()
