"""Reproduce the SSE Dividend Index date and weight controls from saved responses."""

from argparse import ArgumentParser
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

from pypdf import PdfReader
import xlrd


ROOT = Path(__file__).resolve().parent
RECEIPT_SHA256 = "e224d4e22c724b9989d2149674eedb50291ffb4b38ed9bbb5caa0351b0c4bb2d"
HTTP = {
    "sse-method-h00015": 200,
    "csi-h00015-close": 404,
    "csi-h00015-factsheet": 200,
    "csi-canonical-control": 200,
    "lixinger-monthly-candidate": 403,
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def responses():
    source = (ROOT / "raw/requests.json").read_bytes()
    require(sha256(source).hexdigest() == RECEIPT_SHA256, "Request receipt changed")
    receipts = {row["name"]: row for row in json.loads(source)}
    require(set(receipts) == set(HTTP), "Request names changed")
    require({p.name for p in (ROOT / "raw").iterdir()} ==
            {f"{name}.body" for name in HTTP} | {"requests.json"}, "Unexpected raw files")
    originals = {}
    for name, status in HTTP.items():
        row = receipts[name]
        started = datetime.fromisoformat(row["start"])
        received = datetime.fromisoformat(row["received"])
        require(started.utcoffset() is not None and received.utcoffset() is not None
                and started <= received, f"Invalid response clock: {name}")
        require(row["status"] == status and row["url"] == row["finalUrl"], f"Wrong HTTP receipt: {name}")
        body = (ROOT / "raw" / f"{name}.body").read_bytes()
        require(len(body) == row["bytes"] and sha256(body).hexdigest() == row["sha256"],
                f"Source bytes changed: {name}")
        originals[name] = body
    return receipts, originals


def pdf_pages(body):
    return [page.extract_text(extraction_mode="layout") for page in PdfReader(BytesIO(body)).pages]


def totals(body):
    pages = pdf_pages(body)
    month = r"2018\s*年\s*1\s*月"
    require(len(pages) == 2 and all(re.search(month, page) for page in pages), "Wrong historical period")
    require(all(term in pages[0] for term in ("H00015", ".CSIH00015", "SSER0015", "上证红利全收益指数")),
            "Wrong total-return series")
    table = pages[1].split("十大权重股", 1)[1].split("定期调样", 1)[0]
    rows = re.findall(r"^\s*(\d{6}) +[^\r\n]+? +(\d+(?:\.\d+)?)%\s*$", table, re.M)
    require(len(rows) == len({code for code, _ in rows}) == 10, "Unexpected historical weight rows")
    return weight_summary([(code, Decimal(weight)) for code, weight in rows])


def weights(body):
    sheet = xlrd.open_workbook(file_contents=body).sheet_by_index(0)
    require(sheet.ncols == 10 and sheet.cell_value(0, 9) == "权重(%)weight", "Wrong workbook fields")
    rows = [sheet.row_values(i) for i in range(1, sheet.nrows)]
    require(len(rows) == len({row[4] for row in rows}) == 50, "Unexpected workbook constituent set")
    require(all(row[0] == "20261130" and row[1] == "000015" for row in rows),
            "Wrong workbook date or index")
    values = [(row[4], Decimal(str(row[9]))) for row in rows]
    total = sum(weight for _, weight in values)
    return {
        "allConstituents": len(values),
        "allWeightPercent": str(total),
        **weight_summary(sorted(values, key=lambda pair: (-pair[1], pair[0]))[:10]),
    }


def weight_summary(rows):
    return {
        "top10WeightPercent": str(sum(weight for _, weight in rows)),
        "top10": [{"ticker": ticker, "weightPercent": str(weight)} for ticker, weight in rows],
    }


def reproduce():
    receipts, originals = responses()
    pages = pdf_pages(originals["sse-method-h00015"])
    require(re.search(r"2026\s*年\s*4\s*月", pages[1])
            and re.search(r"股票\s+上证红利全收益指数\s+H00015", pages[1]), "Official method does not identify H00015")
    require(originals["csi-h00015-close"].startswith(bytes.fromhex("ffd8ffe0")), "The 404 response is not the stored JPEG")
    blocked = json.loads(originals["lixinger-monthly-candidate"])["error"]
    require(blocked["name"] == "ForbiddenError" and "登录" in blocked["message"], "Supplier restriction changed")
    return {
        "targetIndex": "000015",
        "targetWeightDate": "2026-09-30",
        "targetTop10": None,
        "targetFirstPublishedAt": None,
        "targetEvidenceReadyAt": None,
        "lastCapturedAt": max(row["received"] for row in receipts.values()),
        "methodControl": {"index": "H00015", "documentMonth": "2026-04", "pdfPage": 2},
        "totalReturnFactsheet": {"index": "H00015", "documentMonth": "2018-01",
                                 "weightTablePdfPage": 2, **totals(originals["csi-h00015-factsheet"])},
        "canonicalWorkbook": {"index": "000015", "weightDate": "2026-11-30",
                              **weights(originals["csi-canonical-control"])},
        "httpStatus": HTTP,
        "requestsSha256": RECEIPT_SHA256,
    }


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare with the saved structured result")
    args = parser.parse_args()
    outcome = reproduce()
    if args.check:
        require(outcome == json.loads((ROOT / "results.json").read_bytes()), "Saved result differs")
    print(json.dumps(outcome, ensure_ascii=False, indent=2))
