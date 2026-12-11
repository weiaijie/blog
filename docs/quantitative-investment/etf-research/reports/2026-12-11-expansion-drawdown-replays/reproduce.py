"""Reproduce both sides of the sealed common-cohort deepest drawdown windows."""

import argparse
from datetime import date
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path

REPORT = Path(__file__).resolve().parent
PAIR_SCOPE = REPORT.parent / "2026-12-11-expansion-pair-scope"
SIDES = ("candidate", "reference")

spec = spec_from_file_location("expansion_pair_scope", PAIR_SCOPE / "reproduce.py")
scope_report = module_from_spec(spec)
spec.loader.exec_module(scope_report)

from build_entry_windows import measure_outcome
from compare_three_markets import metrics
from etf_research.publication import read, sha
from interactive_backtest import encode


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_drawdown(lines, summary):
    trough = min(range(len(lines)), key=lambda i: lines[i]["drawdown"])
    high_equity = max(row["equity"] for row in lines[:trough + 1])
    peak = max(i for i in range(trough + 1) if lines[i]["equity"] == high_equity)
    recovery = next((i for i, row in enumerate(lines) if i > trough and row["equity"] >= high_equity), None)
    if not lines[trough]["drawdown"]:
        recovery = trough
    expected = dict(
        max_drawdown=lines[trough]["drawdown"],
        peak=lines[peak]["date"],
        trough=lines[trough]["date"],
        recovery=lines[recovery]["date"] if recovery is not None else None,
        trough_to_recovery_sessions=recovery - trough if recovery is not None else None,
        peak_to_recovery_sessions=recovery - peak if recovery is not None else None,
        observed_since_trough_sessions=len(lines) - 1 - trough if recovery is None else None,
        ending_drawdown=lines[-1]["drawdown"],
    )
    require(all(summary[key] == value for key, value in expected.items()),
            "Daily equity line does not reproduce drawdown or recovery")


def replay(name, years, timeline, scope, selected, market):
    starting_cash = scope["capital"]
    start, end = timeline[0], timeline[-1]
    window_id = f"{name}-{years}-{start}--{end}"
    lines, orders, summary = {}, {}, {}
    previous = dict(zip(timeline[1:], timeline[:-1], strict=True))
    for side in SIDES:
        rows, orders[side] = scope["plays"][side](timeline)
        require(tuple(row["date"] for row in rows) == timeline,
                f"Session alignment differs for {window_id} {side}")
        require(rows[0]["equity"] == rows[0]["cash"] == rows[0]["available_cash"] == starting_cash,
                f"Opening cash differs for {window_id} {side}")
        symbols = scope["weights"][side]
        require(not any(rows[0][f"units_{symbol}"] for symbol in symbols) and not rows[0]["receivables"],
                f"Opening positions or receivables for {window_id} {side}")
        line = []
        peak = starting_cash
        for row in rows:
            equity = row["equity"]
            position_value = sum(market["bars"][symbol][row["date"]].close * row[f"units_{symbol}"]
                                 for symbol in symbols)
            require(equity == row["cash"] + row["receivables"] + position_value,
                    f"Closing equity fails to reconcile for {window_id} {side} {row['date']}")
            peak = max(peak, equity)
            line.append(dict(date=row["date"], equity=equity, drawdown=equity / peak - 1))
        lines[side] = line
        summary[side] = measure_outcome(start, end, years, line[-1]["equity"], starting_cash)
        summary[side].update(metrics(rows))
        require(summary[side]["pnl"] == line[-1]["equity"] - line[0]["equity"],
                f"Closing profit/loss differs for {window_id} {side}")
        verify_drawdown(line, summary[side])
        for order in orders[side]:
            require(previous.get(order["day"]) == order["signal"] and order["symbol"] in symbols,
                    f"Order outside the session schedule or weights for {window_id} {side}")
            require(0 <= order["filled"] <= order["requested"] and order["fee"] >= 0,
                    f"Invalid order quantities or fees for {window_id} {side}")
            require(order["reason"] != "opening_halt" or not order["filled"],
                    f"Halted order filled for {window_id} {side}")
        if side in selected:
            require(json.loads(encode(summary[side])) == selected[side],
                    f"Replayed outcome differs from the sealed deepest window for {window_id} {side}")
    return dict(windowId=window_id, selectedBy=list(selected), kind="deepest_drawdown",
                comparison=name, duration=years, start=start, end=end, sessionCount=len(timeline),
                lines=lines, orders=orders, summary=summary)


def build():
    source = PAIR_SCOPE / "comparisons.json"
    digest = sha(source)
    published = read(source)
    config, archive, markets, details = scope_report.setup()
    scopes, skipped = scope_report.scope_rows(config, archive, markets, details)
    require(published["comparisonConfigSha256"] == sha(scope_report.CONFIG)
            and published["releaseSha256"] == sha(scope_report.RELEASE / "comparisons.json")
            and published["initialReleaseSha256"] == sha(scope_report.FIRST)
            and published["through"] == archive["through"]
            and published["globallyUnadmitted"] == skipped, "Sealed common-window sources differ")

    comparisons, files = {}, {}
    selection_count = 0
    for horizon, cohort in published["cohorts"].items():
        years = int(horizon)
        eligible = {name: item for name, item in scopes.items() if item["schedule"][years]}
        shared = set.intersection(*(item["schedule"][years] for item in eligible.values()))
        require(set(eligible) == set(cohort["comparisons"])
                and len(eligible) == cohort["comparisonCount"]
                and [[str(start), str(end)] for start, end in sorted(shared)] == cohort["keys"]
                and len(shared) == cohort["windowCount"], f"Sealed maturity cohort differs for {years} years")
        for name, pair in cohort["comparisons"].items():
            scope = scopes[name]
            require(pair["weights"] == scope["weights"] and pair["benchmark"] == scope["benchmark"],
                    f"Sealed weights or benchmark differ for {name}")
            selections = {}
            for side in SIDES:
                published_side = pair[side]
                selected = published_side["deepestWindow"]
                key = tuple(date.fromisoformat(selected[bound]) for bound in ("start", "end"))
                require(key in shared and years == selected["years"]
                        and published_side["count"] == len(shared)
                        and published_side["maximumDrawdown"] == selected["max_drawdown"],
                        f"Sealed selection differs for {name} {years} years {side}")
                selections.setdefault(key, {})[side] = selected

            entry = {}
            days = scope["days"]
            for (start, end), selected in selections.items():
                timeline = days[days.index(start):days.index(end) + 1]
                document = replay(name, years, timeline, scope, selected, markets[name])
                window_id = document["windowId"]
                path = f"windows/{window_id}.json"
                require(path not in files, f"Duplicate replay path {path}")
                files[path] = encode(document) + b"\n"
                for side in selected:
                    entry[side] = dict(windowId=window_id, path=path, start=start, end=end)
            comparisons.setdefault(name, {})[horizon] = entry
            selection_count += len(entry)

    files["index.json"] = encode(dict(schemaVersion=1, through=published["through"], pairScopeSha256=digest,
                                      selectionCount=selection_count, uniqueWindowCount=len(files),
                                      comparisons=comparisons)) + b"\n"
    files["manifest.json"] = encode({path: sha256(body).hexdigest() for path, body in files.items()}) + b"\n"
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write to a new directory instead of verifying the sealed report")
    args = parser.parse_args()
    files = build()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "windows").mkdir()
        for path, body in files.items():
            (args.output / path).write_bytes(body)
    else:
        for path, body in files.items():
            require((REPORT / path).read_bytes() == body, f"Published replay differs for {path}")
        require({file.relative_to(REPORT).as_posix() for file in (REPORT / "windows").glob("*.json")}
                == {path for path in files if path.startswith("windows/")}, "Unexpected published replay files")
    index = json.loads(files["index.json"])
    print(f"{index['selectionCount']} deepest selections matched, {index['uniqueWindowCount']} paired windows verified")


if __name__ == "__main__":
    main()
