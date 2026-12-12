"""Verify trade dates and index weights in Hang Seng Indexes' dated daily reports."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal as D
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import quote

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
PROXY = "https://www.hsi.com.hk/api/wsit-hsi-ddoc-ea-public-website-proxy/v1/"
META = PROXY + "product-data/pub/series/metadata/v2?data=dailyReport&seriesCode="
PDF = PROXY + "content/gcs/download?resource="
SERIES = {"hsi": "Hang Seng Index", "hstech": "Hang Seng TECH Index"}
DATES = ("2026-12-04", "2026-12-07", "2026-12-11")
TARGET = "2026-09-30"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pdf_url(code, date):
    stamp = datetime.fromisoformat(date)
    suffix = f"{stamp.day}{('Sep' if stamp.month == 9 else 'Dec')}{stamp.year % 100:02d}"
    return PDF + quote(f"/public-website/webapp/contents/en/indexes/report/{code}/con_{suffix}.pdf", safe="")


def capture(destination):
    """Capture with the project's existing TLS and retry policy in a new folder."""
    from etf_research.http_capture import fetch
    destination.mkdir(parents=True, exist_ok=False)
    journal = []
    urls = {code + "_directory": META + code for code in SERIES}
    for code in SERIES:
        for date in (TARGET, *DATES):
            urls[code + "_" + date.replace("-", "")] = pdf_url(code, date)
    for name, url in urls.items():
        row = fetch(destination, name, url, additional_hosts=("www.hsi.com.hk",))
        row["finishedAtUtc"] = datetime.now(timezone.utc).isoformat()
        journal.append(row)
        with (destination / "requests.jsonl").open("a", encoding="utf8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"Captured {len(journal)} requests")


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).split())


def index_weights(raw, code, date):
    doc = PdfReader(BytesIO(raw))
    source_day = date.replace("-", "")
    securities = {}
    for page in doc.pages:
        text = page.extract_text(extraction_mode="layout")
        headers = normalized(text)
        require("Trade Date" in headers and "Index Point" in headers and "Weighting" in headers,
                "Unexpected daily header")
        for line in text.splitlines():
            line = normalized(line)
            if not re.match(r"^\d{8}\b", line):
                continue
            expected = source_day + " " + SERIES[code] + " "
            require(line.startswith(expected), "Date or index differs from the directory")
            # The first Weighting (%) appears after Closing Price, % Change and Index Point
            # Contribution. HSI also has four subsequent, separate sector weight columns.
            row = re.search(r"\b(\d{4,5}\.HK)\b.*?\bHKD\s+\S+\s+\S+\s+\S+\s+([0-9.]+)(?: |$)", line)
            require(row is not None, "Unrecognized dated security row: " + line[:90])
            security, value = row.groups()
            weight = D(value)
            require(security not in securities and 0 < weight < 100 and weight.as_tuple().exponent >= -2,
                    "Duplicate or invalid equity weight")
            securities[security] = weight
    expected_count = 95 if code == "hsi" else 30 if date == DATES[0] else 50
    # Re-read the native PDF text order, which puts wrapped stock/industry names on
    # separate lines. The currency starts a numeric block independent of x positions.
    plain = normalized(" ".join(page.extract_text() for page in doc.pages))
    fields = re.split(r"(?=20\d{6} Hang Seng )", plain)[1:]
    decoded = {}
    for block in fields:
        require(block.startswith(source_day + " " + SERIES[code] + " "), "Unexpected index/date in text stream")
        security, = re.findall(r"\b(\d{4,5}\.HK)\b", block)
        numeric = block.split(" HKD ", 1)[1].split()
        require(security not in decoded and len(numeric) >= 4, "Invalid duplicate/short plain-text row")
        decoded[security] = D(numeric[3])
    require(decoded == securities, "The PDF text stream disagrees with the page layout")
    total = sum(securities.values())
    require(len(securities) == expected_count and abs(total - 100) <= D(".005") * expected_count,
            "Weights do not cover the complete dated index to its display precision")
    ranked = sorted(securities.items(), key=lambda pair: (-pair[1], pair[0]))
    require(ranked[9][1] > ranked[10][1], "Tied tenth position requires separate handling")
    return securities, dict(pages=len(doc.pages), constituents=len(securities),
                            sumReportedWeightsPct=str(total), topTenPct=str(sum(w for _, w in ranked[:10])),
                            topTen=[dict(code=s, weightPct=str(w)) for s, w in ranked[:10]])


def same_day_overlap(hsi, tech):
    """Express the intersecting HK security codes in percentage points of the model portfolio."""
    allocation = D("0.25")
    common = hsi.keys() & tech.keys()
    ranked = sorted(common, key=lambda s: (-(hsi[s] + tech[s]), s))
    left = sum(hsi[s] * allocation for s in common)
    right = sum(tech[s] * allocation for s in common)
    minimum = sum(min(hsi[s], tech[s]) * allocation for s in common)
    require(0 <= minimum <= min(left, right) and left + right <= 50,
            "Joint exposure outside allocated portfolio range")
    return dict(commonHongKongSecurityCodes=len(common), hsiContributionPct=f"{left:.4f}",
                hstechContributionPct=f"{right:.4f}", combinedContributionPct=f"{left + right:.4f}",
                sumOfPerSecuritySmallerContributionsPct=f"{minimum:.4f}",
                topThreeByCombinedContribution=[dict(code=s, hsiContributionPct=f"{hsi[s] * allocation:.4f}",
                    hstechContributionPct=f"{tech[s] * allocation:.4f}",
                    combinedContributionPct=f"{(hsi[s] + tech[s]) * allocation:.4f}") for s in ranked[:3]])


def build(source):
    raw_journal = (source / "requests.jsonl").read_bytes()
    recorded = [json.loads(line) for line in raw_journal.splitlines()]
    records = {row["name"]: row for row in recorded}
    require(len(records) == len(recorded) == 10, "Unexpected request count")

    def read(name, expected_status, expected_url):
        row = records[name]
        body = (source / (name + ".body")).read_bytes()
        require(row["status"] == expected_status and row["curl_exit"] == 0 and row["url"] == expected_url
                and row["sha256"] == sha256(body).hexdigest() and row["bytes"] == len(body),
                "Source response differs: " + name)
        return row, body

    data, series_weights = {}, {}
    for code in SERIES:
        _, listing = read(code + "_directory", 200, META + code)
        series, = json.loads(listing)
        require(series["seriesCode"] == code, "Different index directory")
        report, = [r for r in series["reportList"] if r["reportType"] == "con-pdf-1"]
        indexed = {r["date"]: PDF + quote(r["url"], safe="") for r in report["reportDate"]}
        require(TARGET not in indexed, "September report became available; inspect the new evidence")
        missing, _ = read(code + "_20260930", 404, pdf_url(code, TARGET))
        dates, all_weights = {}, {}
        for date in DATES:
            require(indexed.get(date) == pdf_url(code, date), "Dated URL absent from official directory")
            row, body = read(code + "_" + date.replace("-", ""), 200, indexed[date])
            weights, info = index_weights(body, code, date)
            all_weights[date] = weights
            dates[date] = dict(**info, sourceUrl=indexed[date], sourceSha256=row["sha256"],
                               requestedAtUtc=row["requested_at_utc"], receivedByUtc=row["finishedAtUtc"],
                               officialFirstPublishedAt=None)
        before, after = (all_weights[d] for d in DATES[:2])
        series_weights[code] = all_weights
        added = after.keys() - before.keys()
        dropped = before.keys() - after.keys()
        data[code] = dict(name=SERIES[code], dates=dates,
                          december4To7=dict(added=len(added), removed=len(dropped),
                                            addedWeightAtDec7Pct=str(sum((after[s] for s in added), D(0)))),
                          september30=dict(httpStatus=missing["status"], officialTopTen=None,
                                           directoryListsDate=False, url=missing["url"]))
    overlap = {date: same_day_overlap(series_weights["hsi"][date], series_weights["hstech"][date]) for date in DATES}
    return dict(weightUnit="percentage_points_of_named_index", reportingPrecisionPct="0.01",
                officialWeightTime="trade-date close; exact official release time unknown",
                timezone="Asia/Hong_Kong", requestJournalSha256=sha256(raw_journal).hexdigest(), indexes=data,
                portfolioOverlap=dict(allocationPct={"hsi": "25", "hstech": "25", "other_unanalysed": "50"},
                                      unit="percentage_points_of_full_hypothetical_portfolio", dates=overlap))


def verify_downloads(source):
    """Check replacement downloads against hashes without assuming an original retrieval time."""
    published = json.loads((HERE / "results.json").read_bytes())
    all_weights = {}
    for code, item in published["indexes"].items():
        all_weights[code] = {}
        for date, expected in item["dates"].items():
            body = (source / (code + "_" + date.replace("-", "") + ".body")).read_bytes()
            require(sha256(body).hexdigest() == expected["sourceSha256"], "New download differs from original")
            all_weights[code][date], observed = index_weights(body, code, date)
            require(all(expected[k] == val for k, val in observed.items()), "Published daily values differ")
    for date, expected in published["portfolioOverlap"]["dates"].items():
        require(same_day_overlap(all_weights["hsi"][date], all_weights["hstech"][date]) == expected,
                "Portfolio overlap differs")
    print("Verified six PDF hashes, their independently reproduced weights and three daily portfolio overlaps.")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("mode", choices=("capture", "check", "check-pdfs", "print"))
    args.add_argument("source", type=Path, help="new capture directory or restored private source folder")
    options = args.parse_args()
    if options.mode == "capture":
        capture(options.source)
    elif options.mode == "check-pdfs":
        verify_downloads(options.source)
    else:
        value = build(options.source)
        if options.mode == "check":
            require(value == json.loads((HERE / "results.json").read_bytes()), "Published results differ")
            print("Verified both September gaps and six index trading days.")
        else:
            print(json.dumps(value, indent=2, ensure_ascii=False))
