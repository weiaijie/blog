"""Measure the duration of losses on the published paired account paths."""

import argparse
import hashlib
import json
from decimal import Decimal
from pathlib import Path


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
INDEX = HERE / "replays/index.json"
INDEX_SHA = "406daa3c56ee23c6b92cb96ea31ef183615d0c7060c840fd7ad0fc5894bd8caa"
OUTPUT = HERE / "underwater.json"


def verified_json(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Source bytes changed: {path.name}")
    return json.loads(data)


def duration(dates, below):
    """Count only closes strictly below the threshold; earliest longest wins ties."""
    total = sum(below)
    run = 0
    longest = 0
    last = None
    for index, underwater in enumerate(below):
        run = run + 1 if underwater else 0
        if run > longest:
            longest = run
            last = index
    return {
        "sessions": total,
        "longest": longest,
        "longestFrom": dates[last - longest + 1] if longest else None,
        "longestThrough": dates[last] if longest else None,
        "longestRecoveredOn": dates[last + 1] if longest and last + 1 < len(dates) else None,
        "stillBelowAtEndSessions": run,
    }


def account(rows):
    dates = [row["date"] for row in rows]
    equity = [Decimal(row["equity"]) for row in rows]
    if dates != sorted(set(dates)) or equity[0] != 100000:
        raise ValueError("Unexpected trading dates or opening equity")
    peak = equity[0]
    below_peak = []
    for close, row in zip(equity, rows, strict=True):
        peak = max(peak, close)
        underwater = close < peak
        if underwater != (Decimal(row["drawdown"]) < 0):
            raise ValueError(f"Drawdown sign differs on {row['date']}")
        below_peak.append(underwater)
    return {
        "closes": len(dates),
        "belowStartingCapital": duration(dates, [close < equity[0] for close in equity]),
        "belowRunningPeak": duration(dates, below_peak),
    }


def calculate():
    index = verified_json(INDEX, INDEX_SHA)
    windows = []
    for case, periods in index["windows"].items():
        for years, kinds in periods.items():
            if kinds is None:
                continue
            for kind, link in kinds.items():
                replay = verified_json(PROJECT / link["path"], link["sha256"])
                sides = replay["lines"]
                dates = [row["date"] for row in sides["candidate"]]
                if (dates != [row["date"] for row in sides["reference"]]
                        or [dates[0], dates[-1]] != [link["start"], link["end"]]):
                    raise ValueError(f"Paired calendar mismatch for {case} {years} {kind}")
                windows.append({
                    "case": case, "years": int(years), "kind": kind,
                    "start": dates[0], "end": dates[-1], "source": link["path"],
                    **{side: account(sides[side]) for side in ("candidate", "reference")},
                })
    return {"through": index["through"], "sourceIndexSha256": INDEX_SHA, "windows": windows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the archived result")
    args = parser.parse_args()
    payload = (json.dumps(calculate(), indent=2, ensure_ascii=False) + "\n").encode()
    if args.check:
        if OUTPUT.read_bytes() != payload:
            raise SystemExit("Reproduction differs from underwater.json")
        print("All paired duration results match the archived bytes.")
    else:
        OUTPUT.write_bytes(payload)
