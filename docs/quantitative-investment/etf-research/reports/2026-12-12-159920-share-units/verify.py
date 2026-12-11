#!/usr/bin/env python3
"""Check exact SZSE workbook shares against rounded website rows and the issuer."""

import argparse
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NS = {"sheet": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def verified_file(path, record):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == record["sha256"], f"{path.name} SHA256 mismatch")
    if "bytes" in record:
        require(len(raw) == record["bytes"], f"{path.name} size mismatch")
    return raw


def workbook_shares(file_path, day, fund):
    with ZipFile(file_path) as workbook:
        sheet = ElementTree.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
    cells = {
        cell.attrib["r"]: cell.findtext("sheet:is/sheet:t", namespaces=NS).strip()
        for cell in sheet.findall(".//sheet:c", NS)
    }
    require(len(cells) == 8, f"{file_path.name} must have headings and one data row")
    require(cells["A2"] == day and cells["B2"] == fund, f"{file_path.name} date or fund mismatch")
    require(cells["D1"] == "基金规模(份)", f"{file_path.name} must state share units")
    return Decimal(cells["D2"])


def check(evidence, check_pdf=False):
    quarter = evidence["officialQuarter"]
    verify_at = datetime.fromisoformat(evidence["checkedAt"])
    quarter_bytes = verified_file(ROOT / quarter["path"], quarter)
    if check_pdf:
        from io import BytesIO
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(quarter_bytes))
        require("9 月 30 日" in reader.pages[0].extract_text(), "Quarter PDF reporting date differs")
        page = reader.pages[quarter["page"] - 1].extract_text()
        exact = f"{int(quarter['shares']):,}"
        require(evidence["fund"] in page and exact in page, "Quarter PDF share comparator differs")

    report = evidence["priorWeb"]
    prior_web = json.loads(verified_file(ROOT / report["path"], report))["szseScale"]
    require(prior_web["code"] == evidence["fund"], "Prior website record was for another fund")
    receipts = evidence["source"]
    for name, record in receipts.items():
        started = datetime.fromisoformat(record["requestedAt"])
        ended = datetime.fromisoformat(record["observedAt"])
        require(started <= ended <= verify_at, f"Response clock mismatch in {name}")
    for name in ("sep30-export.xls", "dec11-export.xls"):
        require(receipts[name]["status"] == 404, f"Invalid export trial status for {name}")
    require("CERTIFICATE_VERIFY_FAILED" in receipts["fund-quarter.pdf"]["error"], "Issuer access trial mismatch")

    web_file = "sep30-daily.json"
    web = json.loads(verified_file(HERE / "raw" / web_file, receipts[web_file]))[0]
    sep = web["data"][0]
    require(sep["size_date"] == quarter["valuationDay"], "Quarter website date mismatch")
    require(sep["fund_code"] == evidence["fund"], "Quarter website fund mismatch")
    require("T+1日早间" in web["metadata"]["footer"], "Clearing publication rule differs")
    require("(万份)" in web["metadata"]["cols"]["current_size"], "Wrong website share units")
    by_day = {
        "2026-09-30": ("sep30.xlsx", Decimal(sep["current_size"].replace(",", "")) * 10000),
        "2026-12-10": ("dec10.xlsx", Decimal(prior_web["priorShares"])),
        "2026-12-11": ("dec11.xlsx", Decimal(prior_web["provisionalShares"])),
    }
    exact = {}
    display_unit = Decimal(report["sharesPerDisplayedUnit"])
    for day, (file_name, web_shares) in by_day.items():
        path = HERE / "raw" / file_name
        require(receipts[file_name]["status"] == 200, f"Failed workbook request for {day}")
        verified_file(path, receipts[file_name])
        shares = workbook_shares(path, day, evidence["fund"])
        exact[day] = shares
        row = {
            "exportShares": format(shares, ".0f"),
            "webTenThousandShares": format(web_shares / display_unit, ".2f"),
            "webConvertedShares": format(web_shares, ".0f"),
            "exportMinusWebShares": format(shares - web_shares, ".0f"),
        }
        require(row == evidence["byDate"][day], f"Incorrect per-date share figures for {day}")
    require(exact[quarter["valuationDay"]] == Decimal(quarter["shares"]), "Issuer quarter shares differ")
    require(
        exact[evidence["targetDay"]] - exact["2026-12-10"] == Decimal(evidence["lastTwoDatesShareChange"]),
        "Incorrect day-over-day change",
    )
    require(prior_web["currentClearedShares"] is None, "Official final clearing needs independent review")
    for key in ("finalClearingShares", "finalClearingReadyAt", "firstPublicAt"):
        require(evidence[key] is None, f"{key} needs independent time or settlement evidence")
    require(evidence["researchAdmissionChanged"] is False, "Registry must stay independent")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--quarter-pdf", action="store_true")
    args = parser.parse_args()
    check(json.loads((HERE / "evidence.json").read_text(encoding="utf-8")), args.quarter_pdf)
    print("PASS: 159920 SZSE workbook shares, displayed units, exact quarter comparator and unknown clearing")


if __name__ == "__main__":
    main()
