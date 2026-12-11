"""Rebuild the 511130 evidence ledger without fetching network data or simulating orders."""

import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

from pypdf import PdfReader

REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_etf_candidate_notices import CATALOG, LAUNCH, Capture, audit

CODE = "511130"
FRESH = "20261211T082232Z-511130-replay-qualification"
RULES = "20261211T082458Z-511130-sse-rule-attachments"
RESEARCH = ROOT / "reports"


def read_json(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def file_sha(path):
    return sha256(path.read_bytes()).hexdigest()


def normalized(text):
    return re.sub(r"\s+", "", text).replace("−", "-").replace("％", "%")


def fresh_receipts(batch):
    manifest = read_json(REPORT / batch / "manifest.json")
    requests = REPORT / batch / "requests.json"
    require(file_sha(requests) == manifest["requests.json"], batch)
    receipts = {}
    for row in read_json(requests):
        filename = row["name"] + ".body"
        require(row["status"] == 200 and not row["exit_code"], filename)
        require(manifest[filename] == row["sha256"], filename)
        original = REPORT / batch / filename
        if original.is_file():
            require(original.stat().st_size == row["bytes"] and file_sha(original) == row["sha256"], filename)
        receipts[row["name"]] = dict(
            source=row["url"], sourceSha256=row["sha256"], requestedAtUtc=row["requested_at_utc"],
            path=f"{batch}/{filename}" if original.is_file() else None,
        )
    return receipts


def page(source, number):
    return PdfReader(REPORT / source["path"]).pages[number - 1].extract_text(extraction_mode="layout")


def periodic_controls(events, sources):
    require(
        [sum(Decimal(e["amountPerShare"]) for e in events if e["exDate"].startswith(year)) * 10
         for year in ("2024", "2025", "2026")] == [Decimal("15"), Decimal("16.93"), Decimal(0)],
        "Unexpected annual distribution amounts",
    )
    controls = [
        ("annual_2024", 8, "2024-03-20", "2024-12-31", "15.0000", "43295490.00", "2024年15.000043,295,490.00"),
        ("interim_2025", 12, "2025-01-01", "2025-06-30", "16.9300", None, "份额发放红利11.2880元人民币"),
        ("annual_2025", 8, "2025-01-01", "2025-12-31", "16.9300", "81544844.78", "2025年16.930081,544,844.78"),
        ("interim_2026", 12, "2026-01-01", "2026-06-30", "0", None, "本报告期内本基金未进行收益分配"),
    ]
    require("份额发放红利5.6420元人民币" in normalized(page(sources["interim_2025"], 12)), "Missing second 2025 distribution")
    records = []
    for key, number, start, end, cash, total, token in controls:
        require(token in normalized(page(sources[key], number)), key)
        records.append(dict(**sources[key], page=number, periodStart=start, periodEnd=end,
                            cashPerTenSharesCny=cash, aggregateCashCny=total))
    return records


def tracking_controls(sources):
    periods = [
        ("annual_2024", 7, "自基金合同生", "2024-03-20", "2024-12-31"),
        ("interim_2025", 6, "过去六个月", "2025-01-01", "2025-06-30"),
        ("annual_2025", 7, "过去一年", "2025-01-01", "2025-12-31"),
        ("interim_2026", 7, "过去六个月", "2026-01-01", "2026-06-30"),
        ("q3_2026", 4, "过去三个月", "2026-07-01", "2026-09-30"),
    ]
    records = []
    for key, number, label, start, end in periods:
        rows = [normalized(line) for line in page(sources[key], number).splitlines()]
        numeric_rows = [re.findall(r"(-?\d+\.\d+)%", line) for line in rows if line.startswith(label)]
        values, = [values for values in numeric_rows if len(values) == 6]
        fund, _, benchmark, _, gap, _ = values
        require(Decimal(fund) - Decimal(benchmark) == Decimal(gap), key)
        records.append(dict(**sources[key], page=number, periodStart=start, periodEnd=end,
                            fundNavGrowthPct=fund, benchmarkReturnPct=benchmark,
                            periodReturnGapPp=gap, actualMeanDailyTrackingDeviationPct=None,
                            actualAnnualizedTrackingErrorPct=None))
    return records


def primary_notices(sources):
    matters = [
        ("primary_min_2025", "2025-04-30", "2025-05-13", "creation_redemption_unit", "2,000份调整为10,000份"),
        ("primary_pcf_2025", "2025-11-17", "2025-11-17", "creation_redemption_file", "ETF申购赎回清单版本更新"),
        ("primary_2026_cny", "2026-02-13", "2026-02-13", "holiday_cash_substitution", "场内直接买卖"),
        ("primary_2026_may_before", "2026-04-30", "2026-04-30", "holiday_cash_substitution", "场内直接买卖"),
        ("primary_2026_may_after", "2026-05-06", "2026-05-06", "holiday_cash_difference", "场内直接买卖"),
        ("primary_2026_oct_before", "2026-09-30", "2026-09-30", "holiday_cash_substitution", "场内直接买卖"),
        ("primary_2026_oct_after", "2026-10-08", "2026-10-08", "holiday_cash_difference", "场内直接买卖"),
    ]
    records = []
    for key, announced, effective, category, token in matters:
        text = normalized(page(sources[key], 1))
        require(CODE in text and token in text, key)
        records.append(dict(**sources[key], announced=announced, effectiveDate=effective,
                            category=category, secondaryOpeningHalt=False))
    return records


def validate_rules(attachments):
    schema = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    for key, row in attachments.items():
        with ZipFile(REPORT / row["path"]) as doc:
            xml = ElementTree.fromstring(doc.read("word/document.xml"))
        text = normalized("".join(node.text or "" for node in xml.iter(schema + "t")))
        require(
            "下列品种实行当日回转交易：（一）债券交易型开放式指数基金" in text
            and "本所对股票、基金交易实行价格涨跌幅限制，涨跌幅限制比例为10%" in text
            and "除权（息）日即时行情中显示的该证券的前收盘价为除权（息）参考价" in text,
            key,
        )


def price_controls(official):
    market = ROOT / "data/snapshots/20261211T072758Z-expansion-history-20261210"
    filename = "official_511130.body"
    payload = market / filename
    require(file_sha(payload) == read_json(market / "manifest.json")[filename], "SSE quotes seal")
    rows = json.loads(payload.read_bytes(), parse_float=Decimal)
    require(rows["code"] == CODE, "SSE quotes identity")
    by_day = {}
    for day, opn, _, _, close, quantity, _ in rows["kline"]:
        trade_date = str(day)
        if official["from"].replace("-", "") <= trade_date <= official["through"].replace("-", ""):
            require(quantity > 0, trade_date)
            require(trade_date not in by_day, trade_date)
            by_day[trade_date] = dict(open=opn, close=close)
    prices = read_json(RESEARCH / "2026-12-11-expansion-prices/prices.json")["funds"][CODE]
    require(prices["priceAndLiquidityPassed"] and len(by_day) == 656, "Trading-day price coverage")
    records = []
    for event in official["dividends"]:
        require(all(event[field].replace("-", "") in by_day for field in ("recordDate", "exDate", "paymentDate")), "Distribution calendar mismatch")
        before, after = (event[key].replace("-", "") for key in ("recordDate", "exDate"))
        previous_close = by_day[before]["close"]
        records.append(dict(exDate=event["exDate"], previousUnadjustedCloseCny=str(previous_close),
                            mechanicalCashOnlyReferenceCny=str(previous_close - Decimal(event["amountPerShare"])),
                            exchangePublishedReferenceCny=None, observedOpenCny=str(by_day[after]["open"])))
    return dict(fromDate=prices["firstExpected"], through=prices["through"],
                priceAndLiquidityPassed=prices["priceAndLiquidityPassed"],
                officialUnadjustedQuotesSha256=file_sha(payload), observedPositiveVolumeDays=len(by_day)), records


def build():
    captures = RESEARCH / "2026-12-11-etf-official-notices/captures"
    supplements = RESEARCH / "2026-12-11-expansion-next-pairs/notice-bodies"
    base = audit(captures, pilot=False, codes=(CODE,), supplemental_documents=supplements)
    original = base["securityEvidence"][CODE]
    full = read_json(captures.parent / "full-findings.json")["securityEvidence"][CODE]
    require(original == full, "Existing formal notice evidence differs")
    catalogs = Capture(captures / CATALOG)
    listing_capture = Capture(captures / LAUNCH)
    listing = original["prelistingConversion"]
    listing_pdf = listing_capture.pdf_text(listing_capture.by_url[listing["listingNotice"]["source"]])
    require("0.15%年费率" in listing_pdf and "0.05%年费率" in listing_pdf, "Fee rates at launch")
    require({(r["managementAnnualPct"], r["custodyAnnualPct"]) for r in original["productFeeObservations"]}
            == {("0.15", "0.05")}, "Rates in market period")

    fresh = fresh_receipts(FRESH)
    for event in original["dividends"]:
        receipt = fresh["dividend_" + event["announced"].replace("-", "")]
        require(event["sourceSha256"] == receipt["sourceSha256"], "Dividend source changed after first capture")
    launch_pdf = normalized(page(fresh["list_advice"], 1))
    require("2024年3月28日开始在上海证券交易所上市交易" in launch_pdf and CODE in launch_pdf, "Listing day confirmation")
    rules = fresh_receipts(RULES)
    validate_rules(rules)
    prices, reference_prices = price_controls(original)
    catalog_hashes = [
        dict(source=row["url"], sourceSha256=row["sha256"], requestedAtUtc=row["requested_at_utc"])
        for row in catalogs.requests
        if row["name"] in {"register_511130", "catalog_511130_2024", "catalog_511130_2025", "catalog_511130_2026"}
    ]
    return dict(
        code=CODE, securityEvidence={CODE: original}, verifiedPriceCoverage=prices,
        distributionPeriodControls=periodic_controls(original["dividends"], fresh),
        cashDistributionReferencePrices=reference_prices,
        trackingDisclosures=tracking_controls(fresh),
        trackingProductObjectives=dict(maxAbsoluteMeanDailyDeviationPct="0.35", maxAnnualizedTrackingErrorPct="4"),
        primaryMarketDisclosures=primary_notices(fresh),
        openingStatusEvidence=dict(catalogAndRegisterReceipts=catalog_hashes,
                                   wholeMarketControlRows=base["marketControlRows"],
                                   approvedOpeningHaltIntervals=len(original["secondaryHalts"]),
                                   independentlyCompleteHistoricalHaltCensus=False),
        marketRules=dict(ruleAttachments=rules, newEditionEffectiveDate="2026-07-06",
                         buyLotShares=100, tickSizeCny="0.001", normalDailyLimitPct="10",
                         exchangeAllowsSameDayTurnaround=True, frozenReplayUsesSameDayTurnaround=False,
                         officialExDateReferencePricesKnown=False, rawOfficialOpeningTimeProven=False),
        listingConfirmation=fresh["list_advice"],
        limits=dict(researchOnly=True, observedOrdersOrFills=False,
                    issuerFundFeesAppliedAsAdditionalSimulatedTradingFees=False),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write a new evidence JSON instead of checking the published copy")
    args = parser.parse_args()
    result = build()
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    else:
        require(result == read_json(REPORT / "evidence.json"), "Published evidence differs")
        print("511130 evidence verified")


if __name__ == "__main__":
    main()
