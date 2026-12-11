"""Verify sealed CSI factsheets and reproduce the November market-slice control."""
import argparse
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import io
import json
from pathlib import Path
import re

from pypdf import PdfReader
import xlrd


ROOT = Path(__file__).resolve().parent
SCOPES = {"000802": "Shanghai Stock Exchange", "399802": "Shenzhen Stock Exchange"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def source_bytes(receipt):
    body = (ROOT / receipt["publicFile"]).read_bytes()
    require(len(body) == receipt["bytes"], f"Length differs: {receipt['publicFile']}")
    require(hashlib.sha256(body).hexdigest() == receipt["sha256"],
            f"SHA256 differs: {receipt['publicFile']}")
    return body


def pdf_pages(body):
    return [page.extract_text() or "" for page in PdfReader(io.BytesIO(body)).pages]


def verify_factsheets(records):
    caps = {}
    for record in records:
        body = source_bytes(record)
        pages = pdf_pages(body)
        code = record["indexCode"]
        date = record["documentReportDate"].split("-")
        date_pattern = rf"{date[0]}\s*年\s*0?{int(date[1])}\s*月"
        if len(date) == 3:
            date_pattern += rf"\s*0?{int(date[2])}\s*日"
        require(len(pages) == 2 and all(re.search(date_pattern, page) for page in pages),
                f"Factsheet reporting period differs: {code}")
        if code in SCOPES:
            match = re.search(r"(\d+)\s*指数市值", pages[0])
            require(match is not None, f"Index market capitalisation not found: {code}")
            caps[code] = Decimal(match[1])
        if code == "000982":
            require("样本相同" in pages[0] and "等权重加权" in pages[0],
                    "Equal-weight control basis differs")
    require(set(caps) == set(SCOPES), "Expected two market-slice caps")
    return caps


def read_weights(receipt, code, comparison_date, exchange=None):
    body = source_bytes(receipt)
    sheet = xlrd.open_workbook(file_contents=body).sheet_by_index(0)
    fields = sheet.row_values(0)
    require(len(fields) == 10 and fields[9] == "权重(%)weight", f"Wrong workbook fields: {code}")
    marks = {}
    for row_index in range(1, sheet.nrows):
        date, index, _, _, ticker, name, _, _, market, weight = sheet.row_values(row_index)
        require(date == comparison_date.replace("-", "") and index == code and ticker not in marks,
                f"Wrong workbook row scope: {code} row {row_index + 1}")
        require(not exchange or market == exchange,
                f"Wrong market: {code} row {row_index + 1}")
        marks[ticker] = (Decimal(str(weight)), name, market)
    return marks, fields


def format_weight(value, precision="0.000000000"):
    return str(value.quantize(Decimal(precision), rounding=ROUND_HALF_UP))


def reproduce(evidence):
    caps = verify_factsheets(evidence["publishedFactsheetResponses"])
    archived = evidence["novemberControl"]
    proof = {r["file"]: r for r in evidence["projectionSourceResponses"]}
    for code, market_word in (("000802", "SSE"), ("399802", "SZSE")):
        method = next(r for r in proof.values() if r["id"] == f"{code}-listed-method")
        first = pdf_pages(source_bytes(method))[0]
        require(f"CSI 500 {market_word} Stocks Index" in first
                and "Current Total Adjusted Market-Cap" in first,
                f"Methodology scope or denominator differs: {code}")

    series = {}
    restored_sources = {}
    for code, record in archived["sourceWorkbooks"].items():
        receipt = proof[record["file"]]
        require(record["sha256"] == receipt["sha256"] and record["publicFile"] == receipt["publicFile"],
                f"Workbook receipt mismatch: {code}")
        weights, fields = read_weights(receipt, code, archived["comparisonDate"], SCOPES.get(code))
        series[code] = weights
        restored_sources[code] = {**record, "fields": fields, "lines": len(weights),
                                  "sumWeightPct": str(sum(row[0] for row in weights.values()))}

    parent = series["000905"]
    sse = series["000802"]
    szse = series["399802"]
    require((len(sse), len(szse), len(parent)) == (279, 221, 500), "Constituent counts differ")
    require(not (set(sse) & set(szse)) and (set(sse) | set(szse)) == set(parent),
            "Child books fail to form the parent")
    require(all(row[2] == parent[ticker][2] for child in (sse, szse)
                for ticker, row in child.items()), "Market membership differs from the parent")

    total = sum(caps.values())
    projected = {}
    compatible = 0
    weight_step = Decimal(".0005")
    cap_step = Decimal(".5")
    for code, cap in caps.items():
        for ticker, (weight, *_) in series[code].items():
            projected[ticker] = weight * cap / total
            # One half of each published display unit under nearest rounding.
            lower = (weight - weight_step) * (cap - cap_step) / total
            upper = (weight + weight_step) * (cap + cap_step) / total
            actual = parent[ticker][0]
            compatible += actual + weight_step >= lower and actual - weight_step <= upper
    official_top = sorted(parent, key=lambda ticker: (-parent[ticker][0], ticker))[:10]
    projected_top = sorted(projected, key=lambda ticker: (-projected[ticker], ticker))[:10]

    values = {
        "sourceWorkbooks": restored_sources,
        "displayMarketCapitalizationCny100Million": {
            **archived["displayMarketCapitalizationCny100Million"],
            **{code: int(cap) for code, cap in caps.items()},
            "submarketSum": int(total),
        },
        "exchangeSlicesDisjoint": True,
        "cohortMatchesOfficialParent": True,
        "sameTop10Identities": set(official_top) == set(projected_top),
        "sameTop10Ranking": official_top == projected_top,
        "officialTop10SumWeightPct": str(sum(parent[ticker][0] for ticker in official_top)),
        "estimatedTop10SumWeightPct": format_weight(sum(projected[ticker] for ticker in projected_top)),
        "maxAbsoluteWeightErrorPp": format_weight(max(abs(value - parent[ticker][0])
                                                       for ticker, value in projected.items())),
        "matchesThreeDecimals": sum(format_weight(value, "0.000") == format_weight(parent[ticker][0], "0.000")
                                     for ticker, value in projected.items()),
        "roundedInputsCompatibleWithParentCount": compatible,
        "officialTop10": [[ticker, parent[ticker][1], str(parent[ticker][0]), format_weight(projected[ticker])]
                          for ticker in official_top],
    }
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check archived values without writing files")
    options = parser.parse_args()
    evidence = json.loads((ROOT / "evidence.json").read_text(encoding="utf-8"))
    values = reproduce(evidence)
    if options.check:
        expected = evidence["novemberControl"]
        require(all(expected[k] == v for k, v in values.items()), "November reproduction differs from evidence")
        require(evidence["targetDate"] == "2026-09-30"
                and set(evidence["targetWeights"]) == {"000905", "000852", "000015"}
                and all(v["status"] == "unknown" and v["top10"] is None for v in evidence["targetWeights"].values())
                and expected["targetQuarterEndWeights"] is None,
                "Quarter-end unknowns changed")
        print("10 source files verified | 500 constituents | 442 exact at 3 decimals | September unknown")
    else:
        print(json.dumps(values, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
