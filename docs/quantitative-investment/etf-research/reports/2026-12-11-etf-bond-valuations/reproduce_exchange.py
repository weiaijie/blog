"""Reproduce SSE reported closes and same-day differences against CFETS clean estimates."""
from datetime import datetime, timezone
from decimal import Decimal
import json
from urllib.parse import parse_qs, urlsplit

from reproduce import HERE, TARGET, digest, identifications, read_json, timestamp


SSE_HOST = "yunhq.sse.com.cn:32042"
RULE = "https://www.sse.com.cn/lawandrules/guide2025/zqznlc/c/c_20260821_10829597.shtml"
TARGET_RAW = int(TARGET.replace("-", ""))


def session_day(raw):
    value = str(raw)
    if len(value) != 8:
        raise ValueError("SSE trading day is not YYYYMMDD")
    return f"{value[:4]}-{value[4:6]}-{value[6:]}"


def compare(checked_at):
    directory = HERE / "exchange-responses"
    logs = read_json(directory / "requests.json")
    bank_estimates = read_json(HERE / "valuations.json")
    assert bank_estimates["valuationDay"] == TARGET
    exchange_codes = {issue[0]: bank_code for bank_code, issue in identifications().items()}
    assert len(logs) == len(exchange_codes) == 13
    reports = {}
    for log in logs:
        code = log["path"].removesuffix(".body")
        url = urlsplit(log["url"])
        assert code in exchange_codes and code not in reports
        assert log["httpStatus"] == 200 and log["method"] == "GET"
        assert log["url"] == log["effectiveUrl"]
        assert url.scheme == "https" and url.netloc == SSE_HOST and url.path == f"/v1/shb1/dayk/{code}"
        assert parse_qs(url.query) == {"begin": ["-100"], "end": ["-1"], "period": ["day"]}
        assert timestamp(log["requestedAt"]) <= timestamp(log["observedAt"]) <= timestamp(checked_at)
        body = (directory / log["path"]).read_bytes()
        assert digest(body) == log["sha256"] and len(body) == log["bytes"]
        report = json.loads(body, parse_float=Decimal)
        assert report["code"] == code
        rows = report["kline"]
        dates = [row[0] for row in rows]
        assert dates == sorted(set(dates)) and dates[0] < TARGET_RAW < dates[-1]
        match = next((row for row in rows if row[0] == TARGET_RAW), None)
        previous = max(day for day in dates if day < TARGET_RAW)
        following = min(day for day in dates if day > TARGET_RAW)
        bank_code = exchange_codes[code]
        bank_price = Decimal(bank_estimates["issues"][bank_code]["cleanPriceCnyPer100"])
        close = None
        gap = None
        volume = None
        if match is not None:
            _, opening, high, low, close, volume, _ = match
            assert 0 < low <= min(opening, close) <= max(opening, close) <= high
            assert volume > 0
            gap = str(Decimal(close) - bank_price)
        reports[code] = dict(bankCode=bank_code, sseNetCloseCnyPer100=str(close) if close is not None else None,
                             publishedKlineVolume=volume, cfetsCleanValuationCnyPer100=str(bank_price),
                             sseCloseLessCfetsCleanCnyPer100=gap, previousBarDay=session_day(previous),
                             nextBarDay=session_day(following), source=log["url"],
                             sourceSha256=log["sha256"], observedAt=log["observedAt"])
    return dict(tradingDay=TARGET, checkedAt=checked_at, market="sse",
                priceBasisSource=RULE, securities=reports)


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


if __name__ == "__main__":
    destination = HERE / "exchange-closes.json"
    old = read_json(destination)
    encoded = encode(compare(old["checkedAt"]))
    assert encoded == destination.read_bytes()
    confirmed = sum(row["sseNetCloseCnyPer100"] is not None for row in old["securities"].values())
    print(f"{confirmed}/{len(old['securities'])} SSE close rows verified; SHA256 {digest(encoded)}")
