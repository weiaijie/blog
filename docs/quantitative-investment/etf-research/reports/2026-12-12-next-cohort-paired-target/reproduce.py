"""Pair full-precision returns by identical trading-day start and maturity in the four ETF comparisons."""
import argparse
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

from build_entry_windows import TARGET, entry_schedule, measure_entry
from etf_expansion_replay import common_sessions, plans_for
from etf_research.data import RawBar

SOURCE = "reports/2026-12-12-next-cohort-dec11/results.json"
WORST = "reports/2026-12-12-next-cohort-worst/index.json"
MARKET = "reports/2026-12-12-next-cohort-open-halts/reproduce.py"
SOURCES = {SOURCE: "8b274818872dabd0437c57a4d80a3ac06fd2e040f624d21169a8c13c6d3bd0e7",
           WORST: "ed5450cce88d1439762349ddcb17e3c1520eb075181083066fab3f944ab7303e",
           MARKET: "ab3adb0df64ba0df88cf0dea8c96974bcf585b4c92e4ea144d483e53fed6e9f9"}
SIDES = ("candidate", "reference")


def require(test, message):
    if not test:
        raise ValueError(message)


def verified(path, expected):
    body = (ROOT / path).read_bytes()
    require(sha256(body).hexdigest() == expected, "Source content changed: " + path)
    return body


def load_inputs(report):
    verified(MARKET, SOURCES[MARKET])
    post_gap, market, config, _ = run_path(str(ROOT / MARKET))["inputs"]()
    through = date.fromisoformat(report["through"])
    require(report["nasdaq"]["fullHistory"] == "blocked" and post_gap[0] == date(2025, 4, 8)
            and post_gap[-1] == through, "Expected separate Nasdaq post-gap history")
    market["windows"]["513100"] = (post_gap[0], through)
    # The December 11 raw prices and opening restrictions were already reviewed in the pinned cohort.
    for code in ("513180", "511130", "518880"):
        evidence = report["candidateEvidence"][code]
        require(market["windows"][code][1] == date.fromisoformat(report["priorThrough"])
                and through not in market["bars"][code] and evidence["openingHaltUntil"] is None
                and evidence["intersectingOfficialRegisterRows"] == 0, "Unexpected extension for " + code)
        market["bars"][code] = {**market["bars"][code], through: RawBar(through, *map(Decimal, evidence["ohlcCny"]))}
        market["windows"][code] = (market["windows"][code][0], through)
    require(Decimal(str(config["targetAnnualizedReturn"])) == TARGET
            and Decimal(config["capitalCny"]) == 100000, "Changed target or capital")
    return config, market


def paired_rows(config, case, market, published):
    weights, capital, plays = plans_for(config, case, market["bars"], market["events"], market["halts"], market["instruments"])
    days = common_sessions(market["calendar"], market["bars"], market["windows"], set().union(*weights.values()))
    require(weights == published["weights"] and len(days) == published["sessionCount"]
            and (str(days[0]), str(days[-1])) == (published["firstSession"], published["through"]), "Different case inputs")
    terms = {1: [], 2: []}
    for sessions, ends in entry_schedule(days):
        outcomes = {}
        for side in SIDES:
            daily, _ = plays[side](sessions)
            outcomes[side] = {r["years"]: r for r in measure_entry(daily, ends, capital)}
        for years in ends:
            a, b = (outcomes[s][years] for s in SIDES)
            require((a["start"], a["end"]) == (b["start"], b["end"]) == (sessions[0], sessions[ends[years]]),
                    "Unpaired schedule")
            row = {"start": str(a["start"]), "end": str(a["end"])}
            for side, value in zip(SIDES, (a, b), strict=True):
                row[side] = dict(pnlCny=str(value["pnl"]), annualized=str(value["annualized_return"]))
            terms[years].append(row)
    return terms


def statistics(rows):
    quadrants = dict(both=0, candidateOnly=0, referenceOnly=0, neither=0)
    outperformance = dict(candidateHigher=0, equal=0, candidateLower=0)
    wins = dict(candidate=0, reference=0)
    for row in rows:
        a_hit, b_hit = (Decimal(row[s]["annualized"]) >= TARGET for s in SIDES)
        cell = ("both" if b_hit else "candidateOnly") if a_hit else ("referenceOnly" if b_hit else "neither")
        quadrants[cell] += 1
        a, b = (Decimal(row[s]["pnlCny"]) for s in SIDES)
        outperformance["candidateHigher" if a > b else "candidateLower" if a < b else "equal"] += 1
        wins["candidate"] += a > 0
        wins["reference"] += b > 0
    require(sum(quadrants.values()) == sum(outperformance.values()) == len(rows), "Unbalanced paired table")
    return dict(windows=len(rows), target=quadrants, endingPnlComparison=outperformance, profitable=wins)


def checked_summary(rows, year, published, link):
    if not rows:
        require(all(published["sides"][s][year]["after"]["count"] == 0 for s in SIDES) and link is None,
                "Missing maturity")
        return dict(status="insufficient_mature_windows", eligibleWindows=0, allStarts=None, nonOverlapping=None)
    stats = statistics(rows)
    starts = [r["start"] for r in rows]
    require(starts == sorted(set(starts)), "Starts are not strictly ascending")
    chosen = []
    for row in rows:
        if not chosen or row["start"] > chosen[-1]["end"]:
            chosen.append(row)
    paired_worst = json.loads(verified(link["worst"]["path"], link["worst"]["sha256"]))
    worst_by_side = {}
    for side, other_hit in (("candidate", "candidateOnly"), ("reference", "referenceOnly")):
        archived = published["sides"][side][year]["after"]
        lowest = min(Decimal(r[side]["pnlCny"]) for r in rows)
        tied = [r for r in rows if Decimal(r[side]["pnlCny"]) == lowest]
        first = tied[0]
        require((len(rows), stats["profitable"][side], stats["target"]["both"] + stats["target"][other_hit])
                == (archived["count"], archived["profitable"], archived["reached"]), "Published marginals differ")
        require((lowest, first["start"], first["end"], len(tied)) == (Decimal(str(archived["worstPnl"])),
                archived["worstStart"], archived["worstEnd"], archived["worstTies"]), "Minimum differs")
        worst_by_side[side] = first
    low = worst_by_side["candidate"]
    require((low["start"], low["end"]) == (paired_worst["start"], paired_worst["end"])
            and all(Decimal(low[s]["pnlCny"]) == Decimal(paired_worst["summary"][s]["pnl"]) for s in SIDES),
            "Worst paired replay does not match full enumeration")
    return dict(status="mature", allStarts=stats, nonOverlapping=dict(**statistics(chosen), intervals=chosen),
                minimumTerminalPnl={s: dict(start=w["start"], end=w["end"], pnlCny=w[s]["pnlCny"])
                                    for s, w in worst_by_side.items()})


def build():
    report = json.loads(verified(SOURCE, SOURCES[SOURCE]))
    index = json.loads(verified(WORST, SOURCES[WORST]))
    require(index["through"] == report["through"] and index["sourceResultsSha256"] == SOURCES[SOURCE], "Cutoff differs")
    config, market = load_inputs(report)
    cases = {c["name"]: c for c in config["comparisons"]}
    rows, summaries = {}, {}
    for pair in report["pairs"]:
        name = pair["name"]
        terms = paired_rows(config, cases[name], market, pair)
        rows[name] = {str(y): r for y, r in terms.items()}
        summaries[name] = {str(y): checked_summary(r, str(y), pair, index["windows"][name][str(y)])
                           for y, r in terms.items()}
    row_file = (json.dumps(rows, separators=(",", ":")) + "\n").encode()
    summary = dict(through=report["through"], inputsAsOf=report["inputsAsOf"], sourceSha256=SOURCES,
                   jointWindowCount=sum(len(r) for terms in rows.values() for r in terms.values()),
                   capitalCny=config["capitalCny"], feeScenario=config["feeScenario"], targetAnnualized=str(TARGET),
                   nonOverlappingRule="earliest_mature_start_then_next_start_strictly_after_previous_end",
                   windowsSha256=sha256(row_file).hexdigest(), comparisons=summaries)
    return {"windows.json": row_file, "summary.json": (json.dumps(summary, indent=2) + "\n").encode()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write both outputs to a new directory")
    args = parser.parse_args()
    files = build()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        for name, body in files.items():
            (args.output / name).write_bytes(body)
    else:
        for name, body in files.items():
            require((HERE / name).read_bytes() == body, "Reproduction differs from " + name)
    print("Verified paired target cells, published marginals, paired worst returns and strict nonoverlapping dates.")