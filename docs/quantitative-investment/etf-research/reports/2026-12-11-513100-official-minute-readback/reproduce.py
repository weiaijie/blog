"""Verify the official public minute-query receipts for ETF 513100."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

REPORT = Path(__file__).resolve().parent
CHINA = timezone(timedelta(hours=8))
CODE = "513100"
TARGET = "20250407"


def stamp(value):
    return datetime.strptime(str(value), "%Y%m%d%H%M%S").replace(tzinfo=CHINA).isoformat()


def reproduce(receipts, archive):
    raw = {}
    evidence = {}
    requests = receipts["queryReceipts"]
    assert sorted(archive.namelist()) == sorted(row["name"] + ".raw" for row in requests)
    for receipt in requests:
        name = receipt["name"]
        path = urlsplit(receipt["url"])
        keys = parse_qs(path.query)
        assert path.scheme == "https" and path.netloc == "yunhq.sse.com.cn:32042"
        assert path.path == f"/v1/sh1/mink/{CODE}"
        assert keys["select"] == ["date,close,volume,high,low,amount"]
        assert receipt["status"] == 200 and receipt["url"] == receipt["finalUrl"]
        assert datetime.fromisoformat(receipt["receivedAt"]) >= datetime.fromisoformat(receipt["requestedAt"])
        data = archive.read(name + ".raw")
        assert len(data) == receipt["size"] and sha256(data).hexdigest() == receipt["sha256"]
        raw[name] = data
        parsed = json.loads(data, parse_float=Decimal)
        assert parsed["code"] == CODE and parsed["total"] >= len(parsed["kline"])
        rows = parsed["kline"]
        times = [str(row[0]) for row in rows]
        assert times == sorted(set(times)) and all(len(row) == 6 for row in rows)
        assert all(type(row[5]) is int for row in rows)
        evidence[name] = {
            "requestedPeriod": keys["period"][0],
            "serverTotalRows": parsed["total"],
            "returnedRows": len(rows),
            "first": stamp(times[0]) if times else None,
            "last": stamp(times[-1]) if times else None,
            "amountIntegerRows": len(rows),
            "targetDayRows": sum(date.startswith(TARGET) for date in times),
        }
        if len(keys["period"][0]) == 8 and rows:
            assert {t[:8] for t in times} == {keys["period"][0]}
    assert raw["mink-recent-date"] == raw["mink-prior-offset"]
    assert evidence["mink-target-day"]["requestedPeriod"] == TARGET
    assert evidence["mink-target-day-next"]["requestedPeriod"] == "20250408"
    assert evidence["mink-target-day"]["returnedRows"] == evidence["mink-target-day-next"]["returnedRows"] == 0
    assert all(row["targetDayRows"] == 0 for row in evidence.values())
    return {
        "code": CODE,
        "targetDay": "2025-04-07",
        "queries": evidence,
        "recentRelativeDateBytewiseMatch": True,
        "authoritativeTargetDayAmountCny": None,
        "publicApiIntegerConversionRule": None,
        "historicalAdmission": "blocked",
    }


if __name__ == "__main__":
    with ZipFile(REPORT / "raw.zip") as archive:
        result = reproduce(json.loads((REPORT / "receipts.json").read_bytes()), archive)
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"))
