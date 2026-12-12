"""Reproduce the isolated December 11 continuation of the first four ETF pairs."""

import argparse
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlsplit

REPORT = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("ETF_EXPANSION_PROJECT_ROOT", REPORT.parents[1])).resolve()
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

from build_entry_windows import entry_schedule, measure_entry, summarize
from build_etf_expansion_replay import CONFIG, DEFAULT_CAPTURES, PILOT, inputs as prior_inputs
from collect_etf_expansion import quote_observation
from compare_three_markets import metrics
from dec11_market_data import admitted
from etf_expansion_replay import common_sessions, plans_for
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle
from interactive_backtest import encode
from nov23_market_data import quote_extension
from verify_dec11_replay_inputs import CLOSE, CLOSE_SHA, DAY
from verify_etf_expansion_close import verify_close, verify_registration


REGISTER = "etf-expansion-2026-12-11-register-20261212T001500Z-3235095b"
REGISTER_SHA = "1ce6e03d43810ce791e6e52fa273f2e2d52551861ada940186e4d41e0afd98b9"
OBSERVED = "2026-12-12T00:36:11.615072+00:00"
ANCHOR = date(2026, 12, 10)
BASELINE = "reports/2026-12-11-expansion-first-pairs/comparisons.json"
BASELINE_SHA = "73b8f4c42ec54c1a8613640d27352db2a6d96e401db0683ebf8dac3fb4b08a24"
SUPPLEMENT = "reports/2026-12-11-expansion-close-complete/complete.json"
SUPPLEMENT_SHA = "42ca5950c30cc7c2d8c348495212ea04ea0cdacd70bc9264b22a69e6ccf5a8b2"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verified_object(name, digest):
    path = safe_path(ROOT, name)
    require(sha(path) == digest, "Source digest differs: " + name)
    return read(path)


def selected_quote(path, provider, code):
    name = path.stem
    row, = (item for item in read(path.parent / "requests.json") if item["name"] == name)
    observation, bar, _ = quote_observation(path.parent, row, provider, code, DAY)
    require(observation["state"] == "present" and bar is not None
            and instant(observation["requestedAt"]) <= instant(OBSERVED),
            f"Quote unavailable as of the review cutoff: {provider} {code}")
    return path, row


def candidate_day(code, old, close_row, register, supplement):
    require(close_row["catalog"]["status"] == "complete" and close_row["catalog"]["code"] == code
            and close_row["catalog"]["fromDate"] == str(DAY) == close_row["catalog"]["through"]
            and close_row["catalog"]["count"] == 0 and close_row["catalog"]["rows"] == [],
            f"{code}: official catalog must be empty for the exact date")
    require(register["coveredFundIntervals"][code] == [], f"{code}: registration needs individual review")
    require(close_row["volume"]["status"] == "confirmed", f"{code}: frozen volume/amount check did not pass")
    sources = {kind + "_" + code: selected_quote(CLOSE / "primary" / (kind + "_" + code + ".body"),
                                                kind, code) for kind in ("official", "sina")}
    if close_row["threeSourceOhlc"]:
        locations = []
        for row in close_row["quoteChecks"]["sohu"]:
            if row["state"] == "present":
                primary = CLOSE / "primary" / (row["name"] + ".body")
                locations.append(primary if primary.is_file() else CLOSE / "retries" / primary.name)
        require(bool(locations), f"{code}: no scheduled Sohu observation")
        origin = "scheduled"
    else:
        proof = supplement["funds"][code]
        require(proof["state"] == "matched", f"{code}: supplemental price remained unmatched")
        locations = []
        for item in proof["attempts"]:
            if item["matchesOriginalOfficialAndSina"] is True:
                path = safe_path(ROOT, item["source"])
                batch_digest = supplement["supplementalSeals"][path.parent.name]
                require(sha(path.parent / "manifest.json") == batch_digest
                        and sha(path) == item["responseSha256"]
                        and instant(item["requestTime"]) <= instant(OBSERVED),
                        f"{code}: supplemental source digest or time differs")
                verify_bundle(path.parent)
                locations.append(path)
        require(bool(locations), f"{code}: no sealed alternate Sohu window")
        origin = "supplemental"
    all_sources = []
    latest = None
    for path in locations:
        sources["sohu_" + code] = selected_quote(path, "sohu", code)
        sohu_meta = sources["sohu_" + code][1]
        sohu_start = parse_qs(urlsplit(sohu_meta["url"]).query)["start"][0]
        added, _, _, overlap = quote_extension(code, old, (DAY,), sources, anchor=ANCHOR,
                                             through=DAY, sohu_start=date.fromisoformat(sohu_start))
        latest = added[DAY]
        all_sources.append({
            "sohu": path.relative_to(ROOT).as_posix(),
            "unchangedOverlapDays": overlap,
            "rawSha256": {kind: sources[kind + "_" + code][1]["sha256"]
                          for kind in ("official", "sina", "sohu")},
        })
    return latest, {
        "priceSource": origin,
        "ohlcCny": [latest.open, latest.high, latest.low, latest.close],
        "volume": close_row["volume"],
        "catalogRows": 0,
        "intersectingOfficialRegisterRows": 0,
        "sourceRechecks": all_sources,
    }


def period_summary(rows):
    if not rows:
        return {"count": 0, "status": "insufficient_mature_windows"}
    deepest = min(rows, key=lambda row: row["max_drawdown"])
    worst = min(rows, key=lambda row: row["pnl"])
    return dict(**summarize(rows), maximumDrawdown=deepest["max_drawdown"],
                drawdownWindow=deepest, worstWindow=worst)


def account_check(rows, weights, bars, terminal_orders):
    for row in rows:
        holding_value = sum(row["units_" + code] * bars[code][row["date"]].close for code in weights)
        require(row["equity"] == row["cash"] + row["receivables"] + holding_value
                and Decimal(0) <= row["available_cash"] <= row["cash"], "Simulated account does not reconcile")
    end = rows[-1]
    return dict(checkedDays=len(rows), priorCloseAccount=rows[-2], finalAccount=end,
                commissionCny=sum((row["fee"] for row in terminal_orders), Decimal(0)),
                ordersOnMaturity=terminal_orders)


def compare_release(config, case, market, baseline):
    weights, capital, plays = plans_for(config, case, market["bars"], market["events"],
                                       market["halts"], market["instruments"])
    days = common_sessions(market["calendar"], market["bars"], market["windows"],
                           set().union(*weights.values()))
    require(days[0].isoformat() == baseline["firstSession"] and days[-2:] == (ANCHOR, DAY)
            and len(days) == baseline["sessionCount"] + 1 and weights == baseline["weights"],
            "Continuation neither preserves the date range nor uses the old allocations")
    sides = {}
    for name, play in plays.items():
        prior = {1: [], 2: []}
        current = {1: [], 2: []}
        added = {1: [], 2: []}
        for sessions, endpoints in entry_schedule(days):
            rows, orders = play(sessions)
            for outcome in measure_entry(rows, endpoints, capital):
                years = outcome["years"]
                path = rows[:endpoints[years] + 1]
                outcome.update(metrics(path))
                current[years].append(outcome)
                if outcome["end"] == DAY:
                    maturity_orders = [row for row in orders if row["day"] == DAY]
                    added[years].append({"outcome": outcome,
                                         "account": account_check(path, weights[name], market["bars"],
                                                                  maturity_orders)})
                else:
                    prior[years].append(outcome)
        sides[name] = {}
        for years in (1, 2):
            before = baseline["periods"][name][str(years)]
            require(json.loads(encode(period_summary(prior[years]))) == before,
                    f"{case['name']} {name} {years}: previous published results drifted")
            after = period_summary(current[years])
            metrics_delta = {field: after.get(field, 0) - before.get(field, 0)
                             for field in ("count", "profitable", "reached")}
            require(metrics_delta["count"] == len(added[years]),
                    "Maturity count does not reconcile to the added sessions")
            sides[name][years] = dict(before=before, after=after, change=metrics_delta, newWindows=added[years])
    for years in (1, 2):
        for period in ("before", "after"):
            require(sides["candidate"][years][period]["count"] == sides["reference"][years][period]["count"],
                    "Candidate and benchmark use different matured samples")
    return dict(name=case["name"], benchmark=case["against"], weights=weights,
                firstSession=days[0], through=days[-1], sessionCount=len(days), sides=sides)


def build():
    config, cases, market, prior = prior_inputs(DEFAULT_CAPTURES)
    require(prior["through"] == str(ANCHOR), "First-cohort evidence no longer uses the original cutoff")
    old = verified_object(BASELINE, BASELINE_SHA)
    supplement = verified_object(SUPPLEMENT, SUPPLEMENT_SHA)
    close = verify_close(ROOT, CLOSE, require_scheduled=True)
    register_folder = safe_path(ROOT, "data/snapshots/" + REGISTER)
    register = verify_registration(ROOT, register_folder, require_scheduled=True)
    require(close["receiptManifestSha256"] == CLOSE_SHA
            and register["receiptManifestSha256"] == REGISTER_SHA
            and instant(close["readyAt"]) < instant(register["readyAt"]) <= instant(OBSERVED)
            and register["registrationChecks"]["sseRegisterScope"] == "shanghai_funds",
            "Scheduled paired captures differ from the reviewed evidence")
    close_funds = read(CLOSE / "result.json")["checks"]
    (base, calendar, anchors, halts), audit, _ = admitted(register_folder)
    require(base.sessions[:-1] == market["calendar"] and base.sessions[-1] == DAY and calendar[-1] == DAY,
            "The admitted domestic calendar must append exactly December 11")
    require(audit["registration"]["receiptManifestSha256"] == REGISTER_SHA, "The anchor used another registration")
    for code in ("510300", "511010"):
        require(anchors[code].keys() == market["bars"][code].keys() | {DAY}
                and all(anchors[code][day] == row for day, row in market["bars"][code].items()),
                f"{code}: old benchmark prices drifted")
        market["bars"][code] = anchors[code]
        market["windows"][code] = (market["windows"][code][0], DAY)
    require([event for event in base.dividends if event.symbol in ("510300", "511010")]
            == [event for event in market["events"] if event.symbol in ("510300", "511010")],
            "The benchmark's corporate actions changed")
    require(not any((DAY, code) in halts for code in ("510300", "511010")), "A benchmark opening halt was introduced")
    market["calendar"] = base.sessions

    qualification, blocked, pairs = {}, {}, []
    baselines = {row["name"]: row for row in old["comparisons"]}
    for case in cases:
        code, = set(case["weights"]) & set(PILOT)
        try:
            quote, proof = candidate_day(code, market["bars"][code], close_funds[code], register, supplement)
        except (OSError, ValueError, KeyError, ArithmeticError) as error:
            blocked[code] = {"state": "blocked", "reason": str(error).replace(str(ROOT) + os.sep, "")}
            continue
        market["bars"][code] = {**market["bars"][code], DAY: quote}
        market["windows"][code] = (market["windows"][code][0], DAY)
        qualification[code] = proof
        pairs.append(compare_release(config, case, market, baselines[case["name"]]))
    return dict(scope="isolated_historical_research", oldThrough=ANCHOR, through=DAY, observedAt=OBSERVED,
                publishedVersionChanged=False, forwardAccountsChanged=False, actualExecutionVerified=False,
                independentlyCompleteIntradayCoverage=False, candidateEvidence=qualification, blocked=blocked,
                sourceSha256=dict(config=sha(CONFIG), oldComparison=BASELINE_SHA, scheduledClose=CLOSE_SHA,
                                  scheduledRegistration=REGISTER_SHA, supplemental=SUPPLEMENT_SHA),
                scheduledPair=dict(close=close["readyAt"], register=register["readyAt"]), pairs=pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write into a new local file")
    args = parser.parse_args()
    raw = encode(build()) + b"\n"
    if args.output is None:
        require(raw == (REPORT / "results.json").read_bytes(), "Reproduced report differs")
        print("December 11 candidate pairs verified")
    else:
        with args.output.open("xb") as stream:
            stream.write(raw)
