"""Rebuild recovery outcomes for all frozen ETF common anniversary windows."""
import argparse
from collections import Counter
import csv
from datetime import date
from decimal import Decimal
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
from statistics import median

REPORT = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("ETF_EXPANSION_PROJECT_ROOT", REPORT.parents[1])).resolve()
COMMON = ROOT / "reports/2026-12-11-expansion-pair-scope"
REPLAYS = ROOT / "reports/2026-12-11-expansion-drawdown-replays"
COMMON_SHA = "80cf303eb97a9c5f94e68d6e5cdeb2f900bc3015fefe7aa73619049a9e462e9a"
REPLAY_MANIFEST_SHA = "fe821989f7209535d5687d6a270d1b1d15fbc7a0ba520a6a4bf1af2850a6ae95"
SIDES = ("candidate", "reference")
STATES = ("recovered", "unrecovered", "no_drawdown")
FIELDS = {
    "maxDrawdown": "max_drawdown", "peak": "peak", "trough": "trough", "recovery": "recovery",
    "troughToRecoverySessions": "trough_to_recovery_sessions",
    "peakToRecoverySessions": "peak_to_recovery_sessions",
    "observedSinceTroughSessions": "observed_since_trough_sessions",
}
CSV_FIELDS = ("state", *FIELDS)


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def verified(path, expected):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, f"Frozen digest differs: {path.name}")
    return json.loads(raw)


def outcome(rows, timeline, capital, metrics, stamp):
    require(tuple(row["date"] for row in rows) == timeline
            and rows[0]["equity"] == rows[0]["available_cash"] == capital,
            f"Unexpected session or opening cash: {stamp}")
    summary = metrics(rows)
    state = ("no_drawdown" if not summary["max_drawdown"]
             else "recovered" if summary["recovery"] is not None else "unrecovered")
    record = dict(state=state, **{key: summary[value] for key, value in FIELDS.items()})
    if state == "no_drawdown":
        for key in CSV_FIELDS[2:]:
            record[key] = None
        return record

    peak, trough = (timeline.index(record[key]) for key in ("peak", "trough"))
    peak_nav = rows[peak]["equity"]
    first_return = next((i for i in range(trough + 1, len(rows)) if rows[i]["equity"] >= peak_nav), None)
    require(peak < trough and rows[trough]["equity"] / peak_nav - 1 == record["maxDrawdown"],
            f"Invalid peak/trough: {stamp}")
    if first_return is None:
        require(state == "unrecovered" and record["troughToRecoverySessions"] is None
                and record["peakToRecoverySessions"] is None
                and record["observedSinceTroughSessions"] == len(timeline) - 1 - trough,
                f"Invalid right-censored outcome: {stamp}")
    else:
        require(state == "recovered" and record["recovery"] == timeline[first_return]
                and record["troughToRecoverySessions"] == first_return - trough
                and record["peakToRecoverySessions"] == first_return - peak
                and record["observedSinceTroughSessions"] is None,
                f"Invalid first return to peak: {stamp}")
    return record


def distribution(values):
    if not values:
        return None
    ordered = sorted(values)
    # Nearest rank: the first ordered observation at or above the 90th percentile.
    rank = (9 * len(ordered) + 9) // 10
    return dict(minimum=ordered[0], median=median(ordered), p90NearestRank=ordered[rank - 1],
                maximum=ordered[-1])


def summarize_side(rows, side, sealed, replay, stamp):
    recovered = [row for row in rows if row[side]["state"] == "recovered"]
    unresolved = [row for row in rows if row[side]["state"] == "unrecovered"]
    no_drawdown = len(rows) - len(recovered) - len(unresolved)
    trough = distribution([row[side]["troughToRecoverySessions"] for row in recovered])
    peak = distribution([row[side]["peakToRecoverySessions"] for row in recovered])
    observed = distribution([row[side]["observedSinceTroughSessions"] for row in unresolved])
    deepest = min(rows, key=lambda row: row[side]["maxDrawdown"])
    require((len(rows), len(recovered), len(unresolved), no_drawdown, trough["median"] if trough else None)
            == (sealed["count"], sealed["recoveredByMaturity"], sealed["unrecoveredAtMaturity"],
                sealed["noDrawdownWindows"], sealed["medianTroughToRecoverySessions"]),
            f"Frozen recovery totals differ: {stamp}")
    for original in (sealed["deepestWindow"], replay):
        require(deepest["start"].isoformat() == original["start"] and deepest["end"].isoformat() == original["end"],
                f"Frozen deepest window differs: {stamp}")
        raw = deepest[side]
        for key, archived in FIELDS.items():
            require((None if raw[key] is None else str(raw[key])) ==
                    (None if original[archived] is None else str(original[archived])),
                    f"Deepest replay field differs: {stamp} {key}")
    return dict(
        recoveredByMaturity=len(recovered), unrecoveredAtMaturity=len(unresolved), noDrawdownWindows=no_drawdown,
        troughToRecoverySessions=trough, peakToRecoverySessions=peak,
        observedSinceTroughSessions=observed,
        deepestWindow=deepest,
        longestRecoveredWindow=max(recovered, key=lambda row: row[side]["troughToRecoverySessions"], default=None),
        longestObservedUnrecoveredWindow=max(unresolved, key=lambda row: row[side]["observedSinceTroughSessions"], default=None),
    )


def paired(rows):
    states = Counter((row["candidate"]["state"], row["reference"]["state"]) for row in rows)
    both = [row for row in rows if row["candidate"]["state"] == row["reference"]["state"] == "recovered"]
    days = [(row["candidate"]["recovery"] - row["reference"]["recovery"]).days for row in both]
    gap = [row["candidate"]["troughToRecoverySessions"] - row["reference"]["troughToRecoverySessions"]
           for row in both]
    return dict(
        states={a: {b: states[a, b] for b in STATES} for a in STATES},
        bothRecovered=dict(
            count=len(both), candidateEarlierDate=sum(value < 0 for value in days),
            sameDate=days.count(0), referenceEarlierDate=sum(value > 0 for value in days),
            candidateFasterFromOwnTrough=sum(value < 0 for value in gap),
            sameTroughToRecoverySessions=gap.count(0), referenceFasterFromOwnTrough=sum(value > 0 for value in gap),
            medianCandidateMinusReferenceSessions=median(gap) if both else None,
            largestAbsoluteDurationGap=dict(window=both[max(range(len(both)), key=lambda i: abs(gap[i]))],
                                          candidateMinusReferenceSessions=max(gap, key=abs)) if both else None,
        ),
    )


def windows_csv(grouped):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["years", "comparison", "start", "end", *(
        f"{side}_{field}" for side in SIDES for field in CSV_FIELDS
    )])
    for years, name, rows in grouped:
        for row in rows:
            writer.writerow([years, name, row["start"], row["end"], *(
                format(row[side][field] * 100, ".4f") if field == "maxDrawdown" else row[side][field]
                for side in SIDES for field in CSV_FIELDS
            )])
    return stream.getvalue().encode()


def build():
    common = verified(COMMON / "comparisons.json", COMMON_SHA)
    manifest = verified(REPLAYS / "manifest.json", REPLAY_MANIFEST_SHA)
    index = verified(REPLAYS / "index.json", manifest["index.json"])
    require(index["pairScopeSha256"] == COMMON_SHA and index["through"] == common["through"],
            "The sealed deepest windows do not use these common cohorts")
    source = runpy.run_path(str(COMMON / "reproduce.py"))
    config, archive, markets, controls = source["setup"]()
    scopes, skipped = source["scope_rows"](config, archive, markets, controls)
    require(archive["through"] == common["through"] and skipped == common["globallyUnadmitted"],
            "Frozen source dates or unadmitted cases differ")
    groups, cohorts, replay_documents = [], {}, {}
    selection_count = 0
    for horizon, original in common["cohorts"].items():
        years = int(horizon)
        cases = {name: spec for name, spec in scopes.items() if spec["schedule"][years]}
        keys = [(date.fromisoformat(start), date.fromisoformat(end)) for start, end in original["keys"]]
        require(len(keys) == original["windowCount"] and keys == sorted(set.intersection(
            *(spec["schedule"][years] for spec in cases.values())
        )) and set(cases) == set(original["comparisons"]), f"Invalid frozen common cohort: {years}")

        results = {}
        for name, expected in original["comparisons"].items():
            spec = cases[name]
            require(expected["weights"] == spec["weights"] and expected["benchmark"] == spec["benchmark"],
                    f"Frozen weights differ: {name}")
            offsets = {day: i for i, day in enumerate(spec["days"])}
            rows = []
            for start, end in keys:
                period = spec["days"][offsets[start]:offsets[end] + 1]
                row = dict(start=start, end=end)
                for side in SIDES:
                    ledger, _ = spec["plays"][side](period)
                    row[side] = outcome(ledger, period, spec["capital"], source["metrics"],
                                        f"{name} {side} {start} {end}")
                rows.append(row)

            result = dict(benchmark=spec["benchmark"], weights=spec["weights"], windows=len(rows), paired=paired(rows))
            for side in SIDES:
                selected = index["comparisons"][name][horizon][side]
                path = selected["path"]
                if path not in replay_documents:
                    replay_documents[path] = verified(REPLAYS / path, manifest[path])
                replay = replay_documents[path]
                require(replay["windowId"] == selected["windowId"] and side in replay["selectedBy"]
                        and replay["comparison"] == name and replay["duration"] == years,
                        f"Frozen deepest replay identity differs: {name} {horizon} {side}")
                result[side] = summarize_side(rows, side, expected[side], replay["summary"][side],
                                              f"{name} {horizon} {side}")
                selection_count += 1
            results[name] = result
            groups.append((years, name, rows))
        cohorts[horizon] = dict(
            years=years, windowCount=len(keys), comparisonCount=len(results), comparisons=results,
            excludedForNoMatureWindow=original["excludedForNoMatureWindow"],
        )
    require(selection_count == index["selectionCount"]
            and len(replay_documents) == index["uniqueWindowCount"], "Incomplete deepest replay controls")
    rows_bytes = windows_csv(groups)
    pair_count = sum(len(rows) for _, _, rows in groups)
    result = dict(
        schemaVersion=1, through=common["through"], settings=common["settings"],
        commonWindowsSha256=COMMON_SHA, deepestReplaysManifestSha256=REPLAY_MANIFEST_SHA,
        verifiedDeepestSelections=selection_count, pairedWindowCount=pair_count,
        sideWindowCount=pair_count * len(SIDES), windowsCsvSha256=sha256(rows_bytes).hexdigest(),
        globallyUnadmitted=skipped, cohorts=cohorts,
    )
    return {"results.json": (json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n").encode(),
            "windows.csv": rows_bytes}, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--output", type=Path)
    args = parser.parse_args()
    files, result = build()
    if args.check:
        for name, body in files.items():
            require((REPORT / name).read_bytes() == body, f"Archive differs: {name}")
    else:
        args.output.mkdir(parents=True, exist_ok=True)
        require(not any((args.output / name).exists() for name in files), "Output already exists")
        for name, body in files.items():
            with (args.output / name).open("xb") as handle:
                handle.write(body)
    print(f"PASS: {result['pairedWindowCount']} paired windows, {result['sideWindowCount']} legs, "
          f"{result['verifiedDeepestSelections']} published deepest selections")


if __name__ == "__main__":
    main()
