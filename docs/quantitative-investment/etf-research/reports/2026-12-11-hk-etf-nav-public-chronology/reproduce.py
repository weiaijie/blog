"""Reconcile public NAV, creation/redemption lists and HK ETF IOPV evidence."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

REPORT = Path(__file__).resolve().parent
CHINA = timezone(timedelta(hours=8))
CODES = ("159920", "513180")
DAYS = ("2026-12-10", "2026-12-11")
PUBLICATION_FIELDS = ("reportSendDate", "uploadDate", "uploadDatetime", "importDatetime", "propertyTime")


def parse_json(raw):
    return json.loads(raw, parse_float=Decimal)


def beijing(stamp):
    return datetime.fromisoformat(stamp).astimezone(CHINA).isoformat()


def iso_day(compact):
    return datetime.strptime(str(compact), "%Y%m%d").date().isoformat()


def decimal(value):
    return Decimal(str(value).replace(",", ""))


def nav(value):
    return format(decimal(value), ".4f")


def premium(close, benchmark):
    return format(100 * (decimal(close) / decimal(benchmark) - 1), ".6f")


def eid_nav(raw, code):
    data = parse_json(raw)
    assert data["iTotalRecords"] == len(data["aaData"])
    results = {}
    for row in data["aaData"]:
        assert row["code"] == code
        assert not any(row[field] for field in PUBLICATION_FIELDS)
        results[row["valuationDate"]] = nav(row["shareNetValue"])
    return results


def camc_nav(raw, code):
    html = raw.decode("utf-8")
    assert re.search(r'id="fundcode"\s+name="fundcode"\s+value="' + code + '"', html)
    return {
        day: nav(value)
        for day, value in re.findall(
            r"<tr>\s*<td>(20\d\d-\d\d-\d\d)</td>\s*<td><span>([0-9.]+)</span></td>", html
        )
    }


def camc_pcf(raw, code):
    answer = parse_json(raw)
    assert answer["status"] == 1
    result = answer["data"]
    values = {
        item["label"]: item["value"]
        for part in ("baseInfoContent", "firstContent", "secondContent")
        for item in result[part]
    }
    assert values["基金代码"] == code and result["secondDate"] == values["最新公告日期"]
    unit_nav = nav(values["基金份额净值(单位:元)"])
    assert unit_nav == nav(
        decimal(values["最小申购、赎回单位资产净值(单位:元)"])
        / decimal(values["最小申购、赎回单位(单位:份)"])
    )
    return result["secondDate"], result["firstDate"], unit_nav


def exchange_pcf(raw, code):
    root = ElementTree.fromstring(raw)
    fields = {child.tag.rsplit("}", 1)[-1]: child.text for child in root}
    assert fields.get("SecurityID", fields.get("FundInstrumentID")) == code
    value = nav(fields["NAV"])
    assert value == nav(decimal(fields["NAVperCU"]) / decimal(fields["CreationRedemptionUnit"]))
    return iso_day(fields["TradingDay"]), iso_day(fields["PreTradingDay"]), value


def daily_quotes(raws, code):
    result = parse_json(raws[f"dayk-{code}"])
    reordered = parse_json(raws[f"dayk-{code}-reorder"])
    assert result["code"] == reordered["code"] == code
    days = {}
    for row, control in zip(result["kline"], reordered["kline"], strict=True):
        compact, close, iopv, as_of, prev_iopv = row
        assert control == [compact, iopv, close, prev_iopv, as_of]
        day = iso_day(compact)
        if day in DAYS:
            assert as_of is None
            days[day] = (nav(close), nav(iopv))
    snap = parse_json(raws[f"snap-{code}"])["snap"]
    assert snap[0] == code and iso_day(snap[1]) == DAYS[-1]
    assert (nav(snap[3]), nav(snap[5])) == days[DAYS[-1]]
    minutes = parse_json(raws[f"line-{code}"])
    assert minutes["code"] == code and iso_day(minutes["date"]) == DAYS[-1]
    price_at_close, = (row[1] for row in minutes["line"] if row[0] == 150000)
    assert nav(price_at_close) == days[DAYS[-1]][0]
    assert all(row[-1] is None for row in minutes["line"])
    return days, dict(
        day=DAYS[-1],
        snapshotTimestamp=datetime.strptime(str(snap[2]), "%H%M%S").time().isoformat(),
        snapshotIopvCny=nav(snap[5]),
        feedMinuteRows=len(minutes["line"]),
        feedMinuteIopvRows=0,
    )


def szse_minutes(raws, receipts, quotes):
    raw = raws["szse-native-minute"]
    assert raw == raws["szse-native-minute-10-date"] == raws["szse-native-minute-10-trade-date"]
    result = parse_json(raw)
    assert result["code"] == "0"
    data = result["data"]
    assert data["code"] == "159920" and data["groupId"] == 8
    assert data["marketTime"][:10] == DAYS[-1]
    minute_nav, = (value for t, value in data["piciopv"] if t == "15:00")
    row, = (row for row in data["picupdata"] if row[0] == "15:00")
    price = nav(row[1])
    assert price == quotes[DAYS[-1]][0] and decimal(row[-1]) == decimal(minute_nav)
    cross_exchange_iopv = quotes[DAYS[-1]][1]
    assert decimal(cross_exchange_iopv).quantize(Decimal("0.001")) == decimal(minute_nav)
    historical = parse_json(raws["szse-native-day"])["data"]
    assert historical["code"] == "159920"
    assert {row[0]: nav(row[2]) for row in historical["picupdata"] if row[0] in DAYS} == {
        day: values[0] for day, values in quotes.items()
    }
    control = parse_json(raws["szse-native-minute-control"])["data"]
    assert control["code"] == "159901" and control["marketTime"][:10] == DAYS[-1]
    assert [row[1] for row in control["piciopv"] if row[0] == "15:00"] == [Decimal("2.699")]
    return dict(
        labelledMinute=DAYS[-1] + "T15:00+08:00",
        priceCny=price,
        minuteIopvCny=format(decimal(minute_nav), ".3f"),
        displayDigits=3,
        closeVsMinuteIopvPct=premium(price, minute_nav),
        snapshotMarketTime=data["marketTime"],
        receivedAt=beijing(receipts["szse-native-minute"]["receivedAt"]),
        iopvDisseminationSecond=None,
        historicalQueriesRequestedDay=DAYS[0],
        historicalQueriesReturnedDay=DAYS[-1],
    )


def build(archive, receipts):
    lookup = {row["name"]: row for row in receipts}
    expected = {row["name"] for row in receipts if row["archiveLocation"] == "report_zip"}
    assert set(archive.namelist()) == {name + ".raw" for name in expected}
    raws = {}
    for name in expected:
        receipt = lookup[name]
        raw = archive.read(name + ".raw")
        assert receipt["status"] == 200 and len(raw) == receipt["size"]
        assert sha256(raw).hexdigest() == receipt["sha256"]
        assert datetime.fromisoformat(receipt["startedAt"]) <= datetime.fromisoformat(receipt["receivedAt"])
        raws[name] = raw
    control = eid_nav(raws["eid-511010-10-10"], "511010")
    assert control == {DAYS[0]: "141.8140"}
    assert eid_nav(raws["eid-511010-08-11"], "511010")[DAYS[0]] == control[DAYS[0]]
    assert eid_nav(raws["eid-511010-11-11"], "511010") == {}
    assert exchange_pcf(raws["szse-pcf-control-11"], "159901")[0] == DAYS[-1]
    assert lookup["szse-pcf-future-14"]["status"] == 404
    records, market = {}, {}
    for code in CODES:
        verified = eid_nav(raws[f"eid-{code}-08-11"], code)
        assert verified == camc_nav(raws[f"camc-{code}-08-11"], code)
        vendor = {
            row["FSRQ"]: nav(row["DWJZ"])
            for row in parse_json(raws[f"vendor-{code}"])["Data"]["LSJZList"]
        }
        assert verified == vendor and set(verified) == {"2026-12-08", "2026-12-09", DAYS[0]}
        prices, market[code] = daily_quotes(raws, code)
        market[code]["iopvFeedScope"] = "sse_direct" if code == "513180" else "sse_public_sz1_market"
        native = szse_minutes(raws, lookup, prices) if code == "159920" else None
        records[code] = {}
        for day in DAYS:
            day_no = day[-2:]
            exact_eid = f"eid-{code}-{day_no}-{day_no}"
            exact_camc = f"camc-{code}-{day_no}-{day_no}"
            value = verified.get(day)
            exact = {day: value} if value is not None else {}
            assert eid_nav(raws[exact_eid], code) == camc_nav(raws[exact_camc], code) == exact
            applies, ref_day, ref_nav = camc_pcf(raws[f"camc-pcf-{code}-{day_no}"], code)
            assert applies == day and verified[ref_day] == ref_nav
            exchange_key = f"szse-pcf-{day_no}" if code == "159920" else "sse-pcf-xml" if day == DAYS[-1] else None
            modified = None
            if exchange_key:
                assert exchange_pcf(raws[exchange_key], code) == (applies, ref_day, ref_nav)
                header = lookup[exchange_key]["httpLastModified"]
                if header:
                    modified = parsedate_to_datetime(header).astimezone(CHINA).isoformat()
            if code == "513180" and day == DAYS[-1]:
                exchange, = parse_json(raws["sse-pcf-row"])["result"]
                assert exchange["TRADE_CODE"] == code and exchange["NAV"].startswith("\uffe5")
                assert (iso_day(exchange["TRADING_DAY"]), iso_day(exchange["PRE_TRADING_DAY"]), nav(exchange["NAV"][1:])) == (applies, ref_day, ref_nav)
            close, iopv = prices[day]
            records[code][day] = dict(
                closeCny=close,
                officialSameValuationDayNavCny=value,
                csrcReceivedAt=beijing(lookup[exact_eid]["receivedAt"]),
                camcReceivedAt=beijing(lookup[exact_camc]["receivedAt"]),
                retrospectiveNavPremiumPct=None if value is None else premium(close, value),
                pcf=dict(
                    appliesOn=day,
                    valuationDay=ref_day,
                    unitNavCny=ref_nav,
                    managerReceivedAt=beijing(lookup[f"camc-pcf-{code}-{day_no}"]["receivedAt"]),
                    exchangeXmlReceivedAt=beijing(lookup[exchange_key]["receivedAt"]) if exchange_key else None,
                    exchangeFileLastModifiedAt=modified,
                    firstPublicAt=None,
                ),
                closeVsPcfNavPct=premium(close, ref_nav),
                dailyIopvCny=iopv,
                closeVsDailyIopvPct=premium(close, iopv),
                nativeMinuteAt1500=native if day == DAYS[-1] else None,
                firstNavPublishedAt=None,
                latestPublicNavAt1500Cny=None,
                preciseRealtimeNavPremiumAt1500Pct=None,
            )
    return dict(quotes=records, marketMinuteEvidence=market, csrcPositiveControl=control, researchAdmissionChanged=False)


if __name__ == "__main__":
    with ZipFile(REPORT / "raw.zip") as archive:
        output = build(archive, parse_json((REPORT / "receipts.json").read_bytes()))
    sys.stdout.buffer.write((json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"))
