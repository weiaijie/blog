"""Check published receipts and the official historical-sample control."""

import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
TARGET_CODES = ("399905", "399852", "000015")
CONTROL_CODE = "399006"
WORKSHEET = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_receipts():
    requests_path = ROOT / "requests.json"
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    received = json.loads(requests_path.read_text(encoding="utf-8"))
    require(digest(requests_path) == manifest["requests.json"], "Request log hash mismatch")
    records = {f"{request['name']}.body": request for request in received}
    expected = {"cni_index_list.body"} | {f"cni_weight_history_{code}.body" for code in (*TARGET_CODES, CONTROL_CODE)}
    require({path.name for path in ROOT.glob("*.body")} == expected, "Unexpected public evidence files")
    for name in expected:
        path = ROOT / name
        request = records[name]
        url = urlsplit(request["effective_url"])
        require(url.scheme == "https" and url.netloc == "www.cnindex.com.cn", f"Unexpected source: {name}")
        require(request["status"] == 200 and request["exit_code"] == 0, f"Failed receipt: {name}")
        require(request["bytes"] == path.stat().st_size, f"Size mismatch: {name}")
        require(digest(path) == request["sha256"] == manifest[name], f"Hash mismatch: {name}")


def verify_targets_and_control():
    for code in TARGET_CODES:
        source = ROOT / f"cni_weight_history_{code}.body"
        require(source.read_text(encoding="utf-8") == "暂无数据", f"Unexpected response: {code}")
    payload = json.loads((ROOT / "cni_index_list.body").read_text(encoding="utf-8"))
    require(payload["code"] == 200, "Directory service returned an unexpected code")
    directory = payload["data"]
    codes = {row["indexcode"] for row in directory["rows"]}
    require(directory["total"] == len(directory["rows"]) == len(codes) == 1483, "Directory rows changed")
    require(set(TARGET_CODES + ("000905", "000852")).isdisjoint(codes) and CONTROL_CODE in codes, "Directory codes changed")
    with ZipFile(ROOT / f"cni_weight_history_{CONTROL_CODE}.body") as sheet:
        worksheet = ElementTree.fromstring(sheet.read("xl/worksheets/sheet1.xml"))
    cells = {cell.attrib["r"]: "".join(cell.itertext()) for cell in worksheet.findall(".//x:row/x:c", WORKSHEET)}
    require(cells["A1"] == "日期" and cells["B1"] == "样本代码", "Workbook headers changed")
    dates = [value for address, value in cells.items() if address.startswith("A") and address != "A1"]
    securities = {value for address, value in cells.items() if address.startswith("B") and address != "B1"}
    require(len(dates) == len(securities) == 100 and set(dates) == {"2026-11-30"}, "Workbook date or rows changed")


if __name__ == "__main__":
    verify_receipts()
    verify_targets_and_control()
    print("PASS: five receipts, three empty responses, 1483 directory entries, 100 control securities on 2026-11-30")
