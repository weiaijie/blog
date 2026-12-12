"""Refresh the previous precise-date regulator, issuer, and independent history queries."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from etf_research.http_capture import capture_attempt, fetch
from etf_research.publication import create, read, seal

OLD = ROOT / "reports/2026-12-11-cross-border-close-attribution/regulatory-sources/requests.json"
EVENING = ROOT / "reports/2026-12-11-us-etf-nav-evening/capture01/requests.json"


def jobs():
    old = read(OLD)
    evening = read(EVENING)
    selected = [(item["name"], item["url"], "https://eid.csrc.gov.cn/fund/disclose/index.html")
                for item in old if item["name"].startswith("csrc_nav_")]
    selected.extend((item["name"], item["url"], item["referer"]) for item in evening
                    if item["name"].startswith("eastmoney_history_") or item["name"] == "bosera_fund_nav")
    if len(selected) != 7:
        raise ValueError("Expected four exact-date queries, an issuer and two public history queries")
    return selected


def capture(output):
    output.mkdir(parents=True, exist_ok=False)
    def capture_one(job):
        name, url, referer = job

        def timed_attempt(folder, request_name, address, policy):
            receipt = capture_attempt(folder, request_name, address, policy, referer=referer)
            receipt["receivedAtUtc"] = datetime.now(timezone.utc).isoformat()
            return receipt

        return fetch(output, name, url, attempt_fn=timed_attempt,
                     additional_hosts=("www.bosera.com", "eid.csrc.gov.cn", "api.fund.eastmoney.com"))

    with ThreadPoolExecutor(max_workers=3) as pool:
        receipts = list(pool.map(capture_one, jobs()))
    create(output / "requests.json", receipts)
    seal(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    capture(parser.parse_args().output)
