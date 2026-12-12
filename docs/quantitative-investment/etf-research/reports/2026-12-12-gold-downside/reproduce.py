"""Attribute the frozen gold allocation against 50/50 on identical RMB trading days."""
import argparse
import csv
import hashlib
import io
import json
import math
import sys
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from statistics import median

REPORT = Path(__file__).resolve().parent
SYMBOLS = ("510300", "511010", "518880")
ZERO = Decimal(0)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def signed_parts(days, rows, orders, bars, events):
    by_day = defaultdict(list)
    for order in orders:
        by_day[order["day"]].append(order)
    ex_dates = defaultdict(list)
    for event in events:
        if event.record_date >= days[0] and event.symbol in SYMBOLS:
            ex_dates[event.ex_date].append(event)
    by_date = {row["date"]: row for row in rows}
    check(list(by_date) == list(days), "Ledger calendar differs")
    result = {}
    for previous, day in zip(days, days[1:]):
        prev, now = by_date[previous], by_date[day]
        parts = {}
        for symbol in SYMBOLS:
            old = prev.get("units_" + symbol, 0)
            change = now.get("units_" + symbol, 0) - old
            bar = bars[symbol][day]
            parts[symbol] = old * (bar.close - bars[symbol][previous].close) + change * (bar.close - bar.open)
        parts["dividend"] = sum((by_date[e.record_date].get("units_" + e.symbol, 0) * e.per_share
                                 for e in ex_dates[day]), ZERO)
        parts["commission"] = -sum((o["fee"] for o in by_day[day]), ZERO)
        parts["slippage"] = -sum((o["filled"] * abs(o["modeled_price"] - o["open"]) for o in by_day[day]), ZERO)
        change = now["equity"] - prev["equity"]
        check(sum(parts.values()) == change, f"Price, dividend and execution do not reconcile {day}")
        result[day] = (change, prev["equity"], parts)
    return result


def asset_returns(days, bars, events):
    distributions = defaultdict(Decimal)
    for event in events:
        if event.symbol in SYMBOLS:
            check(event.announcement_date <= event.ex_date, "Dividend not available on ex date")
            distributions[event.symbol, event.ex_date] += event.per_share
    return {
        day: {s: (bars[s][day].close + distributions[s, day]) / bars[s][prev].close - 1 for s in SYMBOLS}
        for prev, day in zip(days, days[1:])
    }


def summary(rows):
    if not rows:
        return {"days": 0}
    fields = ("stockReturn", "bondReturn", "goldReturn", "candidateReturn", "referenceReturn", "edgeBp")
    return {
        "days": len(rows),
        "goldUp": sum(r["goldReturn"] > 0 for r in rows),
        "goldFlat": sum(r["goldReturn"] == 0 for r in rows),
        "candidateHigher": sum(r["edgeBp"] > 0 for r in rows),
        "sameReturn": sum(r["edgeBp"] == 0 for r in rows),
        "candidateLost": sum(r["candidateReturn"] < 0 for r in rows),
        "referenceLost": sum(r["referenceReturn"] < 0 for r in rows),
        "bothLost": sum(max(r["referenceReturn"], r["candidateReturn"]) < 0 for r in rows),
        "referenceLossAvoided": sum(r["referenceReturn"] < 0 <= r["candidateReturn"] for r in rows),
        "referenceLossReduced": sum(r["referenceReturn"] < r["candidateReturn"] < 0 for r in rows),
        "cnyDailyComparison": {
            "candidateHigher": sum(r["candidatePnl"] > r["referencePnl"] for r in rows),
            "samePnl": sum(r["candidatePnl"] == r["referencePnl"] for r in rows),
            "referenceLossReduced": sum(r["referencePnl"] < r["candidatePnl"] < 0 for r in rows),
            "referenceLossAvoided": sum(r["referencePnl"] < 0 <= r["candidatePnl"] for r in rows),
            "candidateLower": sum(r["candidatePnl"] < r["referencePnl"] for r in rows),
        },
        "mean": {f: sum(r[f] for r in rows) / len(rows) for f in fields},
        "median": {f: median(r[f] for r in rows) for f in fields},
        "edgeAttributionBpSum": {f: sum(r[f] for r in rows) for f in rows[0] if f.startswith("edgePart")},
        "extremeDays": {key: fun(rows, key=lambda r: r["edgeBp"])["date"]
                        for key, fun in [("helpedMost", max), ("hurtMost", min)]},
    }


def build(root, notice_bodies):
    sys.path[:0] = [str(root / "scripts"), str(root / "src")]
    from build_etf_expansion_followup import inputs
    from compare_three_markets import metrics
    from etf_expansion_replay import common_sessions, plans_for
    from etf_research.publication import read, sha
    config_file = root / "config/etf_expansion_comparisons.json"
    released = root / "reports/2026-12-11-expansion-next-pairs"
    approved = released / "comparisons.json"
    hashes = {str(path.relative_to(root)): sha(path) for path in (config_file, approved)}
    check(list(hashes.values()) == ["b94db215076abb0f7c6b797d80a6f66e5733eb7d8a9c24b9719ef7ca50280656",
                                    "952237f7900ba6b9ec8de33cb46cb2c3533a59218a6a0e14d5d5430db311aec1"],
          "Frozen configuration or old comparison changed")
    config, market, cases, _ = inputs(notice_bodies or released / "notice-bodies")
    case = next(row for row in cases if row["name"] == "gold")
    archive = next(row for row in read(approved)["comparisons"] if row["name"] == "gold")
    allocations, capital, plays = plans_for(config, case, market["bars"], market["events"],
                                           market["halts"], market["instruments"])
    days = common_sessions(market["calendar"], market["bars"], market["windows"], SYMBOLS)
    check((str(days[0]), str(days[-1]), len(days), allocations) ==
          (archive["firstSession"], archive["lastSession"], archive["sessionCount"], archive["weights"]),
          "Published gold period differs")
    worst_hashes = ["fcafe8047f79027bcffb791252390778d46eae692b13789c54dc2fe2dfc5cf09",
                    "af68e4d31e08f27c377659a08ec99f73bb1e57ee238e6708cf7832fa572de9eb"]
    for years, digest in enumerate(worst_hashes, 1):
        file = released / "worst" / f"gold-{years}.json"
        check(sha(file) == digest, "Old worst interval changed")
        known = read(file)
        window = [d for d in days if known["start"] <= str(d) <= known["end"]]
        for side, play in plays.items():
            ledger, _ = play(window)
            check([(r["date"], r["equity"]) for r in ledger] ==
                  [(date.fromisoformat(r["date"]), Decimal(str(r["equity"]))) for r in known["lines"][side]],
                  "Archived daily curve mismatch")
    accounts = {}
    tracks = {}
    for side, play in plays.items():
        ledger, orders = play(days)
        tracks[side] = signed_parts(days, ledger, orders, market["bars"], market["events"])
        check(ledger[0]["equity"] == capital, "Starting capital differs")
        accounts[side] = dict(metrics(ledger), lastEquity=ledger[-1]["equity"],
                              filledOrders=sum(o["filled"] > 0 for o in orders))
    raw = asset_returns(days, market["bars"], market["events"])
    tail_cutoff = sorted(r["510300"] for r in raw.values())[math.ceil(len(raw) / 20) - 1]
    rows = []
    for day, returns in raw.items():
        candidate, ref = tracks["candidate"][day], tracks["reference"][day]
        rc, rr = candidate[0] / candidate[1], ref[0] / ref[1]
        edge = (rc - rr) * 10000
        row = dict(date=str(day), stockReturn=returns["510300"], bondReturn=returns["511010"],
                   goldReturn=returns["518880"], jointDown=all(returns[s] < 0 for s in SYMBOLS[:2]),
                   stockBottom5=returns["510300"] <= tail_cutoff,
                   candidatePnl=candidate[0], referencePnl=ref[0],
                   candidatePriorEquity=candidate[1], referencePriorEquity=ref[1],
                   candidateReturn=rc, referenceReturn=rr, edgeBp=edge)
        parts = {"edgePart_" + k: (value / candidate[1] - ref[2][k] / ref[1]) * 10000
                 for k, value in candidate[2].items()}
        check(abs(sum(parts.values()) - edge) < Decimal("1e-20"), f"Normalized return mismatch {day}")
        rows.append(dict(row, **parts))
    cases = {"all": rows, "jointDown": [r for r in rows if r["jointDown"]],
             "stockBottom5": [r for r in rows if r["stockBottom5"]]}
    cases["jointDownAndStockBottom5"] = [r for r in cases["jointDown"] if r["stockBottom5"]]
    results = dict(schema=1, researchOnly=True, through=str(days[-1]), firstClose=str(days[0]),
                   sourceHashes=hashes, allocations=allocations, capitalCny=capital, fee=config["feeScenario"],
                   stockBottom5FullSampleInclusive=tail_cutoff, accounts=accounts,
                   groups={k: summary(v) for k, v in cases.items()},
                   jointDownByYear={year: summary([r for r in cases["jointDown"] if r["date"].startswith(year)])
                                    for year in sorted({r["date"][:4] for r in rows})},
                   pairedMaturityCounts={side: {
                       years: {k: v[k] for k in ("count", "worstPnl", "maximumDrawdown", "worstStart", "worstEnd")}
                       for years, v in periods.items()} for side, periods in archive["periods"].items()})
    return results, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=REPORT.parents[1])
    parser.add_argument("--notice-bodies", type=Path)
    parser.add_argument("--output", type=Path, default=REPORT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results, rows = build(args.project.resolve(), args.notice_bodies)
    contents = io.StringIO(newline="")
    writer = csv.DictWriter(contents, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    daily = contents.getvalue().encode()
    results["dailySha256"] = hashlib.sha256(daily).hexdigest()
    summary_bytes = (json.dumps(results, default=str, ensure_ascii=False, indent=2) + "\n").encode()
    for name, data in (("daily.csv", daily), ("results.json", summary_bytes)):
        path = args.output / name
        if args.check:
            check(path.read_bytes() == data, "Output differs: " + name)
        else:
            with path.open("xb") as output:
                output.write(data)
    print(f"Verified {len(rows)} daily returns for both accounts and both published worst windows.")


if __name__ == "__main__":
    main()
