"""Index and independently reconstruct the lowest terminal P&L windows of the second ETF cohort."""
import argparse
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = "reports/2026-12-11-expansion-next-pairs"
COHORT = "reports/2026-12-12-next-cohort-dec11"
RESULTS = COHORT + "/results.json"
RESULTS_SHA = "8b274818872dabd0437c57a4d80a3ac06fd2e040f624d21169a8c13c6d3bd0e7"
LATEST = COHORT + "/replays/index.json"
LATEST_SHA = "49ddcbe90ac8680dcd91fc7f6212d76af1601a39151cbb99fb656dc5defdbc8b"
OLD_MANIFEST = BASE + "/manifest.json"
OLD_MANIFEST_SHA = "3168e697b949ceac5da8debbdee1945f4cca8a4e57db882c70d57825374f2773"
CASES = {"hang_seng_tech": "513180", "long_government": "511130", "gold": "518880", "nasdaq_100": "513100"}
SIDES = ("candidate", "reference")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fixed(path, digest):
    body = (ROOT / path).read_bytes()
    require(hashlib.sha256(body).hexdigest() == digest, f"Source SHA256 differs: {path}")
    return body


def catalog():
    report = json.loads(fixed(RESULTS, RESULTS_SHA))
    latest = json.loads(fixed(LATEST, LATEST_SHA))
    old = json.loads(fixed(OLD_MANIFEST, OLD_MANIFEST_SHA))
    require(report["through"] == latest["through"] == "2026-12-11" and latest["sourceResultsSha256"] == RESULTS_SHA
            and not report["blocked"], "Unexpected study source or cutoff")
    require(set(CASES) == {p["name"] for p in report["pairs"]} and len(report["pairs"]) == len(CASES),
            "Expected exactly the four published candidates")
    require(report["nasdaq"]["fullHistory"] == "blocked" and report["nasdaq"]["postGap"]["firstSession"] == "2025-04-08",
            "Nasdaq must use the separate post-gap interval")
    windows = {}
    for pair in report["pairs"]:
        name = pair["name"]
        windows[name] = {}
        for years in ("1", "2"):
            after = pair["sides"]["candidate"][years]["after"]
            if not after["count"]:
                require((name, years) == ("nasdaq_100", "2") and latest["windows"][name][years] is None,
                        "Unexpected missing mature window")
                windows[name][years] = None
                continue
            start, end = after["worstStart"], after["worstEnd"]
            if name == "nasdaq_100":
                link = latest["windows"][name][years]["latest"]
                require((start, end) == (link["start"], link["end"]), "Nasdaq latest and worst differ")
                path, digest = link["path"], link["sha256"]
            else:
                member = f"worst/{name}-{years}.json"
                path, digest = f"{BASE}/{member}", old[member]
            replay = json.loads(fixed(path, digest))
            require((replay["comparison"], replay["duration"], replay["start"], replay["end"])
                    == (name, int(years), start, end), "Reused replay has a different candidate, term or window")
            dates = [r["date"] for r in replay["lines"]["candidate"]]
            require(dates == sorted(set(dates)) == [r["date"] for r in replay["lines"]["reference"]]
                    and (dates[0], dates[-1]) == (start, end), "Reused replay calendars differ")
            for side in SIDES:
                rows = replay["lines"][side]
                pnl = Decimal(rows[-1]["equity"]) - Decimal(rows[0]["equity"])
                require(Decimal(rows[0]["equity"]) == 100000 and pnl == Decimal(replay["summary"][side]["pnl"]),
                        "Reused closing account does not reconcile")
            require(Decimal(replay["summary"]["candidate"]["pnl"]) == Decimal(str(after["worstPnl"]))
                    and after["worstTies"] == 1, "Wrong worst window or ambiguous tie")
            windows[name][years] = {"worst": dict(path=path, sha256=digest, start=start, end=end)}
    return dict(schemaVersion=1, through=report["through"], sourceResultsSha256=RESULTS_SHA, windows=windows)


def checked_tool(path, digest):
    fixed(path, digest)
    return run_path(str(ROOT / path))


def verify_market(index):
    sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
    from etf_expansion_prices import audit_prices
    from etf_expansion_replay import common_sessions, plans_for, replay_report
    from etf_research.policy_events import instant
    from interactive_backtest import encode

    source = checked_tool(COHORT + "/reproduce.py", "cd5540c4c182e04912c43855c5acaa2320af443798d3b47743b950cb475ab694")
    halt = checked_tool("reports/2026-12-12-next-cohort-open-halts/reproduce.py",
                        "ab3adb0df64ba0df88cf0dea8c96974bcf585b4c92e4ea144d483e53fed6e9f9")
    audit = checked_tool(source["WINDOW"], source["WINDOW_SHA"])["replay"]
    post_gap_days, market, config, _ = halt["inputs"]()
    market["windows"]["513100"] = (post_gap_days[0], post_gap_days[-1])
    report = json.loads(fixed(RESULTS, RESULTS_SHA))
    cutoff = instant(report["inputsAsOf"])
    close = source["verify_close"](ROOT, source["CLOSE"], require_scheduled=True)
    register = source["verify_registration"](ROOT, ROOT / "data/snapshots" / source["REGISTER"], require_scheduled=True)
    notices, v9 = source["notice_inputs"](register, close)
    require(instant(notices["checkedAt"]) == cutoff, "Publication evidence cutoff differs")
    checks = source["read"](source["CLOSE"] / "result.json")["checks"]
    supplement = source["checked"](source["SUPPLEMENT"], source["SUPPLEMENT_SHA"])
    historical = audit_prices()[2]["funds"]
    for code in ("513180", "511130", "518880"):
        bar, proof = source["last_quote"](code, market["bars"][code], checks[code], supplement, cutoff,
                                          historical[code]["liquidity"], market["calendar"])
        stored = report["candidateEvidence"][code]
        require(all(encode(stored[k]) == encode(v) for k, v in proof.items()), "Appending quote differs for " + code)
        require(not source["execution_rule"](code, checks[code], register, notices, v9)
                and stored["openingHaltUntil"] is None, "Opening evidence changed for " + code)
        market["bars"][code] = {**market["bars"][code], source["DAY"]: bar}
        market["windows"][code] = (market["windows"][code][0], source["DAY"])

    outcomes = []
    cases = {c["name"]: c for c in config["comparisons"]}
    for pair in report["pairs"]:
        name = pair["name"]
        weights, capital, plays = plans_for(config, cases[name], market["bars"], market["events"],
                                           market["halts"], market["instruments"])
        require(weights == pair["weights"], "Weights differ for " + name)
        days = common_sessions(market["calendar"], market["bars"], market["windows"], set().union(*weights.values()))
        require(len(days) == pair["sessionCount"] and str(days[0]) == pair["firstSession"]
                and str(days[-1]) == pair["through"], "Candidate history changed for " + name)
        if name == "nasdaq_100":
            require(days == post_gap_days, "Unexpected Nasdaq gap crossing")
        scope = dict(weights=weights, capital=capital, plays=plays)
        rankings = {s: replay_report(days, plays[s], capital, (1, 2)) for s in SIDES}
        for term in ("1", "2"):
            years = int(term)
            for side in SIDES:
                current = json.loads(encode(rankings[side][years]))
                require(current == pair["sides"][side][term]["after"], f"Full horizon re-ranking differs: {name} {term} {side}")
            node = index["windows"][name][term]
            if node is None:
                continue
            link = node["worst"]
            archived = json.loads(fixed(link["path"], link["sha256"]))
            selected = pair["sides"]["candidate"][term]["after"]["worstWindow"]
            times = tuple(d for d in days if link["start"] <= str(d) <= link["end"])
            rebuilt = json.loads(encode(audit(name, years, times, scope, {"candidate": selected}, market)))
            require(rebuilt["lines"] == archived["lines"] and rebuilt["orders"] == archived["orders"],
                    f"Rebuilt daily equity, drawdowns or orders differ: {name} {term}")
            for side in SIDES:
                full = rebuilt["summary"][side]
                require(full["start"] == link["start"] and full["end"] == link["end"]
                        and all(full[k] == v for k, v in archived["summary"][side].items()),
                        "Rebuilt paired summary differs")
            outcomes.append(dict(case=name, years=years, maturePairedStarts=rankings["candidate"][years]["count"],
                                 start=link["start"], end=link["end"], sessions=len(times),
                                 orderCounts={s: len(archived["orders"][s]) for s in SIDES},
                                 pnlCny={s: archived["summary"][s]["pnl"] for s in SIDES}))
    return dict(windows=outcomes, rankedPairedWindows=sum(r["maturePairedStarts"] for r in outcomes),
                verifiedAccountCloses=sum(r["sessions"] * 2 for r in outcomes),
                verifiedOrders=sum(sum(r["orderCounts"].values()) for r in outcomes))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-index", type=Path, help="save the index to a new file")
    parser.add_argument("--verify-market", action="store_true", help="rebuild every maturity and all seven paired paths")
    args = parser.parse_args()
    index = catalog()
    payload = (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode()
    if args.write_index:
        with args.write_index.open("xb") as out:
            out.write(payload)
    else:
        require((HERE / "index.json").read_bytes() == payload, "Archive index differs")
    if args.verify_market:
        print(json.dumps(verify_market(index), separators=(",", ":")))
    else:
        print("Verified seven paired worst-window archives; Nasdaq two-year remains unavailable.")


if __name__ == "__main__":
    main()