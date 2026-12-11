"""Verify the receipt, archive integrity, and dated exclusions from the index audit."""

import argparse
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def page_text(page):
    return " ".join(page.extract_text(extraction_mode="layout").split())


def verify_batches(record, archive_roots):
    for name in record["batches"]:
        batch = ROOT / name
        manifest = read_json(batch / "manifest.json")
        receipts = read_json(batch / "requests.json")
        require(
            len(manifest) == len(receipts) + 1,
            f"Receipt count differs from manifest for {name}",
        )
        for response in receipts:
            filename = f'{response["name"]}.body'
            require(manifest[filename] == response["sha256"], f"{name}/{filename}")
        for path in batch.iterdir():
            require(path.name == "manifest.json" or manifest[path.name] == sha256(path), str(path))
        if archive_roots:
            candidates = [root / name for root in archive_roots if (root / name).is_dir()]
            require(bool(candidates), f"Missing original batch {name}")
            original = candidates[0]
            require(sha256(original / "manifest.json") == sha256(batch / "manifest.json"), str(original))
            for filename, digest in manifest.items():
                require(sha256(original / filename) == digest, f"{name}/{filename}")
            for response in receipts:
                size = (original / f'{response["name"]}.body').stat().st_size
                require(size == response["bytes"], f'Unexpected byte count for {response["name"]}')


def verify_hsi_directory(record):
    metadata = ROOT / record["hsiPublicDirectory"]["batch"]
    for code in ("hsi", "hstech"):
        series, = read_json(metadata / f"{code}_daily_reports.body")
        require(series["seriesCode"] == code, f"Wrong report series for {code}")
        report, = [item for item in series["reportList"] if item["reportType"] == "con-pdf-1"]
        dates = {entry["date"] for entry in report["reportDate"]}
        expected = record["hsiPublicDirectory"]
        require(
            (min(dates), max(dates), len(dates))
            == (expected["firstDate"], expected["lastDate"], expected["dateCountPerSeries"]),
            f"Report dates differ for {code}",
        )
        require(record["targetDate"] not in dates, f"Reassess the archived evidence for {code}")
        reports = ROOT / expected["testBatch"]
        receipts = {row["name"]: row for row in read_json(reports / "requests.json")}
        require(receipts[f"{code}_november_positive"]["status"] == 200, f"Failed control for {code}")
        rejected = receipts[f"{code}_september_public_name_check"]
        require((rejected["status"], rejected["bytes"]) == (404, 0), f"Unexpected status for {code}")


def verify_dated_originals(record, archive_roots):
    import xlrd
    from pypdf import PdfReader

    def original(item):
        name = item["batch"]
        return next(root / name / item["filename"] for root in archive_roots if (root / name).is_dir())

    for code, result in record["indexes"].items():
        for evidence in result.get("archivedWorkbooks", []):
            sheet = xlrd.open_workbook(str(original(evidence))).sheet_by_index(0)
            require(set(sheet.col_values(0, start_rowx=1)) == {evidence["weightDate"].replace("-", "")}, code)
            require(set(sheet.col_values(1, start_rowx=1)) == {code}, code)
            require(sheet.nrows - 1 == evidence["securityCount"], code)
            require(len(set(sheet.col_values(4, start_rowx=1))) == evidence["securityCount"], code)
        for evidence in result.get("archivedFactsheets", []):
            year, month, day = evidence["documentDate"].split("-")
            dated = f"{year}年{int(month)}月{int(day)}日"
            require(dated in page_text(PdfReader(original(evidence)).pages[0]), code)

    review = record["hsiQuarterlyReview"]
    quarterly = PdfReader(original(review))
    require("quarter ended 30 September 2026" in page_text(quarterly.pages[0]), "Review scope")
    for page in review["reviewedWeightPages"]:
        text = page_text(quarterly.pages[page - 1])
        require("18 November 2026" in text and "Weighting" in text, f"Quarterly review page {page}")
    directory = record["hsiPublicDirectory"]
    for code in ("hsi", "hstech"):
        control = original({"batch": directory["testBatch"], "filename": f"{code}_november_positive.body"})
        text = page_text(PdfReader(control).pages[0])
        require("Weighting" in text and "20261130" in text, f"Unexpected control fields for {code}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", action="append", type=Path, default=[])
    args = parser.parse_args()
    record = read_json(ROOT / "index-followup.json")
    verify_batches(record, args.archive_root)
    verify_hsi_directory(record)
    if args.archive_root:
        verify_dated_originals(record, args.archive_root)
    print(f"Verified {len(record['batches'])} evidence batches")


if __name__ == "__main__":
    main()
