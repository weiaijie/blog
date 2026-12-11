"""Verify the joint-publisher CSI 300 month-end table and same-day price controls."""

import argparse
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re

REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
MONTHLY = "20261211T100737Z-csi-native-monthly"
ORIGINALS = "20261211T100836Z-csi-q3-weight-primary"
PRICES = "20261211T101005Z-csi-sep-close-anchors"
TARGET = "2026-09-30"
EDITION = "2026-10-21"
NAME_TO_TICKER = {
    "中际旭创": "300308", "贵州茅台": "600519", "宁德时代": "300750", "中国平安": "601318",
    "新易盛": "300502", "招商银行": "600036", "紫金矿业": "601899", "药明康德": "603259",
    "美的集团": "000333", "长江电力": "600900",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_bytes(), parse_float=Decimal)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def receipts(archive_root):
    verified = {}
    for batch in sorted(path for path in REPORT.glob("20*") if path.is_dir()):
        manifest = read_json(batch / "manifest.json")
        request_file = batch / "requests.json"
        require(digest(request_file) == manifest["requests.json"], f"{batch.name} request seal")
        entries = read_json(request_file)
        require(len(entries) + 1 == len(manifest), f"{batch.name} manifest coverage")
        if archive_root and (archive_root / batch.name).is_dir():
            original_set = archive_root / batch.name
            require(digest(original_set / "manifest.json") == digest(batch / "manifest.json"), batch.name)
            for name, checksum in manifest.items():
                require(digest(original_set / name) == checksum, f"{batch.name}/{name}")
        for entry in entries:
            filename = entry["name"] + ".body"
            checksum = manifest[filename]
            require(checksum == entry["sha256"], filename)
            local = batch / filename
            if local.is_file():
                require(digest(local) == checksum and local.stat().st_size == entry["bytes"], str(local))
            verified[(batch.name, entry["name"])] = dict(
                batch=batch.name, filename=filename, url=entry["url"], requested_at_utc=entry["requested_at_utc"],
                status=entry["status"], sha256=checksum, bytes=entry["bytes"],
            )
    return verified


def parse_monthly_html(raw):
    text = raw.decode("utf-8")
    require(f"/2026-10/21/11/2026102111_pdf.htm" in text, "The newspaper edition is not bound")
    contents = [unescape(s).strip() for s in re.findall(r"<P>([^<>]*)</P>", text, re.IGNORECASE)]
    require("中证指数有限公司、上海证券报联合推出" in text and "中证指数月度报告（9月）" in text,
            "The month and co-publishers are not bound")
    require("交易日数：21" in contents, "Unexpected monthly observation count")
    section = contents[contents.index("权重最大10只股票"):contents.index("表现最强10只股票")]
    require("沪深300 中证800 上证指数 上证180 上证380" in section, "The leading table column is not CSI 300")
    prefix = r"^(\S+)\s+(\d+(?:\.\d+)?)\s+-?\d+(?:\.\d+)?%\s+(\d+(?:\.\d+)?)%"
    rows = [match.groups() for line in section if (match := re.match(prefix, line))]
    require(len(rows) == 10, "The CSI 300 column did not yield ten rows")
    require(any("4357.62" in paragraph for paragraph in contents if paragraph.startswith("沪深300 ")),
            "The CSI 300 monthly closing mark is absent")
    return rows


def sse_close(path, code):
    payload = read_json(path)
    require(payload["code"] == code, f"Wrong SSE security {code}")
    row, = [row for row in payload["kline"] if row[0] == 20260930]
    return Decimal(row[4])


def security_close(code, name):
    if code.startswith("6"):
        return sse_close(REPORT / PRICES / f"sse_{code}.body", code)
    record = read_json(REPORT / PRICES / f"szse_{code}.body")["data"]
    require((record["code"], record["name"]) == (code, name), f"Wrong SZSE security {code}")
    row, = [row for row in record["picupdata"] if row[0] == TARGET]
    opening, closing, low, high = map(Decimal, row[1:5])
    require(low <= min(opening, closing) <= max(opening, closing) <= high, f"Invalid SZSE price for {code}")
    return closing


def build(verified, rows, ready):
    fund_doc = PROJECT / "reports/2026-12-11-etf-holdings-pilot/holdings.json"
    quarter = read_json(fund_doc)
    require(quarter["period_end"] == TARGET, "The fund report and index period differ")
    fund = quarter["funds"]["510300"]
    report_source = fund["source"]
    require(digest(PROJECT / report_source["path"]) == report_source["sha256"], "Fund source PDF differs")
    actual = {row["code"]: row for row in fund["positions"] if row["role"] == "primary"}
    nav = Decimal(fund["net_assets_cny"])
    require(len(rows) == len(actual) == 10, "Incorrect index or fund disclosure row count")
    top, matching = [], []
    for rank, (name, close, weight) in enumerate(rows, 1):
        code = NAME_TO_TICKER[name]
        holding = actual[code]
        fair_value = Decimal(holding["fair_value_cny"])
        require(holding["name"] == name and holding["disclosure_rank"] == rank, f"Fund identity or rank differs for {code}")
        require(Decimal(close) == security_close(code, name) == fair_value / Decimal(holding["quantity"]),
                f"The same-day exchange and fund closing marks differ for {code}")
        top.append(dict(rank=rank, ticker=code, name=name, weightPercent=weight, closeCny=close))
        matching.append(dict(ticker=code, fundDisclosureRank=holding["disclosure_rank"],
                             fundReportedNavPercent=holding["reported_nav_pct"],
                             fundFairValueCny=holding["fair_value_cny"]))
    weights = [Decimal(row["weightPercent"]) for row in top]
    require(weights == sorted(weights, reverse=True) and len({row["ticker"] for row in top}) == 10, "Invalid index ranking")
    index_close = sse_close(REPORT / ORIGINALS / "sse_000300_sep_control.body", "000300")
    require(index_close.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) == Decimal("4357.62"),
            "Exchange September close differs from the issuer bulletin")
    sources = [
        verified[MONTHLY, "csi_monthly_sep_cnstock"],
        verified[ORIGINALS, "csi_sep_original_pdf"],
        verified[ORIGINALS, "csi_sep_weight_chart"],
        verified[ORIGINALS, "sse_000300_sep_control"],
    ]
    price_sources = [row for (batch, _), row in verified.items() if batch == PRICES]
    point = datetime.fromisoformat(ready)
    require(point.utcoffset() is not None and all(row["status"] == 200 and
        datetime.fromisoformat(row["requested_at_utc"]) < point for row in sources + price_sources),
        "Readiness precedes a source request or does not use approved responses")
    return dict(
        targetWeightDate=TARGET, indexCode="000300", evidenceReadyAt=ready,
        evidence=dict(
            etf="510300", index="沪深300", status="verified", weightDate=TARGET,
            totalTop10WeightPercent=str(sum(weights)), top10=top, sources=sources, publishedDate=EDITION,
            reportPeriod="2026-09", periodEndBasis="co-published monthly table and ten exact exchange closing marks",
            firstPublicationTimestamp=None, weightDenominator="index", quotientForTradingSignals=False,
        ),
        controls=dict(indexClosePoints=str(index_close), printedClosePoints="4357.62",
                      independentlyMatchedSecurityCloses=len(top), sources=price_sources),
        matchedFund=dict(
            etf="510300", periodEnd=TARGET, weightDenominator="fund_net_assets", source=report_source,
            netAssetsCny=fund["net_assets_cny"],
            totalTenShareNavPercent=str((sum(Decimal(row["fundFairValueCny"]) for row in matching)
                                        / nav * 100).quantize(Decimal("0.00000001"))),
            positions=matching,
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path, help="also read the original co-published page and full response bytes")
    args = parser.parse_args()
    saved = read_json(REPORT / "index-update.json")
    verified = receipts(args.archive_root)
    if args.archive_root:
        src = args.archive_root / MONTHLY / "csi_monthly_sep_cnstock.body"
        source = verified[MONTHLY, "csi_monthly_sep_cnstock"]
        require(digest(src) == source["sha256"], "The archived issuer text differs")
        rows = parse_monthly_html(src.read_bytes())
    else:
        rows = [(row["name"], row["closeCny"], row["weightPercent"]) for row in saved["evidence"]["top10"]]
    require(build(verified, rows, saved["evidenceReadyAt"]) == saved, "The published index evidence differs")
    print("Verified CSI 300 weights, ten exchange closes, and separate net-asset weights")


if __name__ == "__main__":
    main()
