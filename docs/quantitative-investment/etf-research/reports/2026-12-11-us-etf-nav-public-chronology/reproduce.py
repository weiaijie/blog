"""Reconcile source receipts, valuation dates, PCFs and exchange quote statistics."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

REPORT = Path(__file__).resolve().parent
EARLIER = REPORT.parent / "2026-12-11-us-etf-nav-after-close"
CHINA = timezone(timedelta(hours=8))
DATES = ("2026-12-10", "2026-12-11")
CODES = ("513500", "513100")
PUBLICATION_FIELDS = ("reportSendDate", "uploadDate", "uploadDatetime", "importDatetime", "propertyTime")


def read_json(body):
    return json.loads(body, parse_float=Decimal)


def beijing(raw):
    return datetime.fromisoformat(raw).astimezone(CHINA).isoformat()


def iso_day(compact):
    return datetime.strptime(str(compact), "%Y%m%d").date().isoformat()


def money(value):
    return format(Decimal(value), ".4f")


def premium(close, reference):
    return format(100 * (Decimal(close) / Decimal(reference) - 1), ".6f")


def verify_body(body, receipt):
    assert len(body) == receipt["size"] and sha256(body).hexdigest() == receipt["sha256"]
    assert datetime.fromisoformat(receipt["startedAt"]) <= datetime.fromisoformat(receipt["receivedAt"])
    return body


def pcf(archive, receipt, code, day):
    group, prefix = ("matched", "bosera_pcf") if code == "513500" else ("initial", "gt_pcf")
    raw = verify_body(archive.read(f"{group}/{prefix}_{day[5:].replace('-', '')}.body"), receipt)
    xml = ElementTree.fromstring(raw)
    assert xml.tag == "SSEPortfolioCompositionFile"
    assert xml.findtext("FundInstrumentID") == code and iso_day(xml.findtext("TradingDay")) == day
    value = money(xml.findtext("NAV"))
    assert money(Decimal(xml.findtext("NAVperCU")) / Decimal(xml.findtext("CreationRedemptionUnit"))) == value
    modified = receipt["headers"]["Last-Modified"]
    return dict(
        appliesOn=day,
        valuationDay=iso_day(xml.findtext("PreTradingDay")),
        unitNavCny=value,
        fileLastModifiedAt=None if modified is None else parsedate_to_datetime(modified).astimezone(CHINA).isoformat(),
        fetchedAt=beijing(receipt["receivedAt"]),
        firstPublicAt=None,
    )


def eid(rows, code):
    assert rows["iTotalRecords"] == len(rows["aaData"])
    result = {}
    for row in rows["aaData"]:
        assert row["code"] == code and not any(row[field] for field in PUBLICATION_FIELDS)
        result[row["valuationDate"]] = money(row["shareNetValue"])
    return result


def check_iopv(read, code):
    primary = read(f"sse-day-{code}")
    control = read(f"sse-day-reorder-{code}")
    assert primary["code"] == control["code"] == code
    days = {}
    for row, alternate in zip(primary["kline"], control["kline"], strict=True):
        compact, close, iopv, as_of, previous_close_iopv = row
        assert [compact, iopv, close, previous_close_iopv, as_of] == alternate
        day = iso_day(compact)
        if day in DATES:
            assert as_of is None
            days[day] = (money(close), money(iopv))
    snap = read(f"sse-snap-{code}")["snap"]
    assert snap[0] == code and iso_day(snap[1]) == DATES[-1]
    assert (money(snap[3]), money(snap[5])) == days[DATES[-1]]
    minute = read(f"sse-minute-{code}")
    assert minute["code"] == code and iso_day(minute["date"]) == DATES[-1]
    at_close, = (row for row in minute["line"] if row[0] == 150000)
    assert money(at_close[1]) == days[DATES[-1]][0]
    assert all(row[-1] is None for row in minute["line"])
    return days, {
        "valuationDate": DATES[-1],
        "marketSnapshotTime": datetime.strptime(str(snap[2]), "%H%M%S").time().isoformat(),
        "snapshotIopvCny": money(snap[5]),
        "minuteRows": len(minute["line"]),
        "minuteRowsWithIopv": 0,
        "minuteIopvAt1500Cny": None,
    }


def build(archive, prior, receipts):
    checks = {row["name"]: row for row in receipts}
    public = {r["name"] for r in receipts if r["archiveLocation"] == "report_zip"}
    assert set(archive.namelist()) == {name + ".raw" for name in public}
    assert all(checks[name]["status"] == 200 for name in public)
    data = {
        name: read_json(verify_body(archive.read(name + ".raw"), checks[name]))
        for name in public
    }
    read = data.__getitem__
    bosera = read("bosera-nav")
    assert bosera["retCode"] == "0"
    track = bosera["data"]
    assert track["title"] == "\u5355\u4f4d\u51c0\u503c"
    bosera_nav = {iso_day(k): money(v) for row in track["resultList"] for k, v in row.items()}
    control = eid(read("csrc-nav-511010-10-10"), "511010")
    assert control == {DATES[0]: "141.8140"}
    quotes = {}
    market = {}
    for code in CODES:
        reported = eid(read(f"csrc-nav-{code}-08-11"), code)
        assert set(reported) == {"2026-12-08", "2026-12-09"}
        for day in DATES:
            date = day[-2:]
            assert eid(read(f"csrc-nav-{code}-{date}-{date}"), code) == {}
        vendor = {row["FSRQ"]: money(row["DWJZ"]) for row in read(f"vendor-{code}")["Data"]["LSJZList"]}
        assert all(vendor[day] == value for day, value in reported.items())
        price, market[code] = check_iopv(read, code)
        sse_key = "sse-pcf-live-sp500" if code == "513500" else "sse-pcf-live-nasdaq"
        exchange, = read(sse_key)["result"]
        assert exchange["TRADE_CODE"] == code
        quotes[code] = {}
        for day in DATES:
            receipt = checks[f"pcf-{code}-{day[-2:]}"]
            creation = pcf(prior, receipt, code, day)
            assert reported[creation["valuationDay"]] == creation["unitNavCny"]
            close, iopv = price[day]
            official = bosera_nav.get(day) if code == "513500" else None
            assert vendor.get(day) == official
            if day == DATES[-1]:
                assert iso_day(exchange["TRADING_DAY"]) == creation["appliesOn"]
                assert iso_day(exchange["PRE_TRADING_DAY"]) == creation["valuationDay"]
                assert exchange["NAV"].startswith("\uffe5")
                assert money(exchange["NAV"][1:]) == creation["unitNavCny"]
            quotes[code][day] = dict(
                closeCny=close,
                officialSameValuationDayNavCny=official,
                managerNavReobservedAt=None if official is None else beijing(checks["bosera-nav"]["receivedAt"]),
                retrospectiveNavPremiumPct=None if official is None else premium(close, official),
                csrcSameValuationDayNavCny=None,
                csrcExactDayRequestedAt=beijing(checks[f"csrc-nav-{code}-{day[-2:]}-{day[-2:]}"]["startedAt"]),
                creationRedemptionList=creation,
                closeVsPcfNavPct=premium(close, creation["unitNavCny"]),
                exchangeDailyIopvCny=iopv,
                closeVsDailyIopvPct=premium(close, iopv),
                iopvLastDisseminatedAt=None,
                firstNavPublishedAt=None,
                latestPublicNavAt1500Cny=None,
                synchronizedPremiumAt1500Pct=None,
            )
    return dict(
        quotes=quotes,
        marketMinuteEvidence=market,
        csrcPositiveControl={"code": "511010", "navByValuationDate": control},
        researchAdmissionChanged=False,
    )


if __name__ == "__main__":
    receipts = read_json((REPORT / "receipts.json").read_bytes())
    with ZipFile(REPORT / "raw.zip") as archive, ZipFile(EARLIER / "raw.zip") as prior:
        result = build(archive, prior, receipts)
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"))
