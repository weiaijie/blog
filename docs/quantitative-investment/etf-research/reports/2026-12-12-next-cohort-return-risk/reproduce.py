"""Replay portfolio returns and drawdowns over the previously paired ETF entry dates."""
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
from compare_three_markets import metrics
from etf_expansion_replay import common_sessions, plans_for

PAIRED = "reports/2026-12-12-next-cohort-paired-target/"
SOURCES = {
    PAIRED + "reproduce.py": "51f2d02f052241871eb092e3a25e7f98754c68b80da05c6b95bf66717788bbfa",
    PAIRED + "windows.json": "fc2dd0c40941ff875fbe420dbc540bfadae54f8bf475b13200376e20ac65e3b5",
    PAIRED + "summary.json": "8c5bbc352b05d69ef4270b6917901cbb565a2bd135431d7f572a66293efe5fe2",
    "config/research.json": "6d53fe70951d0bd0418c358124d732714540e6d1605d12ea0c26d2236e5b76fc",
    "scripts/compare_three_markets.py": "f012b7f3c17b21c28b34eb9b384fbcf4f4d15290e9a38857c9c5eb60af2dcba6",
}
SIDES = ("candidate", "reference")
RISK_FIELDS = ("max_drawdown", "peak", "trough", "recovery", "trough_to_recovery_sessions",
               "peak_to_recovery_sessions", "observed_since_trough_sessions", "ending_drawdown")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked(path, expected):
    body = (ROOT / path).read_bytes()
    require(sha256(body).hexdigest() == expected, "Pinned input differs: " + path)
    return body


def json_scalar(value):
    return str(value) if isinstance(value, (date, Decimal)) else value


def replay(case, market, config, old_case, published):
    weights, capital, plays = plans_for(config, case, market["bars"], market["events"], market["halts"],
                                       market["instruments"])
    days = common_sessions(market["calendar"], market["bars"], market["windows"], set().union(*weights.values()))
    require(weights == published["weights"] and len(days) == published["sessionCount"]
            and (str(days[0]), str(days[-1])) == (published["firstSession"], published["through"]),
            "The published paired execution inputs differ")
    years = {"1": [], "2": []}
    for sessions, ends in entry_schedule(days):
        paired = {y: {"start": str(sessions[0]), "end": str(sessions[i])} for y, i in ends.items()}
        for side in SIDES:
            ledger, _ = plays[side](sessions)
            for result in measure_entry(ledger, ends, capital):
                y = result["years"]
                row = paired[y]
                expected = old_case[str(y)][len(years[str(y)])]
                require((row["start"], row["end"]) == (expected["start"], expected["end"]),
                        "Pair dates differ from the archived full enumeration")
                risk = metrics(ledger[:ends[y] + 1])
                gain = dict(pnlCny=str(result["pnl"]), annualized=str(result["annualized_return"]))
                require(gain == expected[side] and risk["annualized_return"] == result["annualized_return"],
                        "Pair return differs from original archived return")
                row[side] = {**gain, **{key: json_scalar(risk[key]) for key in RISK_FIELDS}}
        for y, row in paired.items():
            years[str(y)].append(row)
    require(all(len(rows) == len(old_case[y]) for y, rows in years.items()), "Incomplete paired schedule")
    return years


def side_flags(side, limit):
    reached = Decimal(side["annualized"]) >= TARGET
    breached = Decimal(side["max_drawdown"]) < -limit
    recovered = side["recovery"] is not None
    return dict(reached=reached, breached=breached, deepestDrawdownRecovered=recovered,
                reachedAndBreached=reached and breached,
                reachedAndBreachedRecovered=reached and breached and recovered,
                reachedAndBreachedUnrecovered=reached and breached and not recovered)


def statistics(rows, limit):
    flags = {s: [side_flags(r[s], limit) for r in rows] for s in SIDES}
    totals = {s: {k: sum(obs[k] for obs in group) for k in group[0]} for s, group in flags.items()}
    cross = {}
    for key in ("reached", "breached", "reachedAndBreached", "reachedAndBreachedUnrecovered"):
        a = [obs[key] for obs in flags["candidate"]]
        b = [obs[key] for obs in flags["reference"]]
        cross[key] = dict(both=sum(x and y for x, y in zip(a, b)),
                          candidateOnly=sum(x and not y for x, y in zip(a, b)),
                          referenceOnly=sum(y and not x for x, y in zip(a, b)),
                          neither=sum(not x and not y for x, y in zip(a, b)))
        require(sum(cross[key].values()) == len(rows), "Incomplete cross-tabulation")
    return dict(windows=len(rows), sides=totals, crossSide=cross)


def summarize(rows, previous, worst_link, limit, published, year):
    if not rows:
        require(previous["allStarts"] is None and worst_link is None, "Unexpected missing horizon")
        return dict(status="insufficient_mature_windows", eligibleWindows=0, allStarts=None, nonOverlapping=None)
    worst = json.loads(checked(worst_link["worst"]["path"], worst_link["worst"]["sha256"]))
    wanted = min(rows, key=lambda r: Decimal(r["candidate"]["pnlCny"]))
    require((wanted["start"], wanted["end"]) == (worst["start"], worst["end"]), "Archived worst window differs")
    for side in SIDES:
        archived = worst["summary"][side]
        require(all(wanted[side][key] == archived[key] for key in RISK_FIELDS)
                and Decimal(wanted[side]["pnlCny"]) == Decimal(archived["pnl"]), "Worst drawdown path differs")
        deepest = min(rows, key=lambda r: Decimal(r[side]["max_drawdown"]))
        prior = published["sides"][side][year]["after"]
        old = prior["drawdownWindow"]
        require((deepest["start"], deepest["end"], deepest[side]["max_drawdown"])
                == (old["start"], old["end"], prior["maximumDrawdown"])
                and all(deepest[side][key] == old[key] for key in RISK_FIELDS),
                "Deepest-drawdown window differs from the independent published comparison")
    selected = []
    for row in rows:
        if not selected or row["start"] > selected[-1]["end"]:
            selected.append(row)
    dates = [{"start": row["start"], "end": row["end"]} for row in selected]
    require(dates == [{k: row[k] for k in ("start", "end")} for row in previous["nonOverlapping"]["intervals"]],
            "Strict non-overlapping dates differ from the archived study")
    summaries = {}
    for kind, subset in (("allStarts", rows), ("nonOverlapping", selected)):
        summaries[kind] = stats = statistics(subset, limit)
        require(stats["crossSide"]["reached"] == previous[kind]["target"], "Old target quadrants differ")
    strict = summaries["nonOverlapping"]
    strict["intervals"] = dates
    strict["byDeepestDrawdown"] = {
        s: [{"start": r["start"], "end": r["end"], "max_drawdown": r[s]["max_drawdown"]}
            for r in sorted(selected, key=lambda r: (Decimal(r[s]["max_drawdown"]), r["start"]))] for s in SIDES}
    return dict(status="mature", eligibleWindows=len(rows), **summaries)


def build():
    inputs = {path: checked(path, digest) for path, digest in SOURCES.items()}
    paired = run_path(str(ROOT / (PAIRED + "reproduce.py")))
    report, index = (json.loads(checked(paired[key], paired["SOURCES"][paired[key]])) for key in ("SOURCE", "WORST"))
    prior = json.loads(inputs[PAIRED + "windows.json"])
    prior_summary = json.loads(inputs[PAIRED + "summary.json"])
    limit = Decimal(str(json.loads(inputs["config/research.json"])["risk"]["drawdown_warning"]))
    require(limit == Decimal(".15") and TARGET == Decimal(".04"), "Descriptive thresholds changed")
    config, market = paired["load_inputs"](report)
    cases = {c["name"]: c for c in config["comparisons"]}
    windows, comparisons = {}, {}
    for published in report["pairs"]:
        name = published["name"]
        terms = replay(cases[name], market, config, prior[name], published)
        windows[name] = terms
        comparisons[name] = {
            y: summarize(rows, prior_summary["comparisons"][name][y], index["windows"][name][y], limit, published, y)
            for y, rows in terms.items()}
    count = sum(len(rows) for terms in windows.values() for rows in terms.values())
    require(count == prior_summary["jointWindowCount"] == 2213, "Paired population differs")
    window_bytes = (json.dumps(windows, separators=(",", ":")) + "\n").encode()
    summary = dict(schemaVersion=1, through=report["through"], inputsAsOf=report["inputsAsOf"], capitalCny=config["capitalCny"],
                   feeScenario=config["feeScenario"], jointWindowCount=count, targetAnnualized=str(TARGET),
                   holdingPeriodDrawdownThreshold=str(limit), thresholdScope="retrospective_strictly_beyond_holding_period",
                   nonOverlappingRule=prior_summary["nonOverlappingRule"], sourcesSha256=SOURCES,
                   windowsSha256=sha256(window_bytes).hexdigest(), comparisons=comparisons)
    return {"windows.json": window_bytes, "summary.json": (json.dumps(summary, indent=2) + "\n").encode()}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, help="store generated files in a new directory")
    args = cli.parse_args()
    files = build()
    if args.output:
        args.output.mkdir(exist_ok=False, parents=True)
        for name, content in files.items():
            (args.output / name).write_bytes(content)
    else:
        for name, content in files.items():
            require((HERE / name).read_bytes() == content, "Reproduction differs from " + name)
    print("Verified 2,213 paired windows, seven worst paired paths and all strict non-overlapping samples.")
