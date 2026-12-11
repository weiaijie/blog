"""Verify the additional official controls for 2026-09-30 Hong Kong index weights."""
import argparse
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json
import re

REPORT = Path(__file__).resolve().parent
ROOT = REPORT.parents[1]
PRIOR = ROOT / "reports/2026-12-12-hstech-kzz-provenance/evidence.json"


def require(value, detail):
    if not value:
        raise ValueError(detail)


def pdf_text(path, page):
    from pypdf import PdfReader

    return " ".join(PdfReader(path).pages[page - 1].extract_text().split())


def article_weights(body):
    text = body.decode()
    table = text.split("表2 四只指数前十大权重股", 1)[1].split("</figure>", 1)[0]
    rows = re.findall(r"<li>(.*?)</li>", table, flags=re.S)
    require(len(rows) == 12, "Unexpected article header, ten rows or total")
    picks = []
    for row in rows[1:-1]:
        cells = re.findall(r"<p>(.*?)</p>", row, flags=re.S)
        require(len(cells) == 8, "Unexpected constituent table columns")
        values = [re.sub(r"<[^>]*>", "", item).strip() for item in cells]
        require(re.fullmatch(r"\d+\.\d{2}%", values[5]), "Unexpected HSTECH index weight field")
        picks.append((values[4], values[5][:-1]))
    return picks


def check(raw_root=None):
    document = json.loads((REPORT / "evidence.json").read_bytes())
    prior = PRIOR.read_bytes()
    require(sha256(prior).hexdigest() == document["priorMiraeComparisonSha256"], "Prior comparison changed")
    comparison = json.loads(prior)
    by_id = {row["id"]: row for row in document["requests"]}
    require(document["targetDay"] == "2026-09-30" and document["verifiedWeightDates"] == {"HSI":None,"HSTECH":None}
            and document["readyAt"] is None, "A missing official index weight was filled")
    require(len(by_id) == 4 and all(item["status"] == 200 and item["requestedAt"] <= item["finishedAt"]
                                    for item in by_id.values()), "Incomplete actual HTTP receipts")
    current = document["windTableRows"]
    fund_rows = comparison["positions"]
    require(len(current) == len(fund_rows) == 10 and len({row["code"] for row in current}) == 10,
            "Unexpected tenth constituent")
    for ours, prior_row in zip(current,fund_rows,strict=True):
        require(ours["code"] == prior_row["code"] and ours["percent"] == prior_row["miraeFund"] == prior_row["kzz"],
                "The alternate ranked table and existing fund weights differ")
    require(sum(Decimal(row["percent"]) for row in current) == Decimal("73.19"), "Article total differs")
    if raw_root is not None:
        for key, item in by_id.items():
            body = (raw_root/(key+".body")).read_bytes()
            require(len(body) == item["bytes"] and sha256(body).hexdigest() == item["sha256"], key)
        require(article_weights((raw_root/"wind_table_mirror.body").read_bytes()) ==
                [(row["displayName"],row["percent"]) for row in current], "Actual Wind-attributed table differed")
        globalx=raw_root/"globalx_september.body"
        require("30 September 2026 (unaudited)" in pdf_text(globalx,38)
                and "13.86% 13.83%" in pdf_text(globalx,38)
                and "Hang Seng TECH ETF" in pdf_text(globalx,39)
                and "more than 10% of their respective net asset values" in pdf_text(globalx,39),
                "Global X threshold or positive control differs")
        hsbc=raw_root/"hsbc_finnish_roll.body"
        require("Monthly report 31 October 2026" in pdf_text(hsbc,1)
                and "Top 10 holdings Sector Weight (%)" in pdf_text(hsbc,3), "HSBC date or holding label differs")
        sgx=raw_root/"sgx_hsi_structured_warrant.body"
        listed=pdf_text(sgx,41).split("effective 07 September 2026",1)[1]
        require("Company Name Stock Code" in listed and "%" not in listed, "SGX index constituent table scope differs")
    print("PASS: 4 source receipts, 10 public claims match previously checked fund weights, HSI/HSTECH still unknown")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path)
    check(parser.parse_args().raw_root)
