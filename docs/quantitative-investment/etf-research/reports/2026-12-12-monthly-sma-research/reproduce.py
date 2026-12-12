"""Compare month-end trend variants using the existing admitted v9 and ETF ledgers."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict, deque
import csv
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys


REPORT = Path(__file__).resolve().parent
DEFAULT_PROJECT = REPORT.parents[1]
SEAL_FOLDER = Path("reports/2026-12-12-etf-v9-scheduled-release")
MARKER_SHA256 = "1120eea5ceb1f03850f02112e2b49c1135c6306e75e2712428e7bcf80a94f754"
ADMISSION_SHA256 = "7c92ae36d807c0f9ac2a0de8586ea07078cf02c7e86e3df5f7ab6692755c38ce"
READBACK_SHA256 = "cda39d2bd762a66ea73078ea3e8fea5a3c33feadc40561eb2ab347acb791664a"
STOCK = "510300"
BOND = "511010"
INITIAL = Decimal("100000")
ZERO = Decimal("0")
MONTHS = 10
BALANCED = {STOCK: 2, BOND: 2}
ALL_BOND = {BOND: 1}
HALF_BOND = {BOND: 2}
MODELS = ("fixed_50_50_monthly", "trend_120", "monthly_sma_bond", "monthly_sma_cash")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def pinned(path, digest):
    body = path.read_bytes()
    require(sha256(body).hexdigest() == digest, f"Source evidence changed: {path.name}")
    return json.loads(body)


def inputs(project, publication):
    from dec11_release_provider import verify_release
    from etf_expansion_release import check_calendar, check_response, evidence_hash, release_scope
    from etf_research.admission import sessions_between
    from etf_research.exchange_calendar import calendar_at
    from etf_research.policy_events import instant
    from etf_research.publication import verify_bundle

    directory = project / SEAL_FOLDER
    marker_file = directory / "approved-marker.json"
    if not marker_file.is_file():
        marker_file = project / "config/etf_backtest_v9.json"
    marker = pinned(marker_file, MARKER_SHA256)
    profile = marker["profile"]
    registered = publication / "publication-readback"
    verify_bundle(registered)
    receipt = pinned(registered / "receipt.json", READBACK_SHA256)
    admission = pinned(publication / "publication-admission.json", ADMISSION_SHA256)
    through = date.fromisoformat(receipt["through"])
    opened = instant(receipt["observedAt"])
    require(receipt["httpStatus"] == 200 and receipt["profile"] == profile
            and receipt["source"] == "/api/v9/backtest/options"
            and receipt["runtimeReleaseManifestSha256"] == marker["releaseManifestSha256"],
            "Publication readback is not the pinned v9")
    dates, funds = release_scope(admission, profile)
    check_calendar(project, admission, dates, opened)
    original = (registered / "response.body").read_bytes()
    require(sha256(original).hexdigest() == receipt["bodySha256"], "Production options response changed")
    check_response(original, admission, profile, funds)

    runtime = verify_release(project, marker, opened)
    (data, _, all_bars, all_halts), proof, _ = runtime.inputs
    require(evidence_hash(proof) == evidence_hash(admission) and through == data.sessions[-1], "Runtime and published inputs disagree")
    bars = {symbol: all_bars[symbol] for symbol in (STOCK, BOND)}
    halts = {(day, symbol) for day, symbol in all_halts if symbol in bars}
    calendar = calendar_at(project, opened)
    independent = sessions_between(calendar.ranges, data.sessions[0], through + timedelta(days=7))
    require(independent[:len(data.sessions)] == data.sessions and len(independent) > len(data.sessions),
            "The domestic close history differs from the independent calendar")
    require(all(all(day in values for day in data.sessions) for values in bars.values()),
            "The domestic close history has missing prices")
    month_ends = {day for day, tomorrow in zip(independent, independent[1:])
                  if (day.year, day.month) != (tomorrow.year, tomorrow.month) and day <= through}
    # Retain a possible dated domestic halt for the ordinary allocation ledger.
    # The frozen 120-day reference does not read that external restriction set.
    # Silent divergence would invalidate this exact comparison.
    require(not halts, "A domestic opening halt requires an explicit frozen-method parity review")
    return data, bars, halts, month_ends, receipt, marker


def monthly_signals(sessions, month_ends, prices, dividends):
    """Use admitted closes in order and recognize known dividends on the ex-date."""
    payment = defaultdict(lambda: ZERO)
    for event in dividends:
        if event.symbol == STOCK:
            require(event.announcement_date < event.ex_date, "Dividend was not known before signal")
            payment[event.ex_date] += event.per_share
    index = Decimal(1)
    previous = None
    marks = deque(maxlen=MONTHS)
    decisions, latest = [], {}
    state = None
    for day in sessions:
        close = prices[day].close
        if previous is not None:
            index *= (close + payment[day]) / previous
        previous = close
        if day in month_ends:
            marks.append(index)
            if len(marks) == MONTHS:
                mean = sum(marks, ZERO) / MONTHS
                state = {"signalClose": day, "totalReturnMark": index,
                         "movingAverage": mean, "riskOn": index > mean}
                decisions.append(state)
        if state is not None:
            latest[day] = state
    return decisions, latest


def initial_schedule(sessions):
    for index, (signal, execution) in enumerate(zip(sessions, sessions[1:])):
        if index == 0 or (signal.year, signal.month) != (execution.year, execution.month):
            yield signal, execution


def engine(data, bars, halts, latest):
    from compare_three_markets import simulate
    from etf_research.baselines import RULES, SCENARIOS, trend_weights

    @lru_cache(maxsize=None)
    def trend(day):
        weights = trend_weights(data, day)
        require(weights is not None, "The 120-day model has insufficient warmup")
        return BALANCED if weights[STOCK] else ALL_BOND

    def run_model(sessions, model, fee):
        kwargs = dict(initial=INITIAL, costs=SCENARIOS[fee], instruments=RULES)
        if model == "fixed_50_50_monthly":
            return simulate(sessions, bars, data.dividends, halts, BALANCED, **kwargs)
        schedule = {}
        for prior, day in initial_schedule(sessions):
            if model == "trend_120":
                mix = trend(day)
            elif latest[prior]["riskOn"]:
                mix = BALANCED
            else:
                mix = ALL_BOND if model == "monthly_sma_bond" else HALF_BOND
            schedule[day] = {"denominators": mix}
        return simulate(sessions, bars, data.dividends, halts, BALANCED, schedule=schedule, **kwargs)

    return run_model


def full_account(days, bars, daily, orders):
    from compare_three_markets import metrics

    require(tuple(r["date"] for r in daily) == days, "Unexpected daily account dates")
    require(daily[0]["equity"] == daily[0]["available_cash"] == INITIAL, "First close must be all cash")
    sessions = {day: index for index, day in enumerate(days)}
    for row in daily:
        reconciled = row["cash"] + row["receivables"] + sum(
            bars[symbol][row["date"]].close * row["units_" + symbol] for symbol in (STOCK, BOND))
        require(row["equity"] == reconciled and row["available_cash"] >= ZERO,
                "Daily ledger failed its closing reconciliation")
    require(all(sessions[order["signal"]] + 1 == sessions[order["day"]] for order in orders),
            "An order did not execute on the next admitted session")
    return {
        **metrics(daily),
        "endingEquity": daily[-1]["equity"],
        "endingCash": daily[-1]["cash"],
        "endingReceivables": daily[-1]["receivables"],
        "netPnl": daily[-1]["equity"] - INITIAL,
        "markedEquityIncludesLiquidation": False,
        "orders": len(orders),
        "filledOrders": sum(1 for order in orders if order["filled"]),
        "commissions": sum((order["fee"] for order in orders), ZERO),
        "slippage": sum((abs(order["modeled_price"] - order["open"]) * order["filled"] for order in orders), ZERO),
        "orderReasons": dict(sorted(Counter(order["reason"] for order in orders).items())),
    }


def frozen_parity(data, days, calculated, model, fee):
    from etf_research.baselines import run

    original = run(data, {"fixed_50_50_monthly": "monthly_50_50", "trend_120": "trend_120"}[model],
                   fee, INITIAL, account_start=days[0])
    daily, orders = calculated
    require(daily == original["daily"], f"Current {model}/{fee} daily reference comparison differs")
    attributes = ("day", "symbol", "side", "requested", "filled", "target", "reason")
    expected = [{**{key: row[key] for key in ("day", "symbol", "side")},
                 "requested": row["requested_units"], "filled": row["filled_units"],
                 "target": row["target_units"],
                 "reason": "cash_limited" if row["reason"] == "cash_limited_partial_or_zero" else row["reason"]}
                for row in original["decisions"]]
    actual = [{key: order[key] for key in attributes} for order in orders]
    require(expected == actual, f"Current {model}/{fee} order reference comparison differs")
    return {"matchingCloses": len(daily), "matchingOrders": len(orders)}


def summarize_rows(rows):
    from build_entry_windows import summarize

    result = summarize(rows)
    worst = min(rows, key=lambda row: row["pnl"])
    nonoverlap, end = [], date.min
    for row in rows:
        if row["start"] > end:
            nonoverlap.append(row)
            end = row["end"]
    return {**result, "worstPnl": worst["pnl"], "worstReturn": worst["total_return"],
            "nonoverlapping": {
                "count": len(nonoverlap),
                "profitable": sum(row["pnl"] > 0 for row in nonoverlap),
                "reached4Percent": sum(row["annualized_return"] >= Decimal(".04") for row in nonoverlap),
            }}


def emit_csv(fields, rows):
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def make_report(project, publication, *, rolling=True):
    from build_entry_windows import entry_schedule, measure_entry
    from etf_research.baselines import SCENARIOS

    data, bars, halts, month_ends, receipt, marker = inputs(project, publication)
    signals, latest = monthly_signals(data.sessions, month_ends, bars[STOCK], data.dividends)
    first_signal = signals[0]["signalClose"]
    initial_index = data.sessions.index(first_signal) + 1
    days = data.sessions[initial_index:]
    require(initial_index >= 120 and first_signal < days[0] < days[-1], "Comparison lacks pre-start warmup")
    # Proof that the last observed signal depends only on its close history.
    for signal in signals:
        signal_day = signal["signalClose"]
        prefix = data.sessions[:bisect_left(data.sessions, signal_day) + 1]
        _, prefix_state = monthly_signals(prefix, month_ends, {day: bars[STOCK][day] for day in prefix},
                                          tuple(e for e in data.dividends if e.announcement_date <= signal_day))
        require(prefix_state[signal_day] == signal, "Monthly signal used future prices or announcements")

    run = engine(data, bars, halts, latest)
    summary, curve, comparison = {}, [], {}
    fees = tuple(SCENARIOS)
    windows = list(entry_schedule(days)) if rolling else []
    window_counts = {years: sum(years in offsets for _, offsets in windows) for years in (1, 2)}
    for fee in fees:
        summary[fee], comparison[fee] = {}, {}
        for model in MODELS:
            daily, orders = run(days, model, fee)
            report = full_account(days, bars, daily, orders)
            if model in MODELS[:2]:
                comparison[fee][model] = frozen_parity(data, days, (daily, orders), model, fee)
            if fee == "base":
                peak = INITIAL
                for row in daily:
                    peak = max(peak, row["equity"])
                    curve.append({"model": model, **row, "drawdown": row["equity"] / peak - 1})
            if rolling:
                cohorts = {1: [], 2: []}
                for sessions, endpoints in windows:
                    subdaily, _ = run(sessions, model, fee)
                    for row in measure_entry(subdaily, endpoints, INITIAL):
                        cohorts[row["years"]].append(row)
                require(all(len(cohorts[years]) == window_counts[years] for years in cohorts),
                        "Maturity dates differ across models")
                report["maturities"] = {years: summarize_rows(rows) for years, rows in cohorts.items()}
                for years, rows in cohorts.items():
                    worst = min(rows, key=lambda row: row["pnl"])
                    start = worst["start"]
                    end = worst["end"]
                    subdays = days[bisect_left(days, start):bisect_left(days, end) + 1]
                    subdaily, suborders = run(subdays, model, fee)
                    details = full_account(subdays, bars, subdaily, suborders)
                    require(details["endingEquity"] == worst["ending_equity"], "Worst maturity does not reproduce")
                    report["maturities"][years]["worstAccount"] = details
                    if model in MODELS[:2]:
                        scope = replace(data, sessions=data.sessions[:bisect_left(data.sessions, end) + 1])
                        comparison[fee][model][f"worst{years}y"] = frozen_parity(
                            scope, subdays, (subdaily, suborders), model, fee)
            summary[fee][model] = report
    scope = {
        "schemaVersion": 1,
        "profile": receipt["profile"],
        "historicalAdmissionPublicAt": receipt["observedAt"],
        "runtimeReleaseManifestSha256": marker["releaseManifestSha256"],
        "domesticHistoryStart": data.sessions[0],
        "end": days[-1],
        "firstCashMark": days[0],
        "firstEligibleOpeningOrder": days[1],
        "warmupDomesticSessions": initial_index,
        "warmupFirstMonthlySignal": first_signal,
        "firstMonthlySignalKnownBeforeStart": first_signal < days[0],
        "comparisonSessions": len(days),
        "verifiedMonthlySignals": len(signals),
        "prefixAgreementChecks": len(signals),
        "initialCapitalCny": INITIAL,
        "officialDividendEvents": {symbol: sum(e.symbol == symbol for e in data.dividends)
                                  for symbol in (STOCK, BOND)},
        "maturedWindowCounts": window_counts,
        "fees": {fee: {key: getattr(SCENARIOS[fee], key) for key in
                        ("commission_rate", "minimum_commission", "slippage_bps", "sell_tax_rate")} for fee in fees},
        "frozenParity": comparison,
        "results": summary,
    }
    summary_json = json.dumps(scope, ensure_ascii=False, indent=2, default=str, allow_nan=False) + "\n"
    return {"results.json": summary_json,
            "monthly-signals.csv": emit_csv(list(signals[0]), signals),
            "base-fee-curves.csv": emit_csv(list(curve[0]), curve)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=DEFAULT_PROJECT,
                        help="Verified ETF source project. The archive-only active marker is accepted.")
    parser.add_argument("--publication", type=Path,
                        help="Directory with the exact v9 admission and sealed options readback")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--output", type=Path, help="Write outputs into a new directory")
    mode.add_argument("--accounts-only", action="store_true", help="Preview full accounts without rolling windows")
    args = parser.parse_args()
    project = args.project.resolve()
    sys.path[:0] = [str(project / "src"), str(project / "scripts")]
    files = make_report(project, args.publication or project / SEAL_FOLDER, rolling=not args.accounts_only)
    if args.accounts_only:
        print(files["results.json"], end="")
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        for name, output in files.items():
            (args.output / name).write_bytes(output.encode("utf-8"))
    if args.check:
        for name, output in files.items():
            require((REPORT / name).read_bytes() == output.encode("utf-8"), f"Report differs: {name}")
        print(json.dumps({"status": "verified", "files": sorted(files)}))


if __name__ == "__main__":
    main()
