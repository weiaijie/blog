"""Verify the return/risk cross-tables against independently archived window results."""
from bisect import bisect_right
import csv
from datetime import date
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
SIDES = ("candidate", "reference")
TARGET, LIMIT, CAPITAL = D(".04"), D(".15"), D("100000")
PRIOR_RETURNS = "fc2dd0c40941ff875fbe420dbc540bfadae54f8bf475b13200376e20ac65e3b5"
PRIOR_RISK = "5f5a3e34bc0f9cfcf310cda8fa4e934114311a764977690def9940bd944dc016"


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def verified(path, digest):
    body = path.read_bytes()
    check(sha256(body).hexdigest() == digest, f"Archive content changed: {path.name}")
    return body


def previous_paths():
    data = verified(HERE.parent / "2026-12-12-expansion-recovery-windows/windows.csv", PRIOR_RISK)
    rows = list(csv.DictReader(StringIO(data.decode("utf-8"))))
    indexed = {(r["comparison"], r["years"], r["start"], r["end"]): r for r in rows}
    check(len(indexed) == len(rows) == 2608, "Duplicate or missing earlier recovery windows")
    return indexed


def match_risk(path, old, side):
    dd = D(path["max_drawdown"])
    prior = lambda field: old[side + "_" + field]
    check(format(dd * 100, ".4f") == prior("maxDrawdown"), "Archived drawdown differs")
    state = "no_drawdown" if dd == 0 else ("unrecovered" if path["recovery"] is None else "recovered")
    check(state == prior("state"), "Archived recovery state differs")
    for key, old_key in (("peak", "peak"), ("trough", "trough"), ("recovery", "recovery"),
                         ("peak_to_recovery_sessions", "peakToRecoverySessions"),
                         ("trough_to_recovery_sessions", "troughToRecoverySessions"),
                         ("observed_since_trough_sessions", "observedSinceTroughSessions")):
        value = path[key]
        check(("" if value is None else str(value)) == prior(old_key), f"Different prior {old_key}")


def check_table(rows, table):
    check(len(rows) == table["windows"], "Incorrect denominator")
    groups = {}
    for side in SIDES:
        hits, alerts, recoveries = set(), set(), set()
        for i, row in enumerate(rows):
            path = row[side]
            days = (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days
            required = CAPITAL * ((1 + TARGET) ** (D(days) / D("365.25")) - 1)
            hit = D(path["pnlCny"]) >= required
            check(hit == (D(path["annualized"]) >= TARGET), "Net annualization disagrees with terminal cash threshold")
            if hit:
                hits.add(i)
            if -D(path["max_drawdown"]) > LIMIT:
                alerts.add(i)
            if path["recovery"] is not None:
                recoveries.add(i)
        both = hits & alerts
        stats = dict(reached=hits, breached=alerts, deepestDrawdownRecovered=recoveries,
                     reachedAndBreached=both, reachedAndBreachedRecovered=both & recoveries,
                     reachedAndBreachedUnrecovered=both - recoveries)
        check({k: len(v) for k, v in stats.items()} == table["sides"][side], f"Different {side} risk counts")
        groups[side] = stats
    for name in ("reached", "breached", "reachedAndBreached", "reachedAndBreachedUnrecovered"):
        a, b = (groups[side][name] for side in SIDES)
        cells = dict(both=len(a & b), candidateOnly=len(a - b), referenceOnly=len(b - a), neither=len(rows) - len(a | b))
        check(cells == table["crossSide"][name], f"Paired table differs: {name}")


def main():
    summary = json.loads((HERE / "summary.json").read_bytes())
    windows = json.loads(verified(HERE / "windows.json", summary["windowsSha256"]))
    history = json.loads(verified(HERE.parent / "2026-12-12-next-cohort-paired-target/windows.json", PRIOR_RETURNS))
    old_risk = previous_paths()
    check(set(windows) == set(history) == set(summary["comparisons"]), "Comparison set changed")
    check((D(summary["capitalCny"]), D(summary["targetAnnualized"]), D(summary["holdingPeriodDrawdownThreshold"]))
          == (CAPITAL, TARGET, LIMIT), "Unexpected capital or thresholds")
    window_count = common = strict_count = 0
    for case, terms in history.items():
        check(set(terms) == set(windows[case]) == set(summary["comparisons"][case]) == {"1", "2"}, "Term set changed")
        for year, original in terms.items():
            rows = windows[case][year]
            result = summary["comparisons"][case][year]
            check(len(rows) == len(original) == result["eligibleWindows"], "Window population differs")
            if not rows:
                check((case, year) == ("nasdaq_100", "2") and result["status"] == "insufficient_mature_windows"
                      and result["allStarts"] is None and result["nonOverlapping"] is None, "Unknown horizon lost")
                continue
            starts = [r["start"] for r in rows]
            check(starts == sorted(set(starts)), "Unordered or duplicate starts")
            for row, prior_row in zip(rows, original, strict=True):
                check((row["start"], row["end"]) == (prior_row["start"], prior_row["end"]), "Maturity differs")
                prior_risk = old_risk.get((case, year, row["start"], row["end"]))
                for side in SIDES:
                    path = row[side]
                    check(all(path[k] == v for k, v in prior_row[side].items()), "Prior account outcome differs")
                    if prior_risk is not None:
                        match_risk(path, prior_risk, side)
                common += prior_risk is not None
            check_table(rows, result["allStarts"])
            keep, i = [], 0
            while i < len(rows):
                keep.append(rows[i])
                i = bisect_right(starts, rows[i]["end"])
            strict = result["nonOverlapping"]
            check(strict["intervals"] == [{k: r[k] for k in ("start", "end")} for r in keep], "Strict dates differ")
            for side in SIDES:
                ordered = sorted(keep, key=lambda r: (D(r[side]["max_drawdown"]), r["start"]))
                expected = [dict(start=r["start"], end=r["end"], max_drawdown=r[side]["max_drawdown"]) for r in ordered]
                check(expected == strict["byDeepestDrawdown"][side], "Strict drawdown ranking differs")
            check_table(keep, strict)
            window_count += len(rows)
            strict_count += len(keep)
    check(window_count == summary["jointWindowCount"] == 2213 and common == 1191 and strict_count == 10,
          "Unexpected historical or strict sample count")
    tech = summary["comparisons"]["hang_seng_tech"]["2"]["allStarts"]
    only = tech["crossSide"]["reachedAndBreachedUnrecovered"]["candidateOnly"]
    check((tech["windows"], only) == (243, 125), "Two-year Hang Seng Tech cross-check differs")
    print(json.dumps(dict(pairedWindows=window_count, previousRiskPairs=common, strictIntervals=strict_count,
                          hangSengTechTwoYearCandidateOnly=only), sort_keys=True))


if __name__ == "__main__":
    main()
