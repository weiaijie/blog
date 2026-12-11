"""Check the sealed 159920 settlement boundary evidence."""
import argparse
from datetime import datetime
from hashlib import sha256
import io
import json
from pathlib import Path
import re

from pypdf import PdfReader


ROOT = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verified_body(path, expected_hash, expected_size=None):
    body = path.read_bytes()
    require(sha256(body).hexdigest() == expected_hash, f"SHA256 differs for {path.name}")
    if expected_size is not None:
        require(len(body) == expected_size, f"Length differs for {path.name}")
    return body


def section(reader, pdf_page, printed_page):
    original = reader.pages[pdf_page - 1].extract_text() or ""
    printed = {line.strip() for line in original.splitlines()}
    require(str(printed_page) in printed or f"-{printed_page}-" in printed,
            f"Printed page does not match PDF page {pdf_page}")
    return re.sub(r"\s+", "", original)


def verify(prospectus_path):
    evidence = json.loads((ROOT / "evidence.json").read_bytes())
    requested_sources = {r["name"]: r for r in evidence["requests"]}
    prior = {}
    for purpose, ref in evidence["priorEvidence"].items():
        prior[purpose] = json.loads(verified_body(ROOT / ref["path"], ref["sha256"]))
    scale = evidence["szsePublishedScale"]
    scale_record = prior["szseScale"]["byDate"][evidence["tradingDay"]]
    require(scale["shares"] == scale_record["exportShares"], "SZSE scale does not match prior archive")
    official_sources = prior["settlement"]["officialSources"]
    require(scale["rawSourceSha256"] == official_sources["szseScale"]["marketDateReceipt"]["sha256"]
            and scale["observedAt"] == official_sources["szseScale"]["marketDateReceipt"]["observedAt"],
            "SZSE date or original digest differs")
    require(evidence["currentGuideReference"]["sha256"] == official_sources["chinaclearGuide"]["desktopReceipt"]["sha256"],
            "Shenzhen guide proof differs")

    raw_public = {}
    for name, item in requested_sources.items():
        require(datetime.fromisoformat(item["requestedAt"]) <= datetime.fromisoformat(item["observedAt"]),
                f"Receipt times unordered for {name}")
        if item.get("publicFile"):
            raw_public[name] = verified_body(ROOT / item["publicFile"], item["sha256"], item["bytes"])
    require(len(raw_public) == 4, "Expected one public standard and three failed requests")

    csdc = evidence["csdcFundManagerDelivery"]
    manager = PdfReader(io.BytesIO(raw_public[csdc["sourceName"]]))
    cover = re.sub(r"\s+", "", manager.pages[0].extract_text())
    require(csdc["documentId"] in cover and csdc["version"] in cover, "Wrong Shenzhen interface version")
    channel, holdings, business = [section(manager, p, n)
                                   for p, n in zip(csdc["pdfPages"], csdc["printedPages"], strict=True)]
    require(csdc["channel"] in channel and csdc["contractualWorkingDayDeliveryBeforeLocal"] in channel,
            "Delivery channel or guide timing differs")
    require(all(f in holdings for f in csdc["holdingKeys"] + [csdc["holdingAmountField"], csdc["sendingDateField"]])
            and "完成ETF交收后的投资者持有明细" in holdings, "Holdings scope differs")
    require(all(f in business for f in [csdc["confirmationAmountField"], *csdc["businessDateFields"]]),
            "Confirmation fields differ")

    for name, raw in raw_public.items():
        if name.startswith("issuer-pcf-"):
            item = requested_sources[name]
            result = json.loads(raw)
            require(result["status"] == item["status"] == 404
                    and result["path"] == "/product/getPortfolioCompositionFile.do"
                    and result["timestamp"] == item["errorResponseAt"]
                    and item["disclosedFundTradeDate"] is None, f"Incorrect failure metadata for {name}")

    prospectus = evidence["managerProspectus"]
    receipt = requested_sources[prospectus["sourceName"]]
    archived = prior["prospectus"]["documents"][prospectus["documentKey"]]
    require(receipt["sha256"] == archived["sha256"] and receipt["url"] == archived["url"],
            "Prospectus proof differs from its earlier receipt")
    if prospectus_path is not None:
        body = verified_body(prospectus_path, receipt["sha256"], receipt["bytes"])
        reader = PdfReader(io.BytesIO(body))
        settlement, notice = [section(reader, p, n)
                              for p, n in zip(prospectus["pdfPages"], prospectus["printedPages"], strict=True)]
        require("在T日为投资者办理基金份额" in settlement
                and "在T日收市后为投资者办理基金份额" in settlement
                and "T+2日办理现金差额的清算" in settlement
                and "T+3日办理现金差额的交收" in settlement,
                "Prospectus separates fund shares and cash on different dates")
        require("T日现金差额在T+1日的申购赎回清单中公告" in notice,
                "Prospectus cash-difference announcement timing differs")

    scope = evidence["scope"]
    require(not scope["participantRecordsObtained"]
            and all(scope[key] is None for key in ("finalClearingShares", "finalClearingReadyAt", "exchangeUpdateFirstPublicAt"))
            and not scope["scheduledReviewTriggeredByThisCheck"], "Unavailable fields changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--prospectus", type=Path)
    args = parser.parse_args()
    verify(args.prospectus)
    print("CSDC scope, published scale, PCF failures and unknown final shares verified")
