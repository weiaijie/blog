#!/usr/bin/env python3
"""Verify 159920 product rules and the separately archived close-time evidence."""

import argparse
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent


def require(condition, description):
    if not condition:
        raise ValueError(description)


def checked_bytes(path, record):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == record["sha256"], f"SHA256 mismatch for {path.name}")
    if "byteLength" in record:
        require(len(raw) == record["byteLength"], f"Byte count mismatch for {path.name}")
    return raw


def pct_change(price, mark):
    change = (Decimal(price) / Decimal(mark) - 1) * 100
    return str(change.quantize(Decimal("0.000001")))


def parse_time(value):
    return datetime.fromisoformat(value)


def verify_close(evidence):
    day = evidence["valuationDay"]
    fund = evidence["fund"]
    observed = evidence["close"]
    sources = {
        key: json.loads(checked_bytes(HERE / row["path"], row))
        for key, row in evidence["marketSources"].items()
    }
    quote = sources["minutes"]["quotes"][fund][day]
    minute = quote["nativeMinuteAt1500"]
    nav = sources["eveningNav"]
    nav_row = nav["funds"][fund]
    rates = {
        parse_time(row["referenceAt"]).strftime("%H:%M"): row
        for row in sources["cfets"]["rates"]
        if row["day"] == day and row["currency"] == "HKD"
    }
    expected = {
        "marketMinute": minute["labelledMinute"],
        "marketCny": minute["priceCny"],
        "minuteIopvCny": minute["minuteIopvCny"],
        "marketVsMinuteIopvPct": pct_change(minute["priceCny"], minute["minuteIopvCny"]),
        "minuteEvidenceReceivedAt": minute["receivedAt"],
        "dailyVendorIopvCny": quote["dailyIopvCny"],
        "iopvFirstDisseminationAt": minute["iopvDisseminationSecond"],
        "latestPublishedNavAt1500Cny": quote["latestPublicNavAt1500Cny"],
        "sameDayNavFirstPublicationAt": quote["firstNavPublishedAt"],
        "pcfPreviousValuationDay": quote["pcf"]["valuationDay"],
        "pcfPreviousValuationNavCny": quote["pcf"]["unitNavCny"],
        "pcfExchangeLastModifiedAt": quote["pcf"]["exchangeFileLastModifiedAt"],
        "pcfFirstPublicationAt": quote["pcf"]["firstPublicAt"],
        "sameDayNavCny": nav_row["valueCny"],
        "sameDayNavManagerAbsentAt": nav_row["previousEmptyAt"],
        "sameDayNavManagerObservedAt": nav_row["observedAt"],
        "sameDayNavIndependentlyVerifiedBy": nav["availableBy"],
        "marketVsLaterNavPct": pct_change(minute["priceCny"], nav_row["valueCny"]),
        "hkdCnyCentralParity": rates["09:15"]["cnyPerUnit"],
        "hkdCnyReferenceAt1500": rates["15:00"]["cnyPerUnit"],
        "hkdCnyReferenceAt1600": rates["16:00"]["cnyPerUnit"],
    }
    require(observed == expected, "Archived close inputs and calculated differences do not match")
    require(nav["tradingDay"] == day and nav_row["independentMatch"], "Same-date NAV check incomplete")
    require(rates["09:15"]["kind"] == "central_parity", "Official parity scope changed")
    require(
        all(rates[time]["kind"] == "domestic_reference" for time in ("15:00", "16:00")),
        "Market reference scope changed",
    )
    require(
        parse_time(observed["marketMinute"])
        < parse_time(observed["sameDayNavManagerAbsentAt"])
        < parse_time(observed["sameDayNavManagerObservedAt"])
        < parse_time(observed["sameDayNavIndependentlyVerifiedBy"])
        < parse_time(evidence["checkedAt"]),
        "NAV readback chronology mismatch",
    )
    for field in (
        "iopvFirstDisseminationAt",
        "latestPublishedNavAt1500Cny",
        "sameDayNavFirstPublicationAt",
        "pcfFirstPublicationAt",
    ):
        require(observed[field] is None, f"{field} requires separate time evidence")
    rules = evidence["rules"]
    require(rules["iopv"]["decimals"] == minute["displayDigits"] == 3, "IOPV precision mismatch")
    require(rules["officialNav"]["decimals"] == 4, "NAV precision mismatch")
    for scope in ("iopv", "officialNav"):
        require(rules[scope]["actualFx"] is None, f"{scope} has no day-specific FX ledger")


def verify_receipts(evidence):
    checked_at = parse_time(evidence["checkedAt"])
    for name, record in evidence["documents"].items():
        require(record["status"] == 200 and record["byteLength"] > 0, f"Invalid response for {name}")
        require(
            parse_time(record["requestedAt"]) <= parse_time(record["observedAt"]) <= checked_at,
            f"Response after verification for {name}",
        )
        require(re.fullmatch("[0-9a-f]{64}", record["sha256"]) is not None, f"Invalid hash for {name}")


def verify_prospectuses(folder, evidence):
    from pypdf import PdfReader

    markers = {
        1: ("2026年7月20日公告", "华夏基金管理有限公司"),
        3: ("修订内容自2026年7月20日起生效",),
        37: ("159920", "实时汇率公允价", "保留小数点后3位"),
        41: ("当日收市后计算", "T+1日公告", "T-1日基金份额净值"),
        45: ("T日现金差额在T+1日的申购赎回清单中公告", "T日收盘价", "人民币对港币的汇率中间价"),
        51: ("估值日其所在证券交易所的收盘价",),
        52: ("最新公布的人民币汇率中间价", "与基金托管人商定"),
        53: ("精确到0.0001元人民币",),
        58: ("不晚于每个工作日的次日",),
    }
    for name in ("prospectus.pdf", "issuer-prospectus.pdf"):
        path = folder / name
        checked_bytes(path, evidence["documents"][name])
        reader = PdfReader(path)
        require(len(reader.pages) == 115, f"PDF page count mismatch for {name}")
        for page, terms in markers.items():
            content = re.sub(r"\s+", "", reader.pages[page - 1].extract_text())
            require(all(term in content for term in terms), f"Clause mismatch in {name}, page {page}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--raw-dir", type=Path)
    args = parser.parse_args()
    evidence = json.loads((HERE / "evidence.json").read_text(encoding="utf-8"))
    verify_receipts(evidence)
    verify_close(evidence)
    if args.raw_dir is not None:
        verify_prospectuses(args.raw_dir, evidence)
    print("PASS: 159920 close, IOPV, later NAV, FX and chronology",
          "+ two official prospectuses" if args.raw_dir is not None else "")


if __name__ == "__main__":
    main()
