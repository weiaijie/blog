"""Compare the publicly exported 950175 marks with the JSON feed and SSE reports."""
from argparse import ArgumentParser
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json
import re
import xml.etree.ElementTree as ET

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent
WORKBOOK_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
ROUND_TO = D("0.01")
INPUTS = {
    "../2026-12-11-etf-tracking-supplement/bonds/data/index_950175.body":
        "8d1d39349fcef178a2d19cff90e38f583892f59a16151f857f448c4ffd6de057",
    "perf-export/csi_950175_public_export.body":
        "b01c627bc285f4e5f38670dd3dd871d809efd7bff47dccd6d250672ddb91e6a8",
    "perf-export/csi_000300_positive_export.body":
        "1d519109fabcfe26f0e0acfdd009d71132265556652849c584c56729029cd012",
    "public-candidates/q1_fund_report.body":
        "4bcc4d4332da02c1a0c2376874b7b26c9cbd2ac8e1fdf209b648b3b302914bbd",
    "public-candidates/q2_fund_report.body":
        "98280de62f5e3b6ecfc1c07e1156ed70034277a74191e5fd6e64e37cf2c1dfb6",
}
INTERIM = ROOT / "../2026-12-11-etf-tracking-supplement/bonds/verified-documents/interim_511130.body"
INTERIM_SHA = "2f66a352d540385fd9fb39544e62803d8c0c285b597583a6264f7f731ddf9a78"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked(path, expected):
    require(sha256(path.read_bytes()).hexdigest() == expected, f"Unexpected bytes: {path.name}")
    return path


def verify_receipts():
    folders = {
        "perf-export": dict(csi_950175_public_export=200, csi_000300_positive_export=200),
        "public-candidates": dict(q1_fund_report=200, q2_fund_report=200),
        "alternate-series": dict(csi_bond_index_perf=404, csi_history_index=200,
                                 csi_general_perf_current_window=200),
        "licensed-product": dict(ciis_current_manual=0, ciis_previous_manual=0, ciis_eod_product=0),
    }
    for folder, expected in folders.items():
        receipt = ROOT / folder / "requests.json"
        rows = json.loads(receipt.read_bytes())
        require(len(rows) == len(expected) and {r["name"]: r["status"] for r in rows} == expected,
                f"Wrong request set or HTTP result: {folder}")
        for row in rows:
            body = ROOT / folder / (row["name"] + ".body")
            if row["name"] == "csi_general_perf_current_window":
                body = ROOT / "../2026-12-11-etf-tracking-supplement/bonds/data/index_950175.body"
            checked(body, row["sha256"])
            require(body.stat().st_size == row["bytes"], f"Wrong captured size: {row['name']}")
    found = json.loads((ROOT / "alternate-series/csi_history_index.body").read_bytes())
    require(found["code"] == "200" and found["data"] == [], "The alternate history result changed")


def sheet_rows(path):
    with ZipFile(path) as archive:
        xml = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    rows = []
    for row in xml.findall(".//m:row", WORKBOOK_NS):
        values = {}
        for cell in row:
            column = re.match(r"[A-Z]+", cell.attrib["r"]).group()
            values[column] = cell.findtext("m:is/m:t", None, WORKBOOK_NS) or cell.findtext(
                "m:v", None, WORKBOOK_NS)
        rows.append(values)
    require(
        [rows[0][key] for key in "ABJKL"] == [
            "日期Date", "指数代码Index Code", "收盘Close", "涨跌Change", "涨跌幅(%)Change(%)"],
        "Workbook schema changed",
    )
    return rows[1:]


def report_returns(path, page, period, period_proof):
    reader = PdfReader(path)
    context = re.sub(r"\s+", "", reader.pages[1].extract_text())
    require(period_proof in context, "The official accounting period is missing")
    body = re.sub(r"\s+", "", reader.pages[page - 1].extract_text())
    pattern = rf"{period}(-?[0-9.]+)%(-?[0-9.]+)%(-?[0-9.]+)%(-?[0-9.]+)%"
    match = re.search(pattern, body)
    require(match is not None, "The official return row is missing")
    return dict(fundReturnPct=match[1], benchmarkReturnPct=match[3], pdfPage=page)


def pct_return(first, last):
    return (D(last) / D(first) - 1) * 100


def rounded(value):
    return str(value.quantize(ROUND_TO, ROUND_HALF_UP))


def interval_result(rows, start, end, disclosed):
    sub = [r for r in rows if start <= r["tradeDate"] <= end]
    require(start == sub[0]["tradeDate"] and end == sub[-1]["tradeDate"], "Missing endpoints")
    quoted_points = pct_return(sub[0]["close"], sub[-1]["close"])
    unanchored = pct_return(sub[1]["close"], sub[-1]["close"])
    quoted_changes = D(1)
    for row in sub[1:]:
        quoted_changes *= 1 + row["changePct"] / 100
    quoted_changes = (quoted_changes - 1) * 100
    return dict(
        start=start, end=end, marks=len(sub), dailyReturns=len(sub)-1,
        startClose=str(sub[0]["close"]), endClose=str(sub[-1]["close"]),
        firstInPeriod=sub[1]["tradeDate"], usingFirstInPeriodPct=str(unanchored),
        pricesReturnPct=str(quoted_points), pricesReturnDisplayedPct=rounded(quoted_points),
        compoundedRoundedDailyChangePct=str(quoted_changes),
        compoundedRoundedDailyChangeDisplayedPct=rounded(quoted_changes),
        disclosure=disclosed,
    )


def run(interim):
    paths = {key: checked(ROOT / key, sha) for key, sha in INPUTS.items()}
    checked(interim, INTERIM_SHA)
    verify_receipts()
    body = json.loads(paths["../2026-12-11-etf-tracking-supplement/bonds/data/index_950175.body"].read_bytes(),
                      parse_float=D, parse_int=D)
    require(body["code"] == "200" and body["success"] is True, "CSI JSON not successful")
    marks = body["data"]
    sheet = sheet_rows(paths["perf-export/csi_950175_public_export.body"])
    control = sheet_rows(paths["perf-export/csi_000300_positive_export.body"])
    require([(row["A"], row["B"]) for row in control] == [
        ("20260629", "000300"), ("20260630", "000300")], "No valid control")
    require(len(marks) == len(sheet) == 117, "Unexpected point count")
    require([row["tradeDate"] for row in marks] == sorted({row["tradeDate"] for row in marks}),
            "Unexpected trading date order or duplicates")
    direct_fields = {"A": "tradeDate", "B": "indexCode", "C": "indexNameCnAll"}
    fields = {"G": "open", "H": "high", "I": "low", "J": "close", "K": "change",
              "L": "changePct", "M": "tradingVol", "N": "tradingValue", "O": "consNumber"}
    for xlsx, row in zip(sheet, marks, strict=True):
        require(row["indexCode"] == "950175" and row["indexNameCnAll"] == "上证30年期国债指数",
                "Wrong benchmark family")
        require(all(xlsx[k] == row[v] for k, v in direct_fields.items()),
                "Date or index name mismatched between CSI channels")
        require(all((D(xlsx[k]) if xlsx[k] is not None else None) == row[v]
                    for k, v in fields.items()), "CSI public channel numbers differ")
        require(all(re.fullmatch(r"-?[0-9]+\.[0-9]{2}", xlsx[k]) for k in "JKL"),
                "Quoting precision changed")

    q1 = report_returns(paths["public-candidates/q1_fund_report.body"], 3, "过去三个月",
                        "本报告期自2026年1月1日起至3月31日止")
    q2_path = paths["public-candidates/q2_fund_report.body"]
    q2_period = "本报告期自2026年4月1日起至6月30日止"
    q2 = report_returns(q2_path, 4, "过去三个月", q2_period)
    q2_ytd = report_returns(q2_path, 4, "过去六个月", q2_period)
    h1 = report_returns(interim, 7, "过去六个月", "本报告期自2026年1月1日起至6月30日止")
    require({k: v for k, v in q2_ytd.items() if k != "pdfPage"} ==
            {k: v for k, v in h1.items() if k != "pdfPage"},
            "Q2 year-to-date and interim reports disagree")

    deltas = []
    pct_deltas = []
    for earlier, later in zip(marks[:-1], marks[1:], strict=True):
        close_diff = later["close"] - earlier["close"]
        deltas.append(later["change"] - close_diff)
        quote_change = D(rounded(pct_return(earlier["close"], later["close"])))
        pct_deltas.append(later["changePct"] - quote_change)
    require(set(deltas) == set(pct_deltas) == {-ROUND_TO, D(0), ROUND_TO},
            "Unexpected daily rounding differences")
    return dict(
        benchmarkCode="950175", benchmark="上证30年期国债指数收益率",
        gate="blocked", actualHigherPrecisionSeries=None, annualizedTrackingErrorPct=None,
        officialExcelAndJsonRowsConfirmed=len(marks), officialExcelCloseDecimalPlaces=2,
        h1=interval_result(marks, "20251231", "20260630", h1),
        q1=interval_result(marks, "20251231", "20260331", q1),
        q2=interval_result(marks, "20260331", "20260630", q2),
        q2ReportH1=q2_ytd,
        dailyReportVsTwoDisplayedCloses={
            "changePointsDifferences": {str(k): deltas.count(k) for k in [-ROUND_TO, D(0), ROUND_TO]},
            "changePctDifferencesPp": {str(k): pct_deltas.count(k) for k in [-ROUND_TO, D(0), ROUND_TO]},
        },
        inputSha256={**INPUTS, "../2026-12-11-etf-tracking-supplement/bonds/verified-documents/interim_511130.body": INTERIM_SHA},
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--interim", type=Path, default=INTERIM,
                        help="Override the path of the already-sealed interim report.")
    args = parser.parse_args()
    with localcontext() as context:
        context.prec = 48
        print(json.dumps(run(args.interim), ensure_ascii=False, indent=2))
