"""Account for the December 11 opening suspensions across all post-gap start dates."""
import argparse
from bisect import bisect_left
from datetime import date
from decimal import Decimal
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
import build_etf_nasdaq_scope as nasdaq
from compare_three_markets import anniversary
from etf_expansion_replay import plans_for
from etf_research.policy_events import instant
from etf_research.publication import read, sha
from interactive_backtest import encode

COHORT = ROOT / "reports/2026-12-12-next-cohort-dec11"
EXPECTED = "8b274818872dabd0437c57a4d80a3ac06fd2e040f624d21169a8c13c6d3bd0e7"
DAY = date(2026, 12, 11)
CODES = {"candidate": "513100", "reference": "513500"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inputs():
    source = run_path(str(COHORT / "reproduce.py"))
    require(sha(COHORT / "results.json") == EXPECTED, "Expected the sealed December 11 study")
    report = read(COHORT / "results.json")
    require(report["nasdaq"]["fullHistory"] == "blocked" and report["nasdaq"]["postGap"]["status"] == "continued",
            "Expected the post-gap scope only")
    register = ROOT / "data/snapshots" / source["REGISTER"]
    config, market, _ = source["checked_market"](ROOT / source["BASE"], register)
    earlier = market["calendar"][:-1]
    bars, old_price, conflicts = nasdaq.scoped_prices(earlier)
    history, dividends, opening = nasdaq.candidate_inputs(old_price, nasdaq.scoped_notices(), frozenset(earlier))
    require(history == (nasdaq.START, earlier[-1]) and str(nasdaq.GAP) in conflicts, "Unexpected Nasdaq scope")
    code = CODES["candidate"]
    closing = read(source["CLOSE"] / "result.json")["checks"][code]
    supplement = source["checked"](source["SUPPLEMENT"], source["SUPPLEMENT_SHA"])
    new_bar, proof = source["last_quote"](code, bars, closing, supplement, instant(report["inputsAsOf"]),
                                          old_price["liquidity"], market["calendar"])
    archived = report["candidateEvidence"][code]
    require(all(encode(archived[k]) == encode(v) for k, v in proof.items())
            and archived["openingHaltUntil"] == "10:30" and archived["intersectingOfficialRegisterRows"] == 1,
            "Nasdaq quote or opening suspension differs")
    market["bars"][code] = {**bars, DAY: new_bar}
    market["events"].extend(dividends)
    market["halts"].update(opening | {(DAY, code)})
    for c in CODES.values():
        require((DAY, c) in market["halts"], f"Missing documented halt for {c}")
    market["instruments"][code] = nasdaq.InstrumentRules(100, Decimal(".001"), False)
    days = tuple(d for d in market["calendar"] if nasdaq.START <= d <= DAY)
    require(len(days) == report["nasdaq"]["postGap"]["sessionCount"] == 410, "Common calendar changed")
    case, = [c for c in config["comparisons"] if c["name"] == "nasdaq_100"]
    return days, market, config, case


def trade_parts(orders, bars):
    gross = slip = fees = Decimal(0)
    for order in orders:
        signed = order["filled"] * (1 if order["side"] == "buy" else -1)
        close = bars[order["symbol"]][DAY].close
        gross += signed * (close - order["open"])
        slip += signed * (order["modeled_price"] - order["open"])
        fees += order["fee"]
    return {"priceMoveCny": gross, "slippageCostCny": slip, "commissionCny": fees}


def affected_account(sessions, actual_play, relaxed_play, code, bars):
    actual, a_orders = actual_play(sessions)
    relaxed, r_orders = relaxed_play(sessions)
    require(actual[:-1] == relaxed[:-1] and [o for o in a_orders if o["day"] < DAY] ==
            [o for o in r_orders if o["day"] < DAY], "Counterfactual changed the preceding path")
    current = [o for o in a_orders if o["day"] == DAY]
    allowed = [o for o in r_orders if o["day"] == DAY]
    orders = [o for o in current if o["symbol"] == code and o["reason"] == "opening_halt"]
    if not orders:
        require(actual[-1] == relaxed[-1] and current == allowed, "Run diverged without a blocked order")
        return None
    require(all(o["filled"] == 0 and o["fee"] == 0 for o in orders), "Halted order shows a fill")
    kept = trade_parts(current, bars)
    alternate = trade_parts(allowed, bars)
    differences = {k: alternate[k] - kept[k] for k in kept}
    edge = relaxed[-1]["equity"] - actual[-1]["equity"]
    require(edge == differences["priceMoveCny"] - differences["slippageCostCny"] - differences["commissionCny"],
            "Conditional equity difference does not reconcile")
    return dict(start=sessions[0], symbol=code, actualClose=actual[-1], conditionalClose=relaxed[-1],
                actualOrders=current, conditionalOrders=allowed, blockedRequested=sum(o["requested"] for o in orders),
                conditionalMinusActualCny=edge, componentsConditionalMinusActual=differences)


def calculate():
    days, market, config, case = inputs()
    actual_halts = market["halts"]
    checks = {(DAY, code) for code in CODES.values()}
    plans = []
    for halts in (actual_halts, actual_halts - checks):
        _, _, plays = plans_for(config, case, market["bars"], market["events"], halts, market["instruments"])
        plans.append(plays)
    status_counts = {years: dict(closedBefore=0, matureOnDay=0, stillOpen=0) for years in (1, 2)}
    affected = {side: [] for side in CODES}
    for i, start in enumerate(days):
        maturity = {}
        for years, counts in status_counts.items():
            end_index = bisect_left(days, anniversary(start, years))
            status = "stillOpen" if end_index == len(days) else (
                "matureOnDay" if days[end_index] == DAY else "closedBefore")
            counts[status] += 1
            maturity[str(years)] = status
        for side, code in CODES.items():
            row = affected_account(days[i:], plans[0][side], plans[1][side], code, market["bars"])
            if row:
                affected[side].append(dict(row, horizonStatus=maturity))
    return dict(through=DAY, fromDay=days[0], starts=len(days), capitalCny=config["capitalCny"],
                scope="post_gap_starts_only", matchedStudySha256=EXPECTED, horizonCounts=status_counts,
                affected=affected, actualExecutionVerified=False, resumeFillAt1030=None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write a new independent artifact")
    args = parser.parse_args()
    payload = encode(calculate()) + b"\n"
    if args.output:
        with args.output.open("xb") as stream:
            stream.write(payload)
    else:
        require(payload == (HERE / "results.json").read_bytes(), "Halt attribution differs")
    print("Reconciled the real and conditional ledgers for every eligible start on both sides.")
