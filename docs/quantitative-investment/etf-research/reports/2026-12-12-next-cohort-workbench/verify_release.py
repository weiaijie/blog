"""Verify the pinned runtime bytes and optionally query the archived Agent cases."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROJECT = "docs/quantitative-investment/etf-research/"
API = "/api/v1/research/etf-expansion/"


def load(name):
    return json.loads((HERE / name).read_bytes())


def digest(body):
    return sha256(body).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fetch(url):
    request = Request(url, headers={"User-Agent": "ETF-research-release-verification"})
    try:
        with urlopen(request, timeout=90) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


def verify(github, base):
    publication = load("deployment-github-readback.json")
    release = load("deployment.json")
    contract = load("agent-contract.json")
    commit = publication["commit"]
    manifest = publication["runtimeFiles"]
    require(publication["ref"] == "refs/heads/redesign-pc" and len(commit) == 40
            and all(char in "0123456789abcdef" for char in commit), "Invalid public commit")
    require(release["state"] == "deployed" and release["commit"] == commit
            and release["runtimeFiles"] == manifest
            and release["runtimeTarSha256"] == publication["tarSha256"],
            "The deployment and independent GitHub readback differ")
    scopes = {item["label"]: item for item in contract["probes"]}
    require(set(scopes) == set(release["candidateProbes"]), "Different Agent probe sets")
    snapshot = load("../2026-12-12-1745-archive/scope-result.json")
    require(release["priorArchive"]["archiveSnapshot"] == snapshot["snapshot"]
            and snapshot["state"] == "verified", "Missing prior 17:45 restoration")

    def verify_member(item):
        name, sha = item
        rel = Path(name)
        require(not rel.is_absolute() and ".." not in rel.parts, "Invalid release member")
        status, data = (fetch(f"https://raw.githubusercontent.com/weiaijie/blog/{commit}/"
                              + quote(PROJECT + name, safe="/")) if github else (200, (ROOT / rel).read_bytes()))
        require(status == 200 and digest(data) == sha, "Release member differs: " + name)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(verify_member, manifest.items()))
    if base:
        for label, row in scopes.items():
            path = row["path"]
            require(path.partition("?")[0] in (API + "next-pairs", API + "next-pair-window"),
                    "Unexpected Agent route: " + path)
            status, body = fetch(base.rstrip("/") + path)
            receipt = release["candidateProbes"][label]
            require(status == row["status"] == receipt["httpStatus"]
                    and digest(body) == receipt["responseSha256"], "Agent response differs: " + label)
    return {"commit": commit, "source": "github" if github else "local_checkout",
            "verifiedRuntimeFiles": len(manifest), "verifiedLiveAgentQueries": len(scopes) if base else 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github", action="store_true", help="read immutable GitHub raw URLs at the deployed commit")
    parser.add_argument("--base-url", help="also check the unchanged original HTTP responses at the evidence clock")
    args = parser.parse_args()
    print(json.dumps(verify(args.github, args.base_url), ensure_ascii=False))
