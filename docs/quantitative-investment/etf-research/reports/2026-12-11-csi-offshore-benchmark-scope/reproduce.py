"""Reproduce the eligibility checks for the two quarter-end index weights."""

import argparse
import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from pypdf import PdfReader


REPORT = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_archive(archive_root):
    request_file = REPORT / "requests.json"
    captured = json.loads(request_file.read_text(encoding="utf-8"))
    manifest = json.loads((REPORT / "manifest.json").read_text(encoding="utf-8"))
    require(hashlib.sha256(request_file.read_bytes()).hexdigest() == manifest["requests.json"], "Request log mismatch")
    for request in captured:
        body = archive_root / f"{request['name']}.body"
        raw = body.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        when = datetime.fromisoformat(request["requested_at_utc"])
        require(when.utcoffset() == timedelta(0), f"Invalid timestamp: {body.name}")
        require(request["status"] == 200 and request["exit_code"] == 0, f"Failed receipt: {body.name}")
        require(body.name in manifest and len(raw) == request["bytes"], f"Wrong receipt size: {body.name}")
        require(digest == manifest[body.name] == request["sha256"], f"Wrong SHA256: {body.name}")


def page_text(archive_root, name, page):
    return PdfReader(archive_root / f"{name}.body").pages[page - 1].extract_text()


def check_csi500(archive_root):
    product = (archive_root / "one2553_product.body").read_text(encoding="utf-8")
    require("/20261111/313007_mr.pdf" in product and "/20261009/313007_mr.pdf" in product, "Archive links missing")
    for name, report_date in [
        ("one2553_sep_control", "2026年9月30日基準"),
        ("one2553_oct_monthly", "2026年10月30日基準"),
    ]:
        text = page_text(archive_root, name, 2)
        require(report_date in text and "500指数の状況" in text, f"Missing report or index heading: {name}")
        index_section = text.split("500指数の状況", 1)[1]
        dates = re.findall(r"20\d{2}年\d{1,2}月\d{1,2}日時点", index_section)
        expected = ["2026年8月31日時点"] if name == "one2553_sep_control" else []
        require(dates == expected, f"The index section dates changed: {name}")
        rows = re.findall(r"^\s*(10|[1-9])\s+.+?\s+\d+\.\d\s*$", index_section, re.MULTILINE)
        require([int(rank) for rank in rows] == list(range(1, 11)), f"Index rows missing: {name}")
    october_cover = page_text(archive_root, "one2553_oct_monthly", 1)
    require("「配当込み」の指数に変更" in october_cover, "Missing dividend-inclusive change explanation")


def check_other_sources(archive_root):
    cgs = page_text(archive_root, "cgsi_csi1000_sep", 2)
    require("As of 30 September 2026" in cgs, "Missing CGS Q3 date")
    require("referenced to the parent ETF" in cgs and "Top 10 Holdings" in cgs, "Missing parent holdings footnote")
    ashs = PdfReader(archive_root / "dws_ashs_oct_prospectus.body")
    require(
        any(
            all(
                phrase in text for phrase in (
                    "Xtrackers Harvest CSI 500 China A-Shares Small Cap ETF",
                    "exact proportions",
                    "represented in the Underlying Index",
                )
            )
            for text in (page.extract_text() for page in ashs.pages)
        ),
        "Missing ASHS discussion of divergence from actual benchmark weights",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", required=True, type=Path)
    root = parser.parse_args().archive_root
    verify_archive(root)
    check_csi500(root)
    check_other_sources(root)
    print("Five receipts verified. CSI 500 and CSI 1000 weight date 2026-09-30 remains unverified.")
