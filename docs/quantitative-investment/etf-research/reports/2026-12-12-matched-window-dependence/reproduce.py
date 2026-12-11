"""Reproduce paired outcomes and quantify date overlap on the frozen windows."""
import argparse
import json
import os
import runpy
import sys
from collections import Counter
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from statistics import median

REPORT = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("ETF_EXPANSION_PROJECT_ROOT", REPORT.parents[1])).resolve()
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
from build_entry_windows import TARGET, entry_schedule, measure_outcome, summarize
from compare_three_markets import metrics
from etf_expansion_replay import plans_for
from etf_research.accounting import InstrumentRules
from etf_research.publication import read, sha

COMMON = ROOT / "reports/2026-12-11-expansion-pair-scope"
NASDAQ_MANIFESTS = {
    "pre": "289a7e45ed2b499cbfda56af575e40ed3a9b373696447b6b0e4643ee1cf56695",
    "post": "0475a40d7f5cca1003102f463af76c80fa1c624339041caf93765b6327f44422",
}


def evaluate(days, plays, capital, keys):
    offsets = {day: i for i, day in enumerate(days)}
    if keys != sorted(set(keys)):
        raise ValueError("Repeated or out-of-order pair window keys")
    comparison = []
    for start, end, year in keys:
        period = days[offsets[start]:offsets[end] + 1]
        pair = {}
        for side, play in plays.items():
            ledger, _ = play(period)
            assert ledger[0]["equity"] == ledger[0]["available_cash"] == capital
            assert ledger[0]["date"] == start and ledger[-1]["date"] == end
            pair[side] = dict(measure_outcome(start, end, year, ledger[-1]["equity"], capital), **metrics(ledger))
        comparison.append(pair)
    return comparison


def stats(pairs):
    differences = [r["candidate"]["pnl"] - r["reference"]["pnl"] for r in pairs]
    wins = [r for r, difference in zip(pairs, differences, strict=True) if difference > 0]
    joint = sum(r["candidate"]["max_drawdown"] >= r["reference"]["max_drawdown"] for r in wins)
    counts = Counter((r["candidate"]["annualized_return"] >= TARGET,
                      r["reference"]["annualized_return"] >= TARGET) for r in pairs)

    def point(i):
        c, b = (pairs[i][side] for side in ("candidate", "reference"))
        return dict(start=c["start"], end=c["end"], difference=round(differences[i], 2),
                    candidatePnl=round(c["pnl"], 2), referencePnl=round(b["pnl"], 2),
                    candidateDrawdownPct=round(c["max_drawdown"] * 100, 4),
                    referenceDrawdownPct=round(b["max_drawdown"] * 100, 4))
    return dict(count=len(pairs), wins=len(wins), losses=sum(x < 0 for x in differences),
                ties=differences.count(D(0)), medianPnlDifferenceCny=round(median(differences), 2),
                candidateOnlyHits=counts[True, False], referenceOnlyHits=counts[False, True],
                bothHit=counts[True, True], neitherHit=counts[False, False],
                candidatePnlHigherAndDrawdownNoDeeper=joint,
                candidatePnlHigherAndDrawdownDeeper=len(wins) - joint,
                worstRelative=point(min(range(len(pairs)), key=differences.__getitem__)),
                bestRelative=point(max(range(len(pairs)), key=differences.__getitem__)))


def result(pairs, recorded):
    for side, expected in recorded.items():
        measured = [pair[side] for pair in pairs]
        got = summarize(measured)
        assert {k: expected[k] for k in got} == got
        assert D(expected["maximumDrawdown"]) == min(r["max_drawdown"] for r in measured)
    main = stats(pairs)
    if len(pairs) > 1:
        split = (len(pairs) + 1) // 2
        main.update(firstHalf=stats(pairs[:split]), secondHalf=stats(pairs[split:]))
    selected = []
    keys = [(r["candidate"]["start"], r["candidate"]["end"]) for r in pairs]
    # The earliest-finish greedy selection maximizes the disjoint count for intervals.
    for entry in sorted(keys, key=lambda row: (row[1], row[0])):
        if not selected or entry[0] > selected[-1][1]:
            selected.append(entry)
    main.update(strictlyDisjointMaximumCount=len(selected), firstEndingGreedy=selected,
                latestStart=max(start for start, _ in keys), earliestEnd=min(end for _, end in keys))
    return main


def common(name):
    source = COMMON / "comparisons.json"
    assert sha(source) == "80cf303eb97a9c5f94e68d6e5cdeb2f900bc3015fefe7aa73619049a9e462e9a"
    doc = read(source)
    src = runpy.run_path(str(COMMON / "reproduce.py"))
    scopes, _ = src["scope_rows"](*src["setup"]())
    items = {}
    for year, recorded in doc["cohorts"].items():
        years = int(year)
        cohort = recorded["comparisons"][name]
        spec = scopes[name]
        keys = [(date.fromisoformat(a), date.fromisoformat(b), years) for a, b in recorded["keys"]]
        eligible = [s["schedule"][years] for s in scopes.values() if s["schedule"][years]]
        assert len(eligible) == recorded["comparisonCount"]
        assert {(a, b) for a, b, _ in keys} == set.intersection(*eligible)
        pairs = evaluate(spec["days"], spec["plays"], spec["capital"], keys)
        measured = result(pairs, {side: cohort[side] for side in spec["plays"]})
        assert (measured["wins"], measured["losses"], measured["ties"]) == (
            cohort["candidateWins"], cohort["candidateLoses"], cohort["ties"])
        measured["cohortPairCount"] = recorded["comparisonCount"]
        items[year] = measured
    return dict(kind="published_common_windows", case=name, scopeSha256=sha(source), years=items)


def nasdaq(end):
    if end == "post":
        import build_etf_nasdaq_scope as builder
    else:
        import build_etf_nasdaq_pre_gap as builder
    if sha(builder.REPORT / "PROTOCOL.md") != builder.PROTOCOL_SHA:
        raise ValueError("Wrong frozen Nasdaq protocol")
    (base, _, original, base_halts), _, _ = builder.admitted()
    calendar = tuple(base.sessions)
    if end == "post":
        scoped, price, _ = builder.scoped_prices(calendar)
        notice = builder.scoped_notices()
    else:
        scoped, price, _ = builder.verified_prices()
        proof = builder.REPORT / "event-proof.json"
        assert sha(proof) == builder.EVENT_PROOF_SHA
        notice = read(proof)
    scope, dividends, halts = builder.candidate_inputs(price, notice, frozenset(calendar))
    config = read(builder.CONFIG)
    case = next(c for c in config["comparisons"] if c["name"] == "nasdaq_100")
    bars = {**original, builder.CODE: scoped}
    instruments = {code: InstrumentRules(100, D(".001"), False) for code in (builder.CODE, "513500", "511010")}
    _, capital, plays = plans_for(config, case, bars, [*base.dividends, *dividends], set(base_halts) | halts, instruments)
    days = tuple(sorted(scoped))
    assert (days[0], days[-1]) == scope
    source = builder.REPORT / "release/comparison.json"
    release = read(source)
    manifest = source.parent / "manifest.json"
    assert sha(manifest) == NASDAQ_MANIFESTS[end]
    assert sha(source) == read(manifest)["comparison.json"]
    assert builder.GAP not in days
    items = {}
    for year in (1, 2):
        keys = [(timeline[0], timeline[ends[year]], year) for timeline, ends in entry_schedule(days) if year in ends]
        expected = {side: p[str(year)] for side, p in release["comparison"]["periods"].items()}
        assert all(len(keys) == item["count"] for item in expected.values())
        if keys:
            pairs = evaluate(days, plays, capital, keys)
            items[str(year)] = result(pairs, expected)
        else:
            items[str(year)] = dict(count=0)
    return dict(kind="nasdaq_gap_" + end, sourceSha256=sha(source), globalHistory="blocked", years=items)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--scope", choices=("common", "pre", "post"))
    args = parser.parse_args()
    modes = (args.scope,) if args.scope else ("common", "pre", "post")
    output = dict(schemaVersion=1, results={
        mode: common("sse_dividend") if mode == "common" else nasdaq(mode) for mode in modes
    })
    actual = json.loads(json.dumps(output, default=str))
    if args.check:
        expected = read(REPORT / "results.json")
        selected = {mode: expected["results"][mode] for mode in modes}
        if actual != dict(schemaVersion=expected["schemaVersion"], results=selected):
            raise ValueError("Published paired results differ from the frozen replays")
        print("PASS: " + ", ".join(modes))
    else:
        sys.stdout.buffer.write((json.dumps(actual, ensure_ascii=False, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
