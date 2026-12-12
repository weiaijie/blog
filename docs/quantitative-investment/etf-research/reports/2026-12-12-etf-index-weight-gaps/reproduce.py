"""Reconcile 2026 Q3 direct holdings to the matching ten index securities."""
import argparse
from collections import defaultdict
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REPORTS = ROOT / "reports"
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
from etf_expansion_holdings import (CATALOG, REPORTS as Q3_DOCUMENTS, candidate_fund,
                                    checked_responses, line_positions, original_funds, section)

PERIOD = "2026-09-30"
INPUTS = {
    "holdings": ("2026-12-11-etf-holdings-pilot/holdings.json",
                 "c926413196c7a1cd5381dd272d6f9873239f2d78892b4474fa2beef32063227a"),
    "assets": ("2026-12-11-etf-holdings-nav-coverage/coverage.json",
               "6ef2955f34c357acaa6120932288bd7a7ef23d29aca8d1126d4a7c77bd55aa42"),
    "510300": ("2026-12-11-csi-q3-weight-evidence/index-update.json",
               "6024a84bd544ae0cfb851532f9658a1f7854d7a3b8c2f607c01b3635e848afe9"),
    "513500": ("2026-12-11-spx-quarter-index-weights/index-update.json",
               "8143c7fc67184fa1481fc82154befffb0d471bd8349d5e7642747f6a6e9f4202"),
    "513100": ("2026-12-11-etf-index-coverage/index-coverage.json",
               "ba93cb39c3965348f32816c111cb92b02c388bef64489403a73c132b3a13d5f4"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_inputs():
    inputs = {}
    for key, (path, expected) in INPUTS.items():
        raw = (REPORTS / path).read_bytes()
        require(sha256(raw).hexdigest() == expected, f"Input seal changed: {path}")
        inputs[key] = json.loads(raw)
    return inputs


def percent(value):
    scaled = value * 100
    return format(Decimal(scaled.numerator) / Decimal(scaled.denominator), ".8f")


def money(value):
    return format(value, ".2f")


def parse_active_sleeve(pdf, nav, stocks, index_codes):
    pages = [pdf.pages[i].extract_text(extraction_mode="layout") for i in [7, 8, 9]]
    text = "\n".join(pages)
    active = line_positions(section(text, "5.3.2", "5.4"), nav, "CN", 5, "active")
    def industry_total(text):
        values = re.findall(r"(?m)^\s*合计\s+([\d,]+\.\d{2})\s+[\d.]+\s*$", text)
        require(len(values) == 1, "Ambiguous industry total")
        return Decimal(values[0].replace(",", ""))
    # Index industry totals end on page 8. The active total follows in 5.2.2.
    index_amount = industry_total(pages[0].split("5.2.2", 1)[0])
    active_amount = industry_total(section(text, "5.2.2", "5.3"))
    require(index_amount + active_amount == stocks, "Active/index industry totals differ from stocks")
    unlisted = active_amount - sum(row["fair_value_cny"] for row in active)
    require(unlisted >= 0, "Negative unlisted active holdings")
    return active, dict(
        pdfPages=[8, 9, 10], indexInvestmentCny=money(index_amount),
        activeInvestmentCny=money(active_amount), activeOutsideDisclosedFiveCny=money(unlisted),
        disclosedActiveFive=[dict(ticker=r["code"], name=r["name"],
                                  fairValueCny=money(r["fair_value_cny"])) for r in active],
        disclosedActiveMatches=sorted(index_codes.intersection(r["code"] for r in active)),
        unlistedActiveValueInMatchedTenCny=None if unlisted else "0.00",
        maxUnlistedActiveAcrossMatchedTenCny=money(unlisted),
        maxUnlistedActiveAcrossMatchedTenPp=percent(Fraction(unlisted) / Fraction(nav)))


def weights(value, nav, stocks, benchmark):
    allocation = Fraction(stocks) / Fraction(nav)
    fund = Fraction(value) / Fraction(nav)
    sleeve = Fraction(value) / Fraction(stocks)
    gap = fund - benchmark
    stock_allocation = (allocation - 1) * benchmark
    within_stocks = allocation * (sleeve - benchmark)
    require(stock_allocation + within_stocks == gap, "Weight decomposition differs")
    return dict(indexWeightPct=benchmark, fundNavWeightPct=fund,
                normalizedStockWeightPct=sleeve, gapPp=gap,
                stockAllocationEffectPp=stock_allocation, stockMixEffectPp=within_stocks)


def analyze(code, index, fund, archive, asset):
    tickers = [r["ticker"] for r in index["top10"]]
    require(index["status"] == "verified" and index["weightDate"] == PERIOD and
            index["etf"] == code and len(set(tickers)) == len(tickers) == 10 and
            [r["rank"] for r in index["top10"]] == list(range(1, 11)), "Wrong index scope")
    nav = fund["net_assets_cny"]
    require(Decimal(archive["net_assets_cny"]) == nav == Decimal(asset["netAssetsCny"]) and
            archive["source"] == asset["source"] == fund["source"], "Fund identity or NAV differs")
    require(json.loads(json.dumps(fund["positions"], default=str)) == archive["positions"],
            "Extracted holdings differ from the sealed pilot")
    equity, = (r for r in asset["assetRows"] if r["category"] == "equity")
    stocks = Decimal(equity["amountCny"])
    require(stocks > 0 and stocks == Decimal(asset["mainSleeveTotalByDetailsCny"]),
            "Asset and industry amounts disagree")
    pdf_path = ROOT / fund["source"]["path"]
    require(sha256(pdf_path.read_bytes()).hexdigest() == fund["source"]["sha256"], "PDF seal differs")
    pdf = PdfReader(pdf_path)
    asset_text = "\n".join(pdf.pages[i-1].extract_text() for i in asset["assetTablePdfPages"])
    require(re.search(r"权\s*益\s*投\s*资\s+" + re.escape(f"{stocks:,.2f}"), asset_text),
            "Direct equity amount missing from official asset table")
    positions = list(fund["positions"])
    scope = "identified_direct_equity"
    extra = None
    if code == "510300":
        active, extra = parse_active_sleeve(pdf, nav, stocks, set(tickers))
        positions.extend(active)
        scope = "identified_direct_equity_across_disclosed_index_and_active_rows"
    matched = defaultdict(list)
    for row in positions:
        if row["code"] in tickers:
            matched[row["code"]].append(row)
    require(set(matched) == set(tickers), "Missing identified index security")
    rows = []
    summed = defaultdict(Fraction)
    total_value = Decimal(0)
    for item in index["top10"]:
        ticker = item["ticker"]
        parts = matched[ticker]
        value = sum(row["fair_value_cny"] for row in parts)
        total_value += value
        ratios = weights(value, nav, stocks, Fraction(item["weightPercent"]) / 100)
        rows.append(dict(ticker=ticker, rank=item["rank"], name=item["name"],
                         identifiedFairValueCny=money(value),
                         matchedRows=[dict(sleeve=r["role"], name=r["name"], quantity=str(r["quantity"]),
                                           fairValueCny=money(r["fair_value_cny"])) for r in parts],
                         **{key: percent(num) for key, num in ratios.items()}))
        for key, num in ratios.items():
            summed[key] += num
    total = weights(total_value, nav, stocks, Fraction(index["totalTop10WeightPercent"]) / 100)
    require(dict(summed) == total, "Sum of ten rows differs from independently calculated total")
    result = dict(index=index["index"], weightDate=PERIOD, scope=scope, source=fund["source"],
                  indexSourceReport=INPUTS[code][0], navCny=money(nav), directStocksCny=money(stocks),
                  directStocksToNavPct=percent(Fraction(stocks)/Fraction(nav)),
                  rows=rows, total=dict(identifiedFairValueCny=money(total_value),
                      **{key: percent(num) for key, num in total.items()}),
                  validation=dict(rowsVerified=len(rows), rowAndTotalExactReconciliation=True))
    if extra:
        result["activeInvestmentDisclosure"] = extra
    return result


def build():
    inp = read_inputs()
    require(inp["holdings"]["period_end"] == inp["assets"]["periodEnd"] == PERIOD,
            "Quarter end differs")
    for code in ["510300", "513500", "513100"]:
        require(inp[code]["targetWeightDate"] == PERIOD, "Wrong index source quarter")
    index = {"510300": inp["510300"]["evidence"], "513500": inp["513500"]["evidence"],
             "513100": inp["513100"]["indexes"]["NDX"]}
    funds = original_funds()
    funds["513100"] = candidate_fund("513100", checked_responses(CATALOG), checked_responses(Q3_DOCUMENTS))
    return dict(periodEnd=PERIOD, inputs={key: {"reportRelativePath": p, "sha256": h}
                                          for key, (p, h) in INPUTS.items()},
                units="weights in percent, differences in percentage points, amounts in CNY",
                method="F=identified security value/NAV; q=identified security value/direct stocks; "
                       "s=direct stocks/NAV; b=published index weight. F-b=(s-1)*b+s*(q-b).",
                precision="Published index weights retain original rounding. Fractions are exact relative "
                          "to those values. Display rounds each component independently to 8 decimals.",
                interpretation="Quarter-end direct-stock structure only. Performance impact and derivative "
                               "exposure are not inferred. GOOGL and GOOG are separate securities.",
                funds={code: analyze(code, evidence, funds[code], inp["holdings"]["funds"][code],
                                     inp["assets"]["funds"][code]) for code, evidence in index.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write the rebuilt report to a new file")
    args = parser.parse_args()
    payload = (json.dumps(build(), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    result_path = HERE / "results.json"
    if args.output:
        with args.output.open("xb") as output:
            output.write(payload)
    else:
        require(result_path.read_bytes() == payload, "Stored results differ")
    print("Verified 30 securities and 3 totals with exact arithmetic.")
