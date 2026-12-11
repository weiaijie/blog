"""Reproduce the dated SSE public block-trade comparison from the sealed responses."""
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1] / "src"))
from etf_research.publication import encoded, read, sha, verify_bundle

DAY = "2025-04-07"
SQL = "COMMON_SSE_XXPL_JYXXPL_DZJYXX_L_1"
SOURCE = "https://www.sse.com.cn/disclosure/diclosure/block/deal/dzjyxx/"
TARGET = "513100"
CONTROL = "513500"
PAGE_SIZE = 100
BATCH = ROOT / "capture"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def request_url(code):
    params = {
        "isPagination": "true",
        "pageHelp.pageSize": PAGE_SIZE,
        "pageHelp.pageNo": 1,
        "pageHelp.beginPage": 1,
        "pageHelp.cacheSize": 1,
        "pageHelp.endPage": 1,
        "sqlId": SQL,
        "stockId": code,
        "startDate": DAY,
        "endDate": DAY,
    }
    return "https://query.sse.com.cn/commonQuery.do?" + urlencode(params)


def checked_rows(receipt, name, code):
    url = request_url(code)
    path = BATCH / (name + ".body")
    requested = datetime.fromisoformat(receipt["requested_at_utc"])
    require(receipt["name"] == name and receipt["url"] == receipt["effective_url"] == url
            and receipt["referer"] == SOURCE and requested.utcoffset() is not None
            and receipt["status"] == 200 and receipt["exit_code"] == 0 and not receipt["error"]
            and sha(path) == receipt["sha256"] and path.stat().st_size == receipt["bytes"],
            f"Invalid request or response bytes: {name}")
    response = read(path)
    page = response["pageHelp"]
    rows = response["result"]
    require(response["sqlId"] == SQL
            and not any(response[key] for key in ("actionErrors", "actionMessages", "fieldErrors", "validateCode"))
            and page["pageNo"] == 1 and page["pageSize"] == PAGE_SIZE
            and page["pageCount"] == int(bool(rows)) and page["total"] == len(rows) <= PAGE_SIZE
            and page["data"] == rows and len(rows) == len({row["NUM"] for row in rows}),
            f"Incomplete or inconsistent pagination: {name}")
    require(all(row["tradedate"] == DAY and len(row["stockid"]) == 6 and row["stockid"].isascii()
                and row["stockid"].isdecimal() and (not code or row["stockid"] == code) for row in rows),
            f"Date or ticker mismatch: {name}")
    return rows


def reproduce():
    verify_bundle(BATCH)
    target, market, control = read(BATCH / "requests.json")
    targets = checked_rows(target, "nasdaq_target", TARGET)
    inventory = checked_rows(market, "complete_market", "")
    controls = checked_rows(control, "spx_control", CONTROL)
    require(not targets and len(inventory) == 26 and not any(row["stockid"] == TARGET for row in inventory),
            "The public target-day block disclosure differs")
    positive, = controls
    matched, = (row for row in inventory if row["stockid"] == CONTROL)
    require({k: v for k, v in positive.items() if k != "NUM"} ==
            {k: v for k, v in matched.items() if k != "NUM"},
            "The same-day ETF positive control disagrees with the complete list")
    price = Decimal(positive["tradeprice"])
    shares = Decimal(positive["tradeqty"]) * 10000
    amount = Decimal(positive["tradeamount"]) * 10000
    require(price > 0 and shares > 0 and shares == shares.to_integral_value() and price * shares == amount,
            "The positive-control price, quantity and amount do not reconcile")
    return dict(schemaVersion=1, marketDate=DAY, targetCode=TARGET, sourcePage=SOURCE,
                requestedAtUtc={r["name"]: r["requested_at_utc"] for r in (target, market, control)},
                receiptManifestSha256=sha(BATCH / "manifest.json"),
                marketPublicBlockRows=len(inventory), targetPublicBlockRows=len(targets),
                positiveControl=dict(code=CONTROL, disclosedBlockRows=len(controls), priceCny=str(price),
                                     shares=int(shares), amountCny=format(amount, "f")),
                scope="SSE public stock and fund block-deal disclosures by transaction date",
                authoritativeDayTurnoverCny=None, priorQuotedAmountDiscrepancyCny="0.40",
                dayPriceVolumeAdmission="blocked")


if __name__ == "__main__":
    sys.stdout.buffer.write(encoded(reproduce()))
