"""Verify two US cash sessions around China's Friday close and the subsequent NAV receipts."""
import argparse
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import sys
from xml.etree import ElementTree
from zipfile import ZipFile
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from capture import jobs
from etf_cross_border_timing import gap_pct, timing_report
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha, verify_bundle

CODES = ("513500", "513100")
PRIOR, DAY = "2026-12-10", "2026-12-11"
DAYS = ("2026-12-09", PRIOR, DAY)
MARKET_RECEIPTS = "6ccaf34b6ee551d60814e0760cebf15b9ce1170e6d5696f05053e44d6ea36933"
NAV_MANIFEST = "4bcb12356d97f62e148d4d8d2001ef0f20ecbf8d729698ac9224ebd102607fcb"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def index_csv(path, code):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames == ["observation_date", code], "FRED series mismatch")
        rows = list(reader)
    require([r["observation_date"] for r in rows] == list(DAYS), "Unexpected date range")
    values = [Decimal(row[code]) for row in rows]
    require(all(x.is_finite() and x > 0 for x in values), "Invalid FRED close")
    return values


def check_issuer(path, distributed):
    with ZipFile(path) as book:
        heads = ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
        require([cell.text for cell in heads.findall(".//{*}t")] ==
                ["Trade Date", "Index Value", "Net Change", "High", "Low"], "Unknown Nasdaq workbook")
        sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
    matched = {}
    for row in sheet.findall(".//{*}row")[1:]:
        stamp, value = [cell.findtext("{*}v") for cell in row.findall("{*}c")[:2]]
        if stamp is None and value is None:
            continue
        day = (date(1899, 12, 30) + timedelta(days=int(stamp))).isoformat()
        require(day in DAYS and day not in matched, "Unexpected issuer observation")
        matched[day] = Decimal(value).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    require([matched[d] for d in DAYS] == distributed, "Nasdaq issuer and FRED closes disagree")


def nav_receipts(ready):
    folder = HERE / "capture01"
    require(sha(folder / "manifest.json") == NAV_MANIFEST, "Changed NAV snapshot")
    verify_bundle(folder)
    receipts = {row["name"]: row for row in read(folder / "requests.json")}
    expected = {name: url for name, url, _ in jobs()}
    require(receipts.keys() == expected.keys(), "Incomplete NAV query scope")
    bodies = {}
    for name, row in receipts.items():
        body = folder / (name + ".body")
        require(row["url"] == row["final_url"] == expected[name] and row["status"] == 200
                and row["curl_exit"] == 0 and row["certificate_verification_enabled"]
                and row["metrics"]["ssl_verify_result"] == 0
                and instant(row["requested_at_utc"]) <= instant(row["receivedAtUtc"]) <= ready
                and row["sha256"] == sha(body), "Invalid receipt for " + name)
        bodies[name] = read(body)
    issuer = {day: value for row in bodies["bosera_fund_nav"]["data"]["resultList"]
              for day, value in row.items()}
    require("20261211" not in issuer, "New issuer NAV requires review")
    answer = {}
    for code in CODES:
        prev_key, day_key = (f"csrc_nav_{code}_{d}_{d}" for d in ("10", "11"))
        prior = bodies[prev_key]
        target = bodies[day_key]
        require(prior["iTotalRecords"] == len(prior["aaData"]) == 1 and
                target["iTotalRecords"] == 0 and not target["aaData"], "Regulator result changed")
        row = prior["aaData"][0]
        require((row["code"], row["valuationDate"]) == (code, PRIOR), "Misdated regulator NAV")
        provider = bodies["eastmoney_history_" + code]
        require(provider["ErrCode"] == 0 and provider["TotalCount"] == len(provider["Data"]["LSJZList"]),
                "Independent history incomplete")
        vendor = {r["FSRQ"]: r["DWJZ"] for r in provider["Data"]["LSJZList"]}
        require(DAY not in vendor and vendor[PRIOR] == row["shareNetValue"], "NAV source disagreement")
        if code == "513500":
            require(issuer["20261210"] == row["shareNetValue"], "Issuer value disagreement")
        answer[code] = dict(priorDayConfirmedCny=row["shareNetValue"], fridayOfficialNavCny=None,
                            fridayIssuerFirstPublicAt=None, fridayLatestOfficialNavKnownAt1500Cny=None,
                            fridayOfficialQueryReceivedAt=receipts[day_key]["receivedAtUtc"])
    return answer


def calculate(sp, ndx, issuer, ready):
    require(sha(HERE / "market-receipts.json") == MARKET_RECEIPTS, "Changed benchmark receipts")
    receipts = {v["name"]: v for v in read(HERE / "market-receipts.json")}
    for name, path in (("sp500_fred_ubuntu", sp), ("nasdaq_fred_ubuntu", ndx)):
        receipt = receipts[name]
        require(receipt["status"] == 200 and receipt["curlExit"] == receipt["sslVerify"] == 0
                and receipt["url"] == receipt["finalUrl"] and receipt["sha256"] == sha(path)
                and instant(receipt["receivedAt"]) <= ready, "Mismatch for " + name)
    source = receipts["nasdaq_issuer"]
    require(source["status"] == 200 and instant(source["receivedAt"]) <= ready
            and source["url"] == source["finalUrl"], "Nasdaq export receipt invalid")
    # ZIP metadata can change on a fresh export. Verify all three dated index levels.
    levels = {"513500": index_csv(sp, "SP500"), "513100": index_csv(ndx, "NASDAQXNDX")}
    check_issuer(issuer, levels["513100"])
    navs = nav_receipts(ready)
    prior_study = timing_report(ROOT, ready)
    changes = {row["code"]: row for row in prior_study["changes"]}
    ny, cn = ZoneInfo("America/New_York"), ZoneInfo("Asia/Shanghai")
    def close_time(day):
        return datetime.fromisoformat(day + "T16:00:00").replace(tzinfo=ny).astimezone(cn).isoformat()
    china_close = datetime.fromisoformat(DAY + "T15:00:00").replace(tzinfo=cn)
    funds = {}
    for code in CODES:
        first, prior, friday = levels[code]
        account_quote = changes[code]
        require(account_quote["firstNavCny"] == navs[code]["priorDayConfirmedCny"]
                and account_quote["lastNavCny"] is None, "Previous audited NAV scope mismatch")
        funds[code] = dict(series="SP500 USD price index" if code == "513500" else "XNDX USD total return index",
                           priorCompletedUSSessionReturnPct=gap_pct(prior, first),
                           subsequentUSSessionReturnPct=gap_pct(friday, prior),
                           domesticEtfCloseReturnPct=account_quote["marketReturnPct"],
                           domestic1500UsdCnyChangePct=account_quote["marketFx1500ReturnPct"],
                           **navs[code], fridaySameValuationPremiumPct=None, timingAttributionCny=None)
    return dict(through=DAY, reviewedAt=ready.isoformat(), domesticClose=china_close.isoformat(),
                domesticCloseInNewYork=china_close.astimezone(ny).isoformat(),
                priorUSRegularCloseInBeijing=close_time(PRIOR), subsequentUSRegularCloseInBeijing=close_time(DAY),
                officialNavManifestSha256=NAV_MANIFEST, marketReceiptsSha256=MARKET_RECEIPTS, funds=funds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sp500-csv", required=True, type=Path)
    parser.add_argument("--nasdaq-csv", required=True, type=Path)
    parser.add_argument("--nasdaq-xlsx", required=True, type=Path)
    parser.add_argument("--seal", action="store_true", help="create a new result once at the actual verification time")
    args = parser.parse_args()
    output = HERE / "results.json"
    ready = datetime.now(timezone.utc) if args.seal else instant(read(output)["reviewedAt"])
    results = calculate(args.sp500_csv, args.nasdaq_csv, args.nasdaq_xlsx, ready)
    if args.seal:
        create(output, results)
    else:
        require(results == read(output), "Archived session comparison differs")
    print("Verified both funds and the cash-session chronology.")
