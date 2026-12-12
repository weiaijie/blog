"""Check reported September SPX weights, with optional validation of original documents."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PRIOR = {
    "2026-12-11-spx-quarter-index-weights/index-update.json":
        "8143c7fc67184fa1481fc82154befffb0d471bd8349d5e7642747f6a6e9f4202",
    "2026-12-12-spx-issuer-weight-controls/results.json":
        "106a27d5507fbf4e9566d139c46c2b3bdc877ffe7b368dc502bbeb1015d163bd",
}
ORIGINALS = {
    "gsam.pdf": "985771531f59f200613bbbfd5c118d0af77720545a3ef7fd440af1de572341b3",
    "natixis.pdf": "8191defb150ec50997290a5a1f2d437214d247ab0f2221710bd60814eddaa658",
    "exhibit2.webp": "badad636bc0518e5faab81baa8158fbe2143aa126263317354885da85905ae0c",
}
TICKERS = ("NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "AVGO", "GOOG", "META", "MU", "AMD")
NAMES = ("NVIDIA Corporation", "Apple Inc.", "Microsoft Corporation", "Amazon.com, Inc.",
         "Alphabet Inc. Class A", "Broadcom Inc.", "Alphabet Inc. Class C",
         "Meta Platforms Inc Class A", "Micron Technology, Inc.", "Advanced Micro Devices, Inc.")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def original(path, expected):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, f"Changed source: {path.name}")
    return raw


def read_natixis(text):
    require("AS OF 09/30/2026" in text and "Index: S&P 500® Index" in text
            and re.search(r"Security\s+Portfolio\s+Index\b", text), "Natixis as-of or denominator differs")
    rows = {}
    for ticker, name in zip(TICKERS, NAMES, strict=True):
        row, = re.findall(r"^\s*" + re.escape(name) + r"\s+(\d+\.\d{2})\s+(\d+\.\d{2})\b", text, re.M)
        rows[ticker] = dict(benchmark=row[1])
        if ticker == "AMD":
            rows[ticker]["portfolio"] = row[0]
    return rows


def read_gsam(text):
    require("Data as of September 30, 2026" in text, "GSAM effective date differs")
    table = text.split("Top Five Underweights (%)", 1)[1].split("Top Five Contributors", 1)[0]
    require("Quarter-end" in table and re.search(r"ActiveBeta Index\s+S&P 500\s+Active", table),
            "Expected quarter-end benchmark weight columns")
    rows = {}
    for ticker, name in (("AMD", "Advanced Micro Devices Inc"), ("GOOG+GOOGL", "Alphabet Inc"), ("TSLA", "Tesla Inc")):
        a, b, gap = re.search(re.escape(name) + r"[^\n]+?\sUS\s+(\d+\.\d+)\s+(\d+\.\d+)\s+\(([\d.]+)\)", table).groups()
        rows[ticker] = dict(activeBeta=a, benchmark=b, active="-"+gap)
        require(D(a) - D(b) == -D(gap), f"GSAM active weight mismatch for {ticker}")
    return rows


def inspect_receipts(folder):
    times = []
    for receipt, subdir in (("source-receipts.json", ""), ("secondary-receipts.json", "via-desktop")):
        record = json.loads((HERE / receipt).read_bytes())
        require(record["ntpSynchronized"], "Archive host clock was unsynchronized")
        sources = record["sources"]
        require(set(sources) == set(ORIGINALS) | {"clearbridge.html", "franklin.html"}, "Wrong capture set")
        for name, row in sources.items():
            received = datetime.fromisoformat(row["receivedAt"])
            require(received >= datetime.fromisoformat(row["requestedAt"]), "Capture time reversed")
            if name in ORIGINALS:
                require(row["status"] == 200 and row["sha256"] == ORIGINALS[name], "Original attachment differs")
            if folder:
                require(len(original(folder / subdir / name, row["sha256"])) == row["bytes"], "Length mismatch")
            times.append(received)
    return max(times)


def crosscheck(tables):
    prior, old = [json.loads(original(HERE.parent / path, digest)) for path, digest in PRIOR.items()]
    rows = prior["evidence"]["top10"]
    weights = {r["ticker"]: D(r["weightPercent"]) for r in rows}
    require(len(rows) == 10 and len({r["issuer"] for r in rows}) == 9 and "AMD" not in weights,
            "Original ten-security reference differs")
    n, g = tables["natixis"], tables["gsam"]
    require(set(n) == set(TICKERS) and all(D(n[k]["benchmark"]) == weights[k] for k in TICKERS[:-1]),
            "Natixis does not match existing nine overlapping lines")
    amd = D(n["AMD"]["benchmark"])
    alphabet = weights["GOOG"] + weights["GOOGL"]
    require(amd == D(g["AMD"]["benchmark"]) == D("1.51") and
            D(n["AMD"]["portfolio"]) == D("1.78") and D(g["AMD"]["activeBeta"]) == D("0.90") and
            D(g["AMD"]["active"]) == D("-0.61") and
            D(g["GOOG+GOOGL"]["benchmark"]) == alphabet and D(g["TSLA"]["benchmark"]) == weights["TSLA"],
            "Issuer, security or benchmark columns disagree")
    require(old["amd"]["indexWeightPercentAsPrinted"] == "1.5" and old["rankingControl"]["rankOfAmd"] == 10
            and old["rankingControl"]["exactEffectiveTimestamp"] is None, "Original ranking control changed")
    known = sum(weights.values()) + amd
    require(known == D("40.57") and known.quantize(D(".1")) == D(tables["clearbridgeTopTenCompaniesPercent"])
            and known.quantize(D("1")) == D(old["rankingControl"]["displayedCombinedTopTenIssuerWeightPercent"]),
            "Displayed aggregates disagree")
    return dict(index="S&P 500", date="2026-09-30", amdReportedBenchmarkPercent=str(amd),
                amdExactUnroundedPercent=None, amdSeptemberCloseIssuerRank=None,
                tenHighestSecuritiesWeightSumPercent=str(sum(weights.values())),
                nineIssuersPlusAmdDisplayedWeightSumPercent=str(known),
                clearbridgeReportedTopTenCompaniesPercent=tables["clearbridgeTopTenCompaniesPercent"],
                octoberFirstDayChartPercent=old["rankingControl"]["displayedCombinedTopTenIssuerWeightPercent"],
                firstPublicAvailabilityTimestamp=None, full513500SeptemberHoldingWeightOfAmd=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path, help="private raw capture directory, includes via-desktop/")
    parser.add_argument("--record", action="store_true", help="publish a new verification timestamp and extracted rows")
    args = parser.parse_args()
    latest_receipt = inspect_receipts(args.originals)
    path = HERE / "results.json"
    if args.originals:
        from pypdf import PdfReader
        def page(name, number):
            return PdfReader(args.originals / name).pages[number-1].extract_text(extraction_mode="layout")
        tables = dict(natixis=read_natixis(page("natixis.pdf",4)), gsam=read_gsam(page("gsam.pdf",2)),
                      clearbridgeTopTenCompaniesPercent="40.6")
        # The last value is a visual transcription of the original chart's terminal label.
        # Both archived chart byte streams are pinned and checked in inspect_receipts.
    else:
        require(not args.record, "Recording requires the archived source documents")
        tables = json.loads(path.read_bytes())["sourceTables"]
    actual = dict(sourceTables=tables, conclusions=crosscheck(tables),
                  archiveReceiptSHA256={s: sha256((HERE/s).read_bytes()).hexdigest()
                                        for s in ("source-receipts.json","secondary-receipts.json")})
    if args.record:
        actual["checkedAt"] = datetime.now(timezone.utc).isoformat()
        require(datetime.fromisoformat(actual["checkedAt"]) >= latest_receipt,"Verification precedes receipt")
        with path.open("x", encoding="utf8", newline="\n") as out:
            out.write(json.dumps(actual, ensure_ascii=False, indent=2)+"\n")
    else:
        saved = json.loads(path.read_bytes())
        require(datetime.fromisoformat(saved.pop("checkedAt")) >= latest_receipt and saved == actual,
                "Stored result or verification time differs")
    print("PASS: two independent September benchmark columns, known issuers, rounded company aggregate and rank boundary.")


if __name__ == "__main__":
    main()
