"""Reproduce the v9 and stock readbacks from an exact historical project copy."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


REPORT = Path(__file__).resolve().parent
ARCHIVE_MODULE = 'src/etf_research/evidence_archive.py'
POSTFLIGHT_SHA256 = '6117be651cefa56198bc23eb673ac356c6fe888ceaeaf879cee592df55e8ed15'
LOOPBACK = """
import hashlib
from http.server import ThreadingHTTPServer
import json
import sys
from threading import Thread
from urllib.request import urlopen

import serve_market

serve_market.latest()
checks = json.loads(sys.argv[1])
with ThreadingHTTPServer(("127.0.0.1", 0), serve_market.Handler) as server:
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        for label, expected in checks.items():
            address = f"http://127.0.0.1:{server.server_port}" + expected["path"]
            with urlopen(address, timeout=45) as response:
                actual = hashlib.sha256(response.read()).hexdigest()
                if response.status != expected["status"] or actual != expected["sha256"]:
                    raise ValueError("Restored response differs: " + label)
    finally:
        server.shutdown()
"""


def checked_bytes(path, expected):
    raw = path.read_bytes()
    if len(raw) != expected["bytes"] or hashlib.sha256(raw).hexdigest() != expected["sha256"]:
        raise ValueError("File does not match the published checksum: " + path.name)
    return raw


def postflight_archive_module(source, members):
    raw_receipt = (REPORT / 'inventory-postflight.json').read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != POSTFLIGHT_SHA256:
        raise ValueError('Deployment inventory receipt does not match the published checksum')
    postflight = json.loads(raw_receipt)
    changes = postflight['dependencyBytesChanged']
    if set(changes) != {ARCHIVE_MODULE}:
        raise ValueError('Deployment receipt must identify exactly the changed archive module')
    change = changes[ARCHIVE_MODULE]
    if change['before'] != members[ARCHIVE_MODULE]['sha256'] or change['after'] != postflight['archiveModuleSha256']:
        raise ValueError('Deployment receipt does not match the archived module versions')
    current = (source / ARCHIVE_MODULE).read_bytes()
    expected = {'sha256': change['after'], 'bytes': len(current)}
    checked_bytes(source / ARCHIVE_MODULE, expected)
    members[ARCHIVE_MODULE] = expected


def reproduce(source, scratch, postflight_inventory=False):
    source = source.resolve(strict=True)
    parent = (scratch or Path(tempfile.gettempdir())).resolve(strict=True)
    if parent.is_relative_to(source):
        raise ValueError("Temporary work must be outside the input project")
    receipt = json.loads((REPORT / "restore-evidence.json").read_bytes())
    manifest = json.loads((REPORT / "dependency-hashes.json").read_bytes())
    members = {name: {"sha256": digest, "bytes": size} for name, digest, size in manifest["rows"]}
    size = sum(row["bytes"] for row in members.values())
    if len(members) != receipt["verifiedPaths"] or size != receipt["logicalBytes"]:
        raise ValueError("Dependency list does not match the recovery receipt")
    if postflight_inventory:
        postflight_archive_module(source, members)
        size = sum(row['bytes'] for row in members.values())
    else:
        checked_bytes(source / ARCHIVE_MODULE, members[ARCHIVE_MODULE])
    if shutil.disk_usage(parent).free < 3 * size + 128 * 1024 * 1024:
        raise ValueError("Not enough disk space for an isolated reproduction")

    sys.path.insert(0, str(source / "src"))
    from etf_research.evidence_archive import capture, restore, safe_path, verify

    with tempfile.TemporaryDirectory(prefix="etf-archive-closure-", dir=parent) as temp:
        work = Path(temp)
        seed, store, restored = (work / name for name in ("seed", "archive", "restored"))
        seed.mkdir()
        for name, expected in members.items():
            original = checked_bytes(safe_path(source, name), expected)
            target = safe_path(seed, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(original)

        snapshot = capture(seed, store, members, compress_manifest=True)["snapshot"]
        if verify(store, snapshot)["files"] != members:
            raise ValueError("Captured dependencies differ from the published list")
        restore(store, snapshot, restored)
        for name, expected in members.items():
            checked_bytes(safe_path(restored, name), expected)

        runner = [sys.executable, "-B"]
        subprocess.run([*runner, "scripts/a_share_research.py", "--verify"], cwd=restored, check=True)
        subprocess.run([*runner, "-c", LOOPBACK, json.dumps(receipt["endpoints"])],
                       cwd=restored / "scripts", check=True)
    return {"verifiedPaths": len(members), "logicalBytes": size, "snapshot": snapshot,
            "inventoryPhase": "postflight" if postflight_inventory else "preflight",
            "archiveModuleSha256": members[ARCHIVE_MODULE]["sha256"],
            "endpointCount": len(receipt["endpoints"]), "stockCliVerified": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--postflight-inventory", action="store_true",
                        help="Require the archive module identified in the deployment inventory receipt")
    args = parser.parse_args()
    print(json.dumps(reproduce(args.source, args.scratch, args.postflight_inventory), ensure_ascii=False))
