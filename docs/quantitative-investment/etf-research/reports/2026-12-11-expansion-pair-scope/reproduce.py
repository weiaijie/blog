"""Compare the released ETF pairs on common anniversary windows."""

import argparse
from collections import Counter
from decimal import Decimal
import os
from pathlib import Path
from statistics import median
import sys

REPORT = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("ETF_EXPANSION_PROJECT_ROOT", REPORT.parents[1])).resolve()
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

from build_entry_windows import TARGET, entry_schedule, measure_outcome, summarize
from build_etf_expansion_followup import FIRST, RELEASE, inputs as additional_inputs
from build_etf_expansion_replay import CONFIG, DEFAULT_CAPTURES, PRICE_REPORT, inputs as initial_inputs
from compare_three_markets import anniversary, metrics
from etf_expansion_replay import common_sessions, plans_for
from etf_research.publication import read, sha
from interactive_backtest import encode


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sealed_report(folder):
    manifest = read(folder / "manifest.json")
    for filename, digest in manifest.items():
        require(sha(folder / filename) == digest, f"Published hash differs for {filename}")
    details = {
        (document["comparison"], document["duration"]): document
        for filename in manifest if filename.startswith("worst/")
        for document in [read(folder / filename)]
    }
    require(len(details) == len(manifest) - 1, f"Incomplete replay coverage in {folder.name}")
    return read(folder / "comparisons.json"), details


def maturity_keys(days):
    results = {1: set(), 2: set()}
    for timeline, offsets in entry_schedule(days):
        for years, offset in offsets.items():
            results[years].add((timeline[0], timeline[offset]))
    return results


def setup():
    config, first_cases, first_market, _ = initial_inputs(DEFAULT_CAPTURES)
    notice_bodies = Path(os.environ.get("ETF_EXPANSION_NOTICE_BODIES", RELEASE / "notice-bodies"))
    second_config, second_market, second_cases, _ = additional_inputs(notice_bodies)
    require(config == second_config, "The two published cohorts use different frozen parameters")
    initial, first_details = sealed_report(FIRST.parent)
    archive, second_details = sealed_report(RELEASE)
    exported = {case["name"]: case for case in archive["comparisons"]}
    require(all(case == exported[case["name"]] for case in initial["comparisons"]),
            "Initial published comparisons changed")
    require(not first_details.keys() & second_details.keys(), "Duplicate released worst windows")
    markets = {
        case["name"]: market
        for cases, market in [(first_cases, first_market), (second_cases, second_market)]
        for case in cases
    }
    require(markets.keys() == exported.keys(), "The released comparison roster differs")
    return config, archive, markets, {**first_details, **second_details}


def scope_rows(config, archive, markets, details):
    exported = {case["name"]: case for case in archive["comparisons"]}
    scopes, skipped = {}, {}
    for case in config["comparisons"]:
        name = case["name"]
        if name not in markets:
            require(name in archive["waiting"], "Unexplained comparison exclusion")
            price = read(PRICE_REPORT)["funds"]["513100"]
            require(name == "nasdaq_100" and not price["priceAndLiquidityPassed"]
                    and list(price["volumeIssues"]) == ["2025-04-07"], "Unexplained price and amount exception")
            skipped[name] = dict(reason="unresolved_exchange_amount_volume_consistency", date="2025-04-07",
                                 exchangeAmountShortfallCny="0.40", eligibleForReplay=False)
            continue
        market = markets[name]
        weights, initial, plays = plans_for(config, case, market["bars"], market["events"],
                                            market["halts"], market["instruments"])
        codes = set().union(*weights.values())
        days = common_sessions(market["calendar"], market["bars"], market["windows"], codes)
        schedule = maturity_keys(days)
        published = exported[name]
        require((published["firstSession"], published["lastSession"], published["sessionCount"])
                == (str(days[0]), str(days[-1]), len(days)), f"Released calendar differs for {name}")
        controls = {}
        for years, keys in schedule.items():
            periods = {side: published["periods"][side][str(years)] for side in weights}
            require(all(period["count"] == len(keys) for period in periods.values()),
                    f"Released denominator differs for {name} {years}")
            info = dict(publishedMatureWindows=len(keys))
            if keys:
                worst = details[name, years]
                candidate = periods["candidate"]
                require((worst["start"], worst["end"]) == (candidate["worstStart"], candidate["worstEnd"]),
                        f"Released minimum-P&L window differs for {name} {years}")
                info.update(
                    firstMatureWindow=min(keys), lastMatureWindow=max(keys),
                    minimumPnlReplay=dict(start=worst["start"], end=worst["end"],
                                          candidatePnlCny=worst["summary"]["candidate"]["pnl"]),
                    deepestDrawdownWindows={
                        side: {field: period["drawdownWindow"][field]
                               for field in ("start", "end", "peak", "trough", "recovery",
                                             "trough_to_recovery_sessions", "observed_since_trough_sessions")}
                        for side, period in periods.items()
                    },
                )
            else:
                require((name, years) not in details, f"Immature released replay for {name}")
                info.update(reason="listing_to_price_cutoff_shorter_than_anniversary",
                            earliestCalendarAnniversary=anniversary(days[0], years))
            controls[years] = info
        scopes[name] = dict(days=days, schedule=schedule, plays=plays, capital=initial,
                            controls=controls, weights=weights, benchmark=case["against"])
    return scopes, skipped


def compute_window(play, timeline, years, initial):
    rows, orders = play(timeline)
    require(rows[0]["equity"] == rows[0]["available_cash"] == initial, "A window did not start in cash")
    term = measure_outcome(timeline[0], timeline[-1], years, rows[-1]["equity"], initial)
    return {**term, **metrics(rows)}, orders


def order_counts(orders_by_window):
    reasons = ("filled", "cash_limited", "opening_halt", "known_ex_dividend_day", "conservative_9pct_buffer")
    attempts, window_counts, date_symbols = Counter(), Counter(), {reason: set() for reason in reasons[1:]}
    for orders in orders_by_window:
        window_reasons = set()
        for row in orders:
            reason = row["reason"]
            require(reason in reasons, f"Unrecognized order outcome {reason}")
            attempts[reason] += 1
            window_reasons.add(reason)
            if reason in date_symbols:
                date_symbols[reason].add((row["day"], row["symbol"]))
        window_counts.update(window_reasons)
    result = {reason: dict(attempts=attempts[reason], windows=window_counts[reason]) for reason in reasons}
    for reason, pairs in date_symbols.items():
        result[reason]["dateSymbolPairs"] = sorted(pairs)
    return result


def side_summary(rows, order_rows):
    deepest = min(rows, key=lambda row: row["max_drawdown"])
    affected = [row for row in rows if row["max_drawdown"] < 0]
    recovered = [row["trough_to_recovery_sessions"] for row in affected if row["recovery"] is not None]
    return dict(
        **summarize(rows), maximumDrawdown=deepest["max_drawdown"], deepestWindow=deepest,
        drawdownWindows=len(affected), recoveredByMaturity=len(recovered),
        unrecoveredAtMaturity=len(affected) - len(recovered),
        noDrawdownWindows=len(rows) - len(affected),
        medianTroughToRecoverySessions=median(recovered) if recovered else None,
        orders=order_counts(order_rows),
    )


def cohort(scopes, years):
    eligible = {name: scope for name, scope in scopes.items() if scope["schedule"][years]}
    intersection = set.intersection(*(scope["schedule"][years] for scope in eligible.values()))
    keys = sorted(intersection)
    require(bool(keys), f"No common paired anniversary for horizon {years}")
    results = {}
    for name, scope in eligible.items():
        days = scope["days"]
        offsets = {day: i for i, day in enumerate(days)}
        outcomes = {}
        for side, play in scope["plays"].items():
            recorded = [
                compute_window(play, days[offsets[start]:offsets[end] + 1], years, scope["capital"])
                for start, end in keys
            ]
            rows, orders = zip(*recorded)
            outcomes[side] = rows, side_summary(rows, orders)
        gaps = [
            candidate["pnl"] - reference["pnl"]
            for candidate, reference in zip(outcomes["candidate"][0], outcomes["reference"][0], strict=True)
        ]
        results[name] = dict(
            benchmark=scope["benchmark"], weights=scope["weights"],
            candidate=outcomes["candidate"][1], reference=outcomes["reference"][1],
            candidateWins=sum(gap > 0 for gap in gaps), ties=gaps.count(Decimal(0)),
            candidateLoses=sum(gap < 0 for gap in gaps),
        )
    return dict(years=years, windowCount=len(keys), comparisonCount=len(eligible), keys=keys,
                excludedForNoMatureWindow=sorted(scopes.keys() - eligible.keys()), comparisons=results)


def build():
    config, archive, markets, details = setup()
    scopes, skipped = scope_rows(config, archive, markets, details)
    return dict(
        through=archive["through"], comparisonConfigSha256=sha(CONFIG),
        releaseSha256=sha(RELEASE / "comparisons.json"), initialReleaseSha256=sha(FIRST),
        settings=dict(capitalCny=config["capitalCny"], feeScenario=config["feeScenario"],
                      rebalance=config["rebalance"], minimumAnnualizedReturn=TARGET),
        availablePairCount=len(scopes), releasedMinimumPnlReplayCount=len(details),
        publishedScopes={name: scope["controls"] for name, scope in scopes.items()},
        globallyUnadmitted=skipped, cohorts={year: cohort(scopes, year) for year in (1, 2)},
        limits=dict(retrospective=True, overlappingWindows=True, executableOrderEvidence=False,
                    completeHistoricalHaltCensus=False),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rebuilt = encode(build()) + b"\n"
    if args.output:
        with args.output.open("xb") as output:
            output.write(rebuilt)
    else:
        require(rebuilt == (REPORT / "comparisons.json").read_bytes(), "Common-window comparison differs")
        print("Common-window expansion comparisons verified")


if __name__ == "__main__":
    main()
