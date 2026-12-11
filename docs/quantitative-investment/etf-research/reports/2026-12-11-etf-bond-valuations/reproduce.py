"""Verify archived CFETS government-bond close valuation rows and market identities."""
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TARGET = "2026-09-30"
FUNDS = ("511010", "511160", "511130")
CFETS = "https://www.chinamoney.com.cn/ags/ms/cm-u-bk-bond/ClsBndVal"
HOLDINGS = ROOT / "reports/2026-12-11-etf-holdings-pilot/holdings.json"
FIELDS = {
    "yieldPct": "vyield",
    "modifiedDurationYears": "mdfdDrtn",
    "cleanPriceCnyPer100": "vnetPrice",
    "dirtyPriceCnyPer100": "vfullPrice",
}


def digest(body):
    return sha256(body).hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def timestamp(value):
    stamp = datetime.fromisoformat(value)
    assert stamp.utcoffset() is not None
    return stamp


def identifications():
    holdings = read_json(HOLDINGS)
    assert holdings["period_end"] == TARGET
    results = {}
    known_sources = {}
    for fund in FUNDS:
        for row in holdings["funds"][fund]["positions"]:
            identity = row["government_issue"]
            code = identity["BANK_CODE"]
            exchange_code = identity["BOND_CODE"]
            source = ROOT / identity["source"]
            if source not in known_sources:
                logs = read_json(source.parent / "requests.json")
                known_sources[source] = next(log for log in logs if log["name"] == source.stem)
            body = source.read_bytes()
            matching = [item for item in json.loads(body)["result"] if item["BANK_CODE"] == code]
            verified, = matching
            assert digest(body) == known_sources[source]["sha256"]
            assert verified["ISSUE_OWNER"] == "财政部" and verified["BOND_CODE"] == exchange_code
            assert verified["END_DATE"] == identity["END_DATE"]
            key = (exchange_code, verified["END_DATE"], verified["FACE_RATE"])
            assert results.setdefault(code, key) == key
    return results


def inputs():
    rows = {}
    directory = HERE / "responses"
    for entry in read_json(directory / "requests.json"):
        path = directory / entry["path"]
        body = path.read_bytes()
        assert digest(body) == entry["sha256"] and len(body) == entry["bytes"]
        assert entry["httpStatus"] == 200
        assert timestamp(entry["requestedAt"]) <= timestamp(entry["observedAt"])
        assert entry["url"] == entry["effectiveUrl"]
        assert urlsplit(entry["url"]).hostname in {"www.chinamoney.com.cn", "query.sse.com.cn"}
        assert entry["path"] not in rows
        rows[entry["path"]] = entry, json.loads(body)
    return rows


def valuations(rows, identities):
    result = {}
    for code in sorted(identities):
        log, report = rows[f"cfets_{code}.body"]
        url = urlsplit(log["url"])
        query = parse_qs(url.query)
        assert log["method"] == "POST" and url._replace(query="").geturl() == CFETS
        assert query == {"lang": ["CN"], "bondType": ["100001"], "showDate": [TARGET],
                         "pageNum": ["1"], "bondCcy": ["01"], "bondCode": [code]}
        assert report["head"]["rep_code"] == "200"
        assert report["data"]["paramMap"]["showDate"] == TARGET
        assert report["data"]["paramMap"]["bondCode"] == code
        match, = [row for row in report["records"] if row["bondcode"] == code
                  and row["showDate"] == TARGET and row["bondType"] == "100001"
                  and row["bondCcy"] == "CNY" and row["rcmmndtnMsg"] == "推荐"]
        values = {field: match[raw] for field, raw in FIELDS.items()}
        assert all(Decimal(value).is_finite() and Decimal(value) > 0 for value in values.values())
        assert Decimal(values["dirtyPriceCnyPer100"]) >= Decimal(values["cleanPriceCnyPer100"])
        result[code] = dict(**values, source=log["url"], sourceSha256=log["sha256"],
                            observedAt=log["observedAt"])
    return result


def main():
    rows = inputs()
    identities = identifications()
    assert len(identities) == 13
    observed = valuations(rows, identities)
    saved = read_json(HERE / "valuations.json")
    checked = timestamp(saved["checkedAt"])
    assert all(timestamp(row["observedAt"]) <= checked for row, _ in rows.values())
    expected = dict(valuationDay=TARGET, checkedAt=saved["checkedAt"], market="interbank",
                    issues=observed)
    encoded = (json.dumps(expected, ensure_ascii=False, indent=2) + "\n").encode()
    assert encoded == (HERE / "valuations.json").read_bytes()
    print(f"{len(observed)} exact-date CFETS bond estimates verified; SHA256 {digest(encoded)}")


if __name__ == "__main__":
    main()
