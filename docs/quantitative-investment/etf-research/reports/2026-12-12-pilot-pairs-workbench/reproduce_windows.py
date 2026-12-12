"""Replay the newest and the worst mature first-cohort windows on the December 11 data."""
import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parents[1]
RESULTS = ROOT / "reports/2026-12-12-pilot-dec11-pairs/results.json"
RESULTS_SHA = "3174f47f178492a4d0f23f7fda0930a22385c8303d3e9a3a9a04a37c5d234810"
INITIAL = ROOT / "reports/2026-12-11-expansion-first-pairs"
ARCHIVE_FOLDER = "reports/2026-12-12-pilot-pairs-workbench/replays"
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

from etf_expansion_replay import common_sessions, paired_worst, plans_for
from etf_research.publication import read, sha
from interactive_backtest import encode


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_tool(path, digest):
    require(sha(path) == digest, "Reviewed research code differs: " + path.name)
    return runpy.run_path(str(path))


def load_market(source, published):
    config, cases, market, _ = source["prior_inputs"](source["DEFAULT_CAPTURES"])
    register_dir = ROOT / "data/snapshots" / source["REGISTER"]
    close = source["verify_close"](ROOT, source["CLOSE"], require_scheduled=True)
    register = source["verify_registration"](ROOT, register_dir, require_scheduled=True)
    require(close["receiptManifestSha256"] == published["sourceSha256"]["scheduledClose"]
            and register["receiptManifestSha256"] == published["sourceSha256"]["scheduledRegistration"],
            "Wrong close or registration receipt")
    day = source["DAY"]
    close_funds = read(source["CLOSE"] / "result.json")["checks"]
    supplement = source["verified_object"](source["SUPPLEMENT"], source["SUPPLEMENT_SHA"])
    (base, _, anchors, halts), _, _ = source["admitted"](register_dir)
    require(base.sessions[:-1] == market["calendar"] and base.sessions[-1] == day, "Calendar mismatch")
    baseline_codes = {"510300", "511010"}
    require([e for e in base.dividends if e.symbol in baseline_codes] ==
            [e for e in market["events"] if e.symbol in baseline_codes], "Anchor dividend mismatch")
    require(all((day, code) not in halts for code in baseline_codes), "New anchor halt")
    for code in baseline_codes:
        require({d: v for d, v in anchors[code].items() if d < day} == market["bars"][code],
                "Previously accepted anchor prices changed")
        market["bars"][code] = anchors[code]
    for code in source["PILOT"]:
        bar, proof = source["candidate_day"](code, market["bars"][code], close_funds[code], register, supplement)
        require(json.loads(encode(proof)) == published["candidateEvidence"][code], "Candidate gate differs")
        market["bars"][code] = {**market["bars"][code], day: bar}
    for code in baseline_codes.union(source["PILOT"]):
        market["windows"][code] = (market["windows"][code][0], day)
    market["calendar"] = base.sessions
    return config, cases, market


def build():
    require(sha(RESULTS) == RESULTS_SHA, "December 11 results differ")
    published = read(RESULTS)
    source = checked_tool(RESULTS.with_name("reproduce.py"),
                          "eb206abaaa6c8f0052f2853069d7ebb4612baef8c12b8e6120fdf53264fcab19")
    audit = checked_tool(ROOT / "reports/2026-12-11-expansion-drawdown-replays/reproduce.py",
                         "1c765efa7332df33d0f19bf38be953f2c75d2b97ef3979e10b3b71e8c1579c17")
    config, cases, market = load_market(source, published)
    old_manifest = read(INITIAL / "manifest.json")
    require(sha(INITIAL / "manifest.json") == "abfb9a2272936129c148f94dd857c8fb52f8e747e7780ad6fcbbe5add9fbe507",
            "Old paired data manifest differs")
    outputs, windows = {}, {}
    summaries = {pair["name"]: pair for pair in published["pairs"]}
    require(set(summaries) == {case["name"] for case in cases} and not published["blocked"],
            "The full first cohort must be eligible")
    for case in cases:
        name = case["name"]
        pair = summaries[name]
        weights, capital, plays = plans_for(config, case, market["bars"], market["events"],
                                           market["halts"], market["instruments"])
        require(weights == pair["weights"], "Recorded weights differ")
        days = common_sessions(market["calendar"], market["bars"], market["windows"], set().union(*weights.values()))
        scope = {"weights": weights, "capital": capital, "plays": plays}
        after = {side: {year: item["after"] for year, item in periods.items()}
                 for side, periods in pair["sides"].items()}
        reviewed = {"name": name, "weights": weights, "periods": after}
        windows[name] = {}
        for year in config["entryHorizonsYears"]:
            key = str(year)
            added = {side: pair["sides"][side][key]["newWindows"] for side in weights}
            if not after["candidate"][key]["count"]:
                require(not after["reference"][key]["count"] and not any(added.values()), "Unpaired maturity")
                windows[name][key] = None
                continue
            require(all(len(entries) == 1 for entries in added.values()), "Expected one newly mature start")
            outcomes = {side: entries[0]["outcome"] for side, entries in added.items()}
            start, = {date.fromisoformat(row["start"]) for row in outcomes.values()}
            end, = {date.fromisoformat(row["end"]) for row in outcomes.values()}
            timeline = tuple(day for day in days if start <= day <= end)
            require(end == source["DAY"] and (timeline[0], timeline[-1]) == (start, end),
                    "New endpoint differs from the report date")
            latest = audit["replay"](name, year, timeline, scope, outcomes, market)
            fields = ("comparison", "duration", "start", "end", "lines", "orders", "summary")
            latest = {field: latest[field] for field in fields}
            for side in weights:
                stored = added[side][0]["account"]
                end_orders = [o for o in latest["orders"][side] if o["day"] == end]
                require(len(timeline) == stored["checkedDays"] and json.loads(encode(end_orders)) == stored["ordersOnMaturity"],
                        "Maturity-day orders or session count differ")
            filename = f"{name}-{year}.json"
            encoded = encode(latest) + b"\n"
            outputs[filename] = encoded
            old = INITIAL / "worst" / filename
            rebuilt = paired_worst(config, case, reviewed, year, **market)
            require(sha(old) == old_manifest["worst/" + filename] and encode(rebuilt) + b"\n" == old.read_bytes(),
                    "Old worst file is not the latest cohort's worst period")
            windows[name][key] = {
                "latest": dict(path=ARCHIVE_FOLDER + "/" + filename, sha256=sha256(encoded).hexdigest(),
                               start=str(start), end=str(end)),
                "worst": dict(path=old.relative_to(ROOT).as_posix(), sha256=sha(old),
                              start=str(rebuilt["start"]), end=str(rebuilt["end"])),
            }
    index = {"schemaVersion": 1, "through": published["through"], "sourceResultsSha256": RESULTS_SHA, "windows": windows}
    outputs["index.json"] = (json.dumps(index, indent=2, ensure_ascii=False) + "\n").encode()
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=REPORT / "replays")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    outputs = build()
    if args.check:
        require({p.name for p in args.output.iterdir()} == outputs.keys(), "Unexpected replay file set")
        for filename, payload in outputs.items():
            require((args.output / filename).read_bytes() == payload, "Replay bytes differ: " + filename)
    else:
        args.output.mkdir(parents=True, exist_ok=False)
        for filename, payload in outputs.items():
            with (args.output / filename).open("xb") as stream:
                stream.write(payload)
    print(f"Verified {len(outputs) - 1} newly mature paired paths and their seven latest-cohort worst-window archives.")


if __name__ == "__main__":
    main()
