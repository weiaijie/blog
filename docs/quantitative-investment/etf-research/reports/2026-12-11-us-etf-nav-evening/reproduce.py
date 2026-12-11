"""Rebuild the evening 513100 NAV update from archived responses."""

import hashlib
import json
from datetime import datetime
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
EARLIER = ROOT.parent / "2026-12-11-us-etf-nav-public-chronology"
DAY = "2026-12-10"
TARGET = "2026-12-11"
RAW_VERIFICATION_CLOCK = "2026-12-11T12:21:11.0947649+00:00"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def batch(folder):
    requests_path = folder / "requests.json"
    manifest = read(folder / "manifest.json")
    require(digest(requests_path.read_bytes()) == manifest["requests.json"], f"Requests changed: {folder.name}")
    source = {row["name"]: row for row in read(requests_path)}
    bodies = {}
    for path in sorted(folder.glob("*.body")):
        row = source[path.stem]
        raw = path.read_bytes()
        require(row["httpStatus"] == 200 and row["exitCode"] == 0, f"Failed receipt: {path.name}")
        require(row["bytes"] == len(raw) and row["sha256"] == digest(raw) == manifest[path.name], f"Invalid body: {path.name}")
        bodies[path.stem] = json.loads(raw)
    return source, bodies


def official_rows(payload, code):
    rows = payload["aaData"]
    require(payload["iTotalRecords"] == len(rows), f"Incomplete official response: {code}")
    require(all(row["code"] == code for row in rows), f"Incorrect fund identity: {code}")
    return {row["valuationDate"]: row["shareNetValue"] for row in rows}


def vendor_rows(payload):
    return {row["FSRQ"]: row["DWJZ"] for row in payload["Data"]["LSJZList"]}


def verified_by():
    stamp, offset = RAW_VERIFICATION_CLOCK.split("+")
    whole_seconds, fraction = stamp.split(".")
    microseconds = Decimal("0." + fraction).quantize(Decimal("0.000001"), rounding=ROUND_CEILING)
    return f"{whole_seconds}.{str(microseconds).split('.')[1]}+{offset}"


def reproduce():
    current, broad = batch(ROOT / "capture01")
    exact, singles = batch(ROOT / "capture02")
    earlier_name = "csrc-nav-513100-10-10"
    earlier_receipt = next(row for row in read(EARLIER / "receipts.json") if row["name"] == earlier_name)
    with ZipFile(EARLIER / "raw.zip") as earlier_archive:
        earlier_body = earlier_archive.read(earlier_name + ".raw")
    require(digest(earlier_body) == earlier_receipt["sha256"], "Earlier exact response changed")
    require(official_rows(json.loads(earlier_body), "513100") == {}, "Earlier query was not empty")
    require(earlier_receipt["url"] == exact["csrc_nav_513100_10_10"]["url"], "Exact query parameters changed")
    official = official_rows(broad["csrc_fund_513100"], "513100")
    nav = official[DAY]
    require(nav == vendor_rows(broad["eastmoney_history_513100"])[DAY], "NASDAQ NAV mismatch")
    require(official_rows(singles["csrc_nav_513100_10_10"], "513100") == {DAY: nav}, "Exact NASDAQ value mismatch")
    market_time = broad["csrc_fund_513100"]["aaData"][0]
    recv_fields = ("importDatetime", "reportSendDate", "uploadDate", "uploadDatetime")
    require(not any(market_time[field] for field in recv_fields), "Issuer submission timestamps now present")
    require(market_time["uploadInfoDetail"]["createTime"] is None, "Issuer upload timestamp now present")
    manager = {date: value for record in broad["bosera_fund_nav"]["data"]["resultList"] for date, value in record.items()}
    require(manager[DAY.replace("-", "")] == vendor_rows(broad["eastmoney_history_513500"])[DAY] == "2.2338", "S&P NAV mismatch")
    require(official_rows(singles["csrc_nav_513500_10_10"], "513500") == {}, "S&P registry result changed")
    for code in ("513100", "513500"):
        require(TARGET not in official_rows(broad[f"csrc_fund_{code}"], code), f"Unexpected same-day NAV: {code}")
        require(TARGET not in vendor_rows(broad[f"eastmoney_history_{code}"]), f"Unexpected vendor same-day NAV: {code}")
        require(official_rows(singles[f"csrc_nav_{code}_11_11"], code) == {}, f"Unexpected exact same-day NAV: {code}")
    require(TARGET.replace("-", "") not in manager, "Unexpected manager same-day NAV")
    require(official_rows(broad["csrc_fund_511010"], "511010")[TARGET] == "141.926", "Domestic control changed")
    observed = current["csrc_fund_513100"]["receivedAtUtc"]
    matched = current["eastmoney_history_513100"]["receivedAtUtc"]
    confirmed = verified_by()
    require(
        datetime.fromisoformat(earlier_receipt["receivedAt"]) < min(datetime.fromisoformat(observed), datetime.fromisoformat(matched))
        and max(datetime.fromisoformat(observed), datetime.fromisoformat(matched)) < datetime.fromisoformat(confirmed),
        "Evidence timestamps out of order",
    )
    return {
        "tradingDay": DAY,
        "availableBy": confirmed,
        "funds": {"513100": {"valueCny": nav, "observedAt": observed, "previousEmptyAt": earlier_receipt["receivedAt"],
                            "independentMatch": True}},
    }


if __name__ == "__main__":
    reconstructed = reproduce()
    expected = json.dumps(reconstructed, ensure_ascii=False, indent=2) + "\n"
    require((ROOT / "nav.json").read_bytes() == expected.encode("utf-8"), "Frozen output bytes different")
    nav = Decimal(reconstructed["funds"]["513100"]["valueCny"])
    close = Decimal(read(EARLIER / "observations.json")["quotes"]["513100"][DAY]["closeCny"])
    premium = ((close / nav - Decimal(1)) * 100).quantize(Decimal("0.000001"))
    print(f"PASS: 513100 {DAY} NAV {nav}, close difference {close - nav} CNY, retrospective premium {premium}%")
