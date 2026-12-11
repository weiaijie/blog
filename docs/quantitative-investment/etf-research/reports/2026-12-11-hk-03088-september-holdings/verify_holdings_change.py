"""Verify the same manager's 513180 holdings across its June and September 2026 reports."""

import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
from etf_expansion_holdings import position, section
from market_holdings import NUMBER, num, pct, published_row

H1_PATH = "reports/2026-12-11-expansion-513180/evidence/interim_2026.body"
Q3_PATH = "data/snapshots/20261211T070616Z-q3-pdf-and-price-retry/q3_513180.body"
PILOT_PATH = "reports/2026-12-11-etf-holdings-pilot/holdings.json"
GEOGRAPHY = "香港联合交易所中国香港"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def capture(archive):
    manifests, requests = {}, {}
    for folder in sorted(HERE.glob("capture-*")):
        manifest = read(folder / "manifest.json")
        rows = read(folder / "requests.json")
        require(sha(folder / "requests.json") == manifest["requests.json"]
                and set(manifest) == {row["name"] + ".body" for row in rows} | {"requests.json"}
                and {file.name for file in folder.glob("*.body")}.issubset(manifest), "Capture inventory differs")
        manifests[folder.name] = sha(folder / "manifest.json")
        for row in rows:
            name = row["name"]
            require(name not in requests and manifest[name + ".body"] == row["sha256"], "Receipt and manifest differ")
            path = folder / (name + ".body")
            if not path.is_file() and archive:
                path = archive / folder.name / path.name
                require(path.is_file(), f"Missing retained response {name}")
            if path.is_file():
                require(sha(path) == row["sha256"] and path.stat().st_size == row["bytes"], f"Response differs for {name}")
            requests[name] = row, path if path.is_file() else None
    return manifests, requests


def report_fields(path, date_label, unique_holdings):
    texts = [page.extract_text() for page in PdfReader(path).pages]
    text = "\n".join(texts[3:] if unique_holdings else texts)
    require(date_label in "".join(texts[0].split()), f"Wrong filing date in {path.name}")
    nav_match, = re.findall(r"期末基金资产净值\s*([\d,]+\.\d+)", text)
    shares_match, = re.findall(r"报告期期末基金份额总额\s*([\d,]+\.\d+)", text)
    nav, shares = num(nav_match), num(shares_match)
    start, end = ("7.10", "7.11") if unique_holdings else ("5.9", "5.10")
    nested_text = "".join(section(text, start, end).split())
    nested = re.search(r"华夏恒生科技指数ETFQDII交易型开放式华夏基金[（(]香港[）)]有限公司"
                       + NUMBER + r"(\d{1,2}\.\d{2})", nested_text)
    require(nested is not None, "Parent's nested fund disclosure was not found")
    nested_amount, nested_reported = map(num, nested.groups())
    require(pct(nested_amount, nav) == nested_reported, "Parent nested position fails NAV reconciliation")

    start, end = ("7.4.1", "7.5") if unique_holdings else ("5.4.1", "5.5")
    positions_text = "".join(section(text, start, end).split())
    codes = re.findall(r"(\d{5})" + GEOGRAPHY, positions_text)
    require(len(codes) == len(set(codes)) == (31 if unique_holdings else 10), "Unexpected holdings coverage")
    rows = {code: position(code, "", *published_row(positions_text, code, GEOGRAPHY), nav, "HK", rank)
            for rank, code in enumerate(codes, 1)}
    if unique_holdings:
        total = re.search(r"(?m)^\s*中国香港\s+" + NUMBER, text)
        require(total is not None and num(total[1]) == sum(row["fair_value_cny"] for row in rows.values()),
                "All June securities must reconcile to the reported Hong Kong investment total")
    return dict(navCny=nav, fundUnits=shares, nestedFairValueCny=nested_amount,
                nestedReportedPercentage=nested_reported, nestedNavFraction=nested_amount / nav), rows


def nested_exposure(before, after):
    start, end = before["nestedFairValueCny"], after["nestedFairValueCny"]
    old_nav, new_nav = before["navCny"], after["navCny"]
    numerator = (end - start) / old_nav
    denominator = end * (1 / new_nav - 1 / old_nav)
    total = after["nestedNavFraction"] - before["nestedNavFraction"]
    require(abs(total - numerator - denominator) < Decimal("1e-25"), "Nested relative weight change does not reconcile")
    return dict(fairValueChangeCny=end - start, navFractionChange=total,
                changeAtJuneNav=numerator, changedNavDenominatorEffect=denominator)


def build(archive):
    manifests, requests = capture(archive)
    h1_receipt, _ = requests["sse_513180_h1"]
    q2_receipt, q2_original = requests["sse_513180_q2"]
    catalogue_row, catalogue_path = requests["sse_513180_h1_catalog"]
    catalog = read(catalogue_path)
    issues = {row["SSEDATE"]: row for row in catalog["result"] if row["ORG_BULLETIN_TYPE_DESC"] in ("中期报告", "季度报告")}
    for day, receipt in (("2026-08-31", h1_receipt), ("2026-07-21", q2_receipt)):
        require(issues[day]["SECURITY_CODE"] == "513180" and receipt["url"] == "https://www.sse.com.cn" + issues[day]["URL"]
                and receipt["status"] == 200 and receipt["exit_code"] == 0, "Catalog and PDF scope differ")

    require(sha(ROOT / H1_PATH) == h1_receipt["sha256"], "Fetched H1 report differs from the earlier sealed source")
    pilot = read(ROOT / PILOT_PATH)["funds"]["513180"]
    require(pilot["source"]["sha256"] == sha(ROOT / Q3_PATH), "Q3 report differs from published holdings source")
    before, june = report_fields(ROOT / H1_PATH, "2026年6月30日", True)
    after, september = report_fields(ROOT / Q3_PATH, "2026年9月30日", False)
    if q2_original is not None:
        q2, june_top10 = report_fields(q2_original, "2026年6月30日", False)
        require(q2 == before and list(june.items())[:10] == list(june_top10.items()), "Q2 and H1 observations differ")
    require(after["nestedNavFraction"] == Decimal(pilot["complementary_disclosure"]["nested_fund"]["nav_fraction"]),
            "Nested September fraction differs from the published NAV check")
    equity = []
    for expected in pilot["positions"]:
        code, name = expected["code"], expected["name"]
        old, new = june[code], september[code]
        require(all(Decimal(expected[field]) == new[field] for field in
                    ("quantity", "fair_value_cny", "nav_fraction")), f"Prior Q3 export differs for {code}")
        equity.append(dict(code=code, name=name, juneRank=old["disclosure_rank"],
                           septemberRank=new["disclosure_rank"], juneHoldingShares=old["quantity"],
                           septemberHoldingShares=new["quantity"], juneNavFraction=old["nav_fraction"],
                           septemberNavFraction=new["nav_fraction"], holdingShareChange=new["quantity"] - old["quantity"]))
    earlier_top10 = set(list(june)[:10])
    latest_top10 = set(september)
    mirror = {}
    for name in ("fsm_issuer_03088", "fsm_old_mirror", "fsm_hk_direct"):
        receipt, path = requests[name]
        require(receipt["status"] == 200 and receipt["sha256"] == requests["fsm_issuer_03088"][0]["sha256"],
                "October issuer factsheet mirror response differs")
        if path is not None:
            pdf = PdfReader(path)
            require(len(pdf.pages) == 2 and all(re.search(r"As of\s+30 Oct 2026", page.extract_text()) for page in pdf.pages)
                    and "Top 10 Holdings" in pdf.pages[1].extract_text(), "Returned manager PDF is not the October version")
        mirror[name] = dict(receipt=receipt, actualDataDate="2026-10-30")
    old_direct_rank = {code: item["disclosure_rank"] for code, item in june.items() if code not in latest_top10}
    return dict(
        schemaVersion=1, domesticEtf="513180", nestedEtf="03088", requiredNestedObservationDate="2026-09-30",
        verifiedNestedSeptemberPositions=None, nestedSeptemberStatus="unverified_original_not_obtained",
        sourceHashes={"junePublished": sha(ROOT / H1_PATH), "septemberPublished": sha(ROOT / Q3_PATH),
                      "septemberPriorTable": sha(ROOT / PILOT_PATH)},
        sourceControls=dict(juneReport=h1_receipt, juneQuarterlyCorroboration=q2_receipt, sseCatalog=catalogue_row),
        statusByPeriod={"2026-06-30": before, "2026-09-30": after},
        nestedExposureChange=nested_exposure(before, after),
        directlyHeldEquities=dict(juneListedRows=len(june), septemberListedRows=len(september),
                                  septemberTopTenEntriesPreviouslyBelowRankTen=sorted(latest_top10 - earlier_top10),
                                  juneTopTenOutsideSeptemberTopTen=sorted(earlier_top10 - latest_top10),
                                  juneDirectDisclosureRanksOutsideSeptemberTopTen=old_direct_rank,
                                  securitiesListedInBoth=equity),
        octoberIssuerFactSheet=mirror, captureManifests=manifests,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    body = (json.dumps(build(args.archive_root), ensure_ascii=False, indent=2, default=str) + "\n").encode()
    if args.output:
        with args.output.open("xb") as f:
            f.write(body)
    else:
        require(body == (HERE / "holdings-change.json").read_bytes(), "Reproduced position change differs")
        print("Verified official 513180 holdings changes; 03088 September constituent original remains unknown")


if __name__ == "__main__":
    main()
