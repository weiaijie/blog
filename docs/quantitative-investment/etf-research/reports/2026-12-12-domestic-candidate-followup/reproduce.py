"""Reconcile publisher-provided minute buckets with already sealed 510500 day bars."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parent
SYMBOL = "510500"
THROUGH = "20261210"
DAILY = "data/snapshots/20261211T072758Z-expansion-history-20261210/official_510500.body"
DAILY_SHA = "6ebec3153a1fe1ebe48a86defeda7c4c4c57050ee5d8d348905fe6fbf18d8ff8"
LIQUIDITY = "reports/2026-12-11-expansion-prices/prices.json"
LIQUIDITY_SHA = "00635370617dbfdb8349f29ffe04139de53f04bb3ffdf60874922e36e3627f83"
RECEIPTS = {
    "minute-requests.json": "4627bb5540f1696cb9c8a655c07c4a91f36984af285d0cd2258fdae5a7dd7a83",
    "tail-requests.json": "8ab9b5c8fd5a637ce1ae3c024cff6d76417c97440fb4e021ce8314ee0c0c84e4",
}
DATES = {"quarter_end": "20260930", "cutoff": THROUGH, "later": "20261211"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verified_json(path, digest, size=None):
    body = path.read_bytes()
    require(sha256(body).hexdigest() == digest and (size is None or len(body) == size),
            f"Source bytes differ: {path.name}")
    return json.loads(body, parse_float=Decimal)


def compact_date(value):
    return datetime.strptime(value, "%Y%m%d").date().isoformat()


def rows_from_receipts(filename, raw):
    receipts = verified_json(ROOT / filename, RECEIPTS[filename])
    result, received = {}, []
    for row in receipts:
        name = row["name"]
        began = datetime.fromisoformat(row["start"])
        ended = datetime.fromisoformat(row["received"])
        require(began.utcoffset() is not None and ended.utcoffset() is not None and began <= ended,
                f"Actual receipt clock is invalid: {name}")
        require(row["status"] == 200 and row["finalUrl"] == row["url"] and "/mink/" + SYMBOL + "?" in row["url"],
                f"Unexpected response target: {name}")
        value = verified_json(raw / f"{name}.body", row["sha256"], row["bytes"])
        require(value["code"] == SYMBOL and len(value["kline"]) == value["end"] - value["begin"],
                f"Invalid page or security: {name}")
        result[name] = value
        received.append(ended)
    return result, max(received)


def metrics(rows):
    return [rows[0][2], max(row[5] for row in rows), min(row[6] for row in rows), rows[-1][3],
            sum(row[4] for row in rows), sum(row[7] for row in rows)]


def split_dates(rows):
    result = defaultdict(list)
    for row in rows:
        stamp, unused, opening, close, qty, high, low, amount = row
        require(unused is None and type(qty) is int and qty >= 0 and type(amount) is int and amount >= 0
                and low <= min(opening, close) <= max(opening, close) <= high,
                "Invalid public minute mark, volume or amount")
        result[str(stamp)[:8]].append(row)
    return result


def first_bucket_summary(days):
    ratios = [Decimal(rows[0][4]) * 100 / sum(row[4] for row in rows) for rows in days.values()]
    volume = min((rows[0][4], day) for day, rows in days.items())
    return {
        "days": len(days),
        "first": compact_date(min(days)),
        "last": compact_date(max(days)),
        "openingFirst15MinMinimumShares": volume[0],
        "openingFirst15MinMinimumSharesDay": compact_date(volume[1]),
        "openingFirst15MinMedianShares": median(Decimal(rows[0][4]) for rows in days.values()),
        "openingFirst15MinMedianTurnoverCny": median(Decimal(rows[0][7]) for rows in days.values()),
        "openingFirst15MinMedianDailyVolumeSharePct": median(ratios),
    }


def reproduce(project, primary, terminal):
    first, first_ready = rows_from_receipts("minute-requests.json", primary)
    tails, end_ready = rows_from_receipts("tail-requests.json", terminal)
    daydata = verified_json(project / DAILY, DAILY_SHA)
    require(daydata["code"] == SYMBOL, "Wrong archived day series")
    daily = {str(row[0]): row[1:] for row in daydata["kline"]}
    gate = verified_json(project / LIQUIDITY, LIQUIDITY_SHA)["funds"][SYMBOL]["liquidity"]
    require(gate["passed"] and gate["days"] == 60, "The closed liquidity sample differs")

    history = first["public_history_15m"]
    groups = split_dates(history["kline"])
    require(history["total"] == 4000 and len(groups) == 250, "Unexpected public period coverage")
    require(list(groups) == sorted(groups) and list(groups) == [day for day in daily if min(groups) <= day <= max(groups)],
            "Missing, additional or reordered period date")
    for day, rows in groups.items():
        expected = ("0945", "1000", "1015", "1030", "1045", "1100", "1115", "1130",
                    "1315", "1330", "1345", "1400", "1415", "1430", "1445", "1500")
        require(tuple(str(row[0])[8:12] for row in rows) == expected and metrics(rows) == daily[day],
                f"Period prices, amounts or shares differ on {day}")

    coverage = {day: rows for day, rows in groups.items() if day <= THROUGH}
    require(len(coverage) == 249, "Unexpected candidate-date coverage")
    liquidity_dates = {key.replace("-", ""): Decimal(value) for key, value in gate["verifiedDailyAmountCny"].items()}
    require(len(liquidity_dates) == 60 and set(liquidity_dates) <= coverage.keys()
            and all(daily[day][-1] == amount for day, amount in liquidity_dates.items()),
            "Minute comparison does not span the sealed 60-session threshold sample")
    selected = {day: rows for day, rows in coverage.items() if day in liquidity_dates}

    checks = {}
    for key, day in DATES.items():
        body, tail = first[key + "_1m"], tails[key + "_tail"]
        require((body["total"], body["begin"], body["end"]) == (241, 0, 240)
                and (tail["total"], tail["begin"], tail["end"]) == (241, 240, 241), "Unexpected minute page bounds")
        combined = body["kline"] + tail["kline"]
        date_groups = split_dates(combined)
        stamps = [row[0] for row in combined]
        require(set(date_groups) == {day} and stamps == sorted(set(stamps)) and
                stamps[0] == int(day + "093000") and stamps[-1] == int(day + "150000"), "Unexpected minute scope")
        require(metrics(combined) == daily[day], "Minute totals do not match the archived day")
        # Compare the time-bucket's volume and turnover directly using the origin labels.
        opening15 = groups[day][0]
        require(stamps[15] == int(day + "094500") and metrics(combined[:16]) ==
                [opening15[2], opening15[5], opening15[6], opening15[3], opening15[4], opening15[7]],
                "The first fifteen-minute bucket differs from the minute records")
        after = tail["kline"][0]
        checks[compact_date(day)] = {
            "insideCandidateWindow": day <= THROUGH,
            "returnedWithoutTerminalPage": len(body["kline"]),
            "completeMarks": len(combined), "terminalLocalTime": "15:00:00",
            "terminalShares": after[4], "terminalTurnoverCny": after[7],
            "opening0930BucketShares": combined[0][4], "opening0930BucketTurnoverCny": combined[0][7],
            "opening0945BucketShares": opening15[4], "opening0945BucketTurnoverCny": opening15[7],
            "wholeDayShares": daily[day][-2], "wholeDayTurnoverCny": daily[day][-1],
        }
    return {
        "schemaVersion": 1, "security": SYMBOL, "candidateCutoff": compact_date(THROUGH),
        "sourceReceivedAt": max(first_ready, end_ready).isoformat(),
        "samePublisherMatchedSessions": len(groups),
        "fifteenMinuteMatchedCoverage": first_bucket_summary(coverage),
        "registeredLiquiditySample": first_bucket_summary(selected),
        "dailySourceSha256": DAILY_SHA, "liquidityReportSha256": LIQUIDITY_SHA,
        "minutePaginationControls": checks,
        "independentIntradayHaltCensus": None, "orderFillableShares": None,
        "intradayPublisherCount": 1, "admissionChanged": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primary", type=Path, required=True)
    parser.add_argument("--tail", type=Path, required=True)
    parser.add_argument("--project", type=Path, default=ROOT.parents[1])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    outcome = reproduce(args.project, args.primary, args.tail)
    if args.check:
        saved = json.loads((ROOT / "results.json").read_bytes())
        verified = datetime.fromisoformat(saved.pop("verifiedAt"))
        require(verified >= datetime.fromisoformat(outcome["sourceReceivedAt"]), "Verification predates raw requests")
        reproduced = json.loads(json.dumps(outcome, default=str))
        require(saved == reproduced, "Stored result differs")
        print(json.dumps({"status": "verified", "sessions": outcome["samePublisherMatchedSessions"]}))
    else:
        outcome["verifiedAt"] = datetime.now(timezone.utc).isoformat()
        print(json.dumps(outcome, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
