"""Verify what the public CSI endpoints can establish about 30 September 2026."""

import argparse
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pypdf import PdfReader
import xlrd

REPORT = Path(__file__).resolve().parent
TARGET = "2026-09-30"
CONTROL_DATE = "2026-11-30"
INDEXES = {"000905": "中证500", "000852": "中证1000", "000015": "上证红利"}
CONTROLS = ("000300", *INDEXES)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def capture_files(archive):
    inventories, receipts = {}, {}
    for folder in sorted(REPORT.glob("capture-*")):
        manifest_path = folder / "manifest.json"
        manifest = read(manifest_path)
        requests = folder / "requests.json"
        require(sha(requests) == manifest["requests.json"], f"Request log changed for {folder.name}")
        rows = {row["name"]: row for row in read(requests)}
        require(set(manifest) == {name + ".body" for name in rows}.union({"requests.json"}),
                f"Request inventory differs for {folder.name}")
        require(set(p.name for p in folder.glob("*.body")).issubset(manifest), f"Unexpected body for {folder.name}")
        for name, row in rows.items():
            filename = name + ".body"
            require(row["sha256"] == manifest[filename], f"Manifest and request differ for {name}")
            path = folder / filename
            if not path.is_file() and archive is not None:
                path = archive / folder.name / filename
                require(path.is_file(), f"Archive original absent from {folder.name}: {filename}")
            if path.is_file():
                require(sha(path) == row["sha256"] and path.stat().st_size == row["bytes"], f"Bytes differ for {name}")
        inventories[folder.name] = sha(manifest_path)
        receipts[folder.name] = rows
    return inventories, receipts


def assess(archive=None):
    manifests, receipts = capture_files(archive)
    official_dir = "capture-official-directory-ubuntu"
    observed_dir = REPORT / official_dir
    workbook_paths = {}
    top10 = {}
    for code in CONTROLS:
        name = "detail_" + code
        row = receipts[official_dir][name]
        document = read(observed_dir / (name + ".body"))
        resources = document["data"]["样本权重"]
        require(row["status"] == 200 and document["success"] is True and len(resources) == 1,
                f"Official CSI weight directory changed for {code}")
        uri = urlsplit(resources[0]["filePath"])
        requested = datetime.fromisoformat(row["requested_at_utc"]).astimezone(ZoneInfo("Asia/Shanghai"))
        url_time = datetime.strptime(uri.query, "%Y%m%d%H%M%S").replace(tzinfo=requested.tzinfo)
        require(uri.hostname == "oss-ch.csindex.com.cn" and uri.path.endswith("/" + code + "closeweight.xls")
                and url_time.date() == requested.date(), f"Expected a current download route for {code}")
        workbook_paths[code] = dict(workbookUrl=resources[0]["filePath"], observedAtUtc=row["requested_at_utc"],
                                    publicHistoricalAlternatives=0, queryArgument=uri.query, queryTimeIsDataDate=False)
        top10[code] = {}
        for flavor in ("live", "observation"):
            name = f"top10_{flavor}_{code}"
            row = receipts["capture-public-top10"][name]
            result = read(REPORT / "capture-public-top10" / (name + ".body"))
            require(row["status"] == 200 and result["code"] == "500"
                    and result["success"] is False and result["data"] is None,
                    f"Unexpected top-ten business result for {code}")
            top10[code][flavor] = dict(httpStatus=row["status"], businessCode=result["code"],
                                     observedAtUtc=row["requested_at_utc"], snapshotDate=None)

    first_reports = REPORT / "capture-designated-files"
    rows = receipts[first_reports.name]
    pdf_name = "csi_facts_000852_zh_cn"
    pdf = PdfReader(first_reports / (pdf_name + ".body"))
    page = "".join(pdf.pages[1].extract_text().split())
    require("十大权重股" in page and re.findall(r"20\d\d年\d+月\d+日", page) == ["2026年11月30日"],
            "CSI 1000 factsheet is not the dated wrong-month control")
    xls_name = "csi_current_weight_000015"
    book = xlrd.open_workbook(file_contents=(first_reports / (xls_name + ".body")).read_bytes())
    sheet = book.sheet_by_index(0)
    identities = {(str(sheet.cell_value(i, 0)), str(sheet.cell_value(i, 1))) for i in range(1, sheet.nrows)}
    require(identities == {("20261130", "000015")} and sheet.nrows == 51,
            "SSE Dividend sample workbook is not the known 50-row later control")
    control = {name: dict(dataDate=CONTROL_DATE, originalSha256=rows[name]["sha256"],
                          observedAtUtc=rows[name]["requested_at_utc"], matchesTarget=False)
               for name in (pdf_name, xls_name)}
    control[xls_name]["securityRows"] = sheet.nrows - 1

    crawls = {}
    for code in INDEXES:
        crawls[code] = {}
        for family in ("weight", "pdf"):
            name = f"commoncrawl_{family}_{code}"
            row = rows[name]
            if row["status"] == 404:
                body = read(first_reports / (name + ".body"))
                require("No Captures found" in body["message"], "Archive did not report an empty index")
            crawls[code][family] = dict(httpStatus=row["status"], observedAtUtc=row["requested_at_utc"],
                                        captureFound=False)
    require(rows["csi_joint_september_monthly"]["status"] == 200, "Joint CSI September source not received")
    return dict(
        schemaVersion=1, targetWeightDate=TARGET, verifiedIndexes=0,
        indexes={code: dict(indexName=name, status="unknown", fullWeightDate=None, top10=None,
                            evidenceReadyAt=None, firstPublishedAt=None) for code, name in INDEXES.items()},
        jointMonthly=dict(publishedDate="2026-10-21", selectedIndexWeightTables=["000300", "000906", "000001", "000010", "000009"],
                          observedAtUtc=rows["csi_joint_september_monthly"]["requested_at_utc"]),
        officialWorkbookDirectories=workbook_paths, currentDateControls=control,
        publicTop10Endpoint=top10, octoberCommonCrawlIndex=crawls, captureManifests=manifests,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--archive-root", type=Path)
    args = parser.parse_args()
    body = (json.dumps(assess(args.archive_root), indent=2, ensure_ascii=False) + "\n").encode()
    if args.output:
        with args.output.open("xb") as out:
            out.write(body)
    else:
        require(body == (REPORT / "source-status.json").read_bytes(), "Source assessment does not reproduce")
        print("CSI source inventories and two wrong-month controls verified; zero new September weights")


if __name__ == "__main__":
    main()
