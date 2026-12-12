"""Reconcile three managers' reported interest-rate shocks to their own fund NAVs."""
import argparse
from decimal import Decimal as D, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path
import re

from pypdf import PdfReader


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HOLDINGS = ROOT / "reports/2026-12-12-government-bonds-h1-scope/results.json"
HOLDINGS_HASH = "8e1886818ca33e71c125fa6d3ad364e8eb1952b956a3a0443b3df01d81a917ad"
# Physical PDF pages (starting at 1), table units and sign conventions.
PAGES = {"511010": (31, 14, "人民币元", "words"),
         "511160": (37, 15, "人民币元", "signed"),
         "511130": (36, 14, "人民币万元", "words")}
PERIODS = ("2026-06-30", "2025-12-31")
AMOUNT = r"-?\d{1,3}(?:,\d{3})*(?:\.\d{2})?"
CAPITAL = D("100000")


def require(ok, error):
    if not ok:
        raise ValueError(error)


def decimal(value):
    return D(value.replace(",", ""))


def amount(value, digits="0.01"):
    return str(value.quantize(D(digits), rounding=ROUND_HALF_UP))


def source_table(pdf, shock_page, nav_page, unit, convention):
    page = pdf.pages[shock_page - 1].extract_text(extraction_mode="layout")
    raw = page.split("利率风险的敏感性分析", 1)[1].split("外汇风险", 1)[0]
    compact = "".join(raw.split())
    require("单位：" + unit + "）" in compact and "其他市场" in compact and "不变" in compact,
            "Unrecognized currency unit or shock assumptions")
    dates = re.findall(r"20\d{2}年\d{1,2}月\d{1,2}日", compact)
    require([re.sub(r"\b0(?=\d)", "", d.replace("年", "-").replace("月", "-").replace("日", "")) for d in dates]
            == ["2026-6-30", "2025-12-31"], "Shocks are not for both expected period ends")
    balance = pdf.pages[nav_page - 1].extract_text(extraction_mode="layout")
    navs, = re.findall(rf"^\s*净资产合计\s+({AMOUNT})\s+({AMOUNT})\s*$", balance, re.M)
    navs = [decimal(n) for n in navs]
    require(all(n > 0 for n in navs), "Invalid balance-sheet NAV")
    multiplier = D("10000") if unit == "人民币万元" else D("1")
    shocks = {}
    for label, direction, word, sign in (("up25bp", "上升", "减少", -1), ("down25bp", "下降", "增加", 1)):
        marker = word + r"\s*约\s*" if convention == "words" else ""
        row, = re.findall(rf"^\s*(?:市场)?利率{direction}\s*25\s*个基点\s+{marker}({AMOUNT})\s+{marker}({AMOUNT})\s*$", raw, re.M)
        values = [decimal(v) * multiplier * (sign if convention == "words" else 1) for v in row]
        require(all(v*sign > 0 for v in values), "Unexpected reported shock direction")
        shocks[label] = values
    return navs, shocks


def build():
    require(sha256(HOLDINGS.read_bytes()).hexdigest() == HOLDINGS_HASH, "Holdings source changed")
    archived = json.loads(HOLDINGS.read_bytes())
    june, = [s for s in archived["periods"] if s["periodEnd"] == PERIODS[0]]
    weights = {c: D(archived["weights"][c]) for c in PAGES}
    require(weights == {"511010": D("0.25"), "511160": D("0.125"), "511130": D("0.125")}
            and sum(weights.values()) == D("0.5"), "Unexpected fixed bond sleeve")
    funds = {}
    totals = {end: {"up25bp": D(0), "down25bp": D(0)} for end in PERIODS}
    for code, (shock_page, nav_page, unit, style) in PAGES.items():
        f = june["funds"][code]
        src = f["source"]
        path = ROOT / src["path"]
        require(sha256(path.read_bytes()).hexdigest() == src["sha256"], "Source bytes differ for " + code)
        navs, shocks = source_table(PdfReader(path), shock_page, nav_page, unit, style)
        require(navs[0] == D(f["fundNavCny"]), "Interim NAV differs from verified holdings")
        by_date = {}
        for i, end in enumerate(PERIODS):
            rows = {}
            for shock, values in shocks.items():
                ratio = values[i] / navs[i]
                contribution = CAPITAL * weights[code] * ratio
                totals[end][shock] += contribution
                rows[shock] = dict(reportedFundChangeCny=amount(values[i]),
                                   pctOfFundNav=amount(100 * ratio, "0.000001"),
                                   halfInThisFundCny=amount(CAPITAL * D("0.5") * ratio),
                                   allocatedSleeveContributionCny=amount(contribution))
            by_date[end] = dict(fundNavCny=amount(navs[i]), shocks=rows)
        funds[code] = dict(sourcePath=src["path"], sha256=src["sha256"], url=src["url"],
                           publishedDate=src["publishedDate"], requestedAt=src["requestedAt"],
                           physicalPdfPages=dict(shocks=shock_page, nav=nav_page), reportedUnit=unit,
                           bondWeight=str(weights[code]), periods=by_date)
    return dict(scope="reported_fund_level_rate_scenarios", capitalCny=str(CAPITAL),
                shockBps=[25, -25], bondWeight="0.50", equityWeight="0.50",
                equityShockCny=None, totalPortfolioChangeCny=None,
                sourceReportSha256=HOLDINGS_HASH, funds=funds,
                bondOnlyContributionCny={end: {k: amount(v) for k, v in pair.items()}
                                         for end, pair in totals.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = (json.dumps(build(), indent=2, ensure_ascii=False) + "\n").encode()
    if args.check:
        require((HERE / "results.json").read_bytes() == data, "Published stress results differ")
        print("PASS: six fund-date disclosures, both signed shocks, two fixed allocation totals.")
    else:
        import sys
        sys.stdout.buffer.write(data)
