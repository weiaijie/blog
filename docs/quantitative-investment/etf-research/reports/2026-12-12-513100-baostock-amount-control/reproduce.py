"""Verify the BaoStock response precision against the preceding source evidence."""
import argparse
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PRICES = ("open", "high", "low", "close")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_json(path, expected_hash, length=None):
    raw = (ROOT / path).read_bytes()
    require(sha256(raw).hexdigest() == expected_hash, f"SHA256 differs: {path}")
    if length is not None:
        require(len(raw) == length, f"Length differs: {path}")
    return json.loads(raw)


def reproduce(evidence):
    prior = evidence["priorComparisons"]
    original = checked_json(prior["path"], prior["sha256"])
    original_rows = {(row["code"], row["day"]): row for row in original["comparisons"]}
    comparison = []
    market = {}
    for receipt in evidence["requests"]:
        require(receipt["errorCode"] == "0" and
                datetime.fromisoformat(receipt["observedAt"]) >= datetime.fromisoformat(receipt["requestedAt"]),
                "Incorrect data receipt")
        segment = receipt["payload"]
        body = checked_json(segment["path"], segment["payloadSha256"], segment["payloadBytes"])
        rows = [dict(zip(receipt["fieldNames"], r, strict=True)) for r in body["record"]]
        require(len(rows) == receipt["rowsReturned"] == segment["rows"], "Reply size differs")
        require(all(row["adjustflag"] == "3" for row in rows), "Expected unadjusted bars")
        amounts = [row["amount"] for row in rows if row["amount"]]
        non_integers = sum(Decimal(a) % 1 != 0 for a in amounts)
        zero_display = sum(a.endswith(".0000") for a in amounts)
        require((len(rows) - len(amounts), non_integers, zero_display)
                == (segment["missingAmountRows"], segment["nonIntegerAmountRows"], segment["exactFourZeroDecimalRows"]),
                "Recorded amount precision differs")

        if receipt["function"] == "query_daily_history_k_ETF":
            require(all(r["date"] == evidence["targetDay"] for r in rows), "Full-day ETF report leaked another date")
            market = {r["code"]: r for r in rows}
            require(len(market) == len(rows) == 1117 and non_integers == 0 and zero_display == 1117,
                    "Full-day ETF scope differs")
            continue

        require(receipt["function"] == "query_history_k_data_plus", "Unexpected function")
        args = receipt["arguments"]
        for row in rows:
            day, code = row["date"], row["code"]
            require(code == args["code"] and args["start_date"] <= day <= args["end_date"],
                    "Single-fund series leaked another code or date")
            existing = original_rows[(code.split(".")[1], day)]
            require(all(Decimal(row[field]) == Decimal(existing[field]) for field in PRICES)
                    and int(row["volume"]) == existing["volume"] and Decimal(row["amount"]) == Decimal(existing["ssePublicAmountCny"]),
                    "BaoStock differs from the archived public SSE observation")
            gap = Decimal(existing["ftAmountCny"]) - Decimal(row["amount"])
            detail = {"code": existing["code"], "day": day, "volumeShares": int(row["volume"]),
                      "baoAmountCny": row["amount"], "ssePublicAmountCny": existing["ssePublicAmountCny"],
                      "ftFineAmountCny": existing["ftAmountCny"], "ftMinusBaoCny": str(gap)}
            comparison.append(detail)

    require(len({(r["code"], r["day"]) for r in comparison}) == len(comparison) == 8,
            "Expected eight independent code-date rows within the fixed queries")
    for code in ("513100", "510300"):
        market_row = market[f"sh.{code}"]
        match = next(r for r in comparison if r["code"] == code and r["day"] == evidence["targetDay"])
        require(market_row["amount"] == match["baoAmountCny"] and int(market_row["volume"]) == match["volumeShares"],
                f"Two BaoStock interfaces disagree for {code}")
    target = next(r for r in comparison if r["code"] == evidence["code"] and r["day"] == evidence["targetDay"])
    require(target["ftMinusBaoCny"] == "0.4000", "Original amount gap differs")
    require(evidence["target"]["amountFromUnroundedExchangeSource"] is None
            and evidence["target"]["officialIntegerConversion"] is None
            and evidence["target"]["frozenAdmission"] == original["frozenAdmission"] == "blocked"
            and evidence["target"]["baoMethodsRepresentDistinctProviders"] is False
            and evidence["researchAdmissionChanged"] is False, "Original admission or source scope changed")
    return comparison


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.parse_args()
    evidence = json.loads((ROOT / "evidence.json").read_bytes())
    require(reproduce(evidence) == evidence["comparesDistinctDates"], "Comparison differs from stored results")
    print("BaoStock four payloads, 8 comparison rows and 1117 target-day ETF amounts verified")
