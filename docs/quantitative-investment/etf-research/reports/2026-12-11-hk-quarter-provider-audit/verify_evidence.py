"""Verify the HK quarter-end provider audit against sealed response bytes."""
from argparse import ArgumentParser
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
import json
import re

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.muted = 0
        self.lines = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.muted += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.muted -= 1

    def handle_data(self, data):
        if self.muted == 0 and data.strip():
            self.lines.append(data.strip())


def visible(path):
    parser = VisibleText()
    raw = path if isinstance(path, bytes) else path.read_bytes()
    parser.feed(raw.decode("utf-8", errors="replace"))
    return re.sub(r"\s+", " ", " ".join(parser.lines))


def pdf_page(path, page):
    return re.sub(r"\s+", " ", PdfReader(path).pages[page-1].extract_text())


PUBLIC_BODIES = (
    "bigquant_hk_index_metadata", "lion_2023_positive_dated", "lion_fsm_rolling_factsheet"
)


def necessary_fields(read, receipts, evidence):
    """Extract only project-relevant fields; never publish full third-party pages."""
    stocke = visible(read("stocke_public_data_manual"))
    quotes = ["0000100.HK", "0208300.HK"]
    require(all(code in stocke for code in quotes) and
            all(field in stocke for field in ("get_index_weights", "trad_date", "权重生效日", "账号授权")),
            "Unexpected Stocke documented fields")
    lseg = visible(read("lseg_historical_constituent_reference"))
    require("authorize ourselves and open either a desktop or a platform session" in lseg,
            "Unexpected LSEG session requirement")
    ifind = visible(read("dzh_ifind_partial_clue"))
    require("前十大权重股合计占比73.33%" in ifind and "截至2026年9月30日" in ifind,
            "iFinD secondary claim changed")
    wind = visible(read("sina_wind_partial_clue"))
    require("四只指数前五大权重股对比" in wind and "Wind，截至2026年9月30日" in wind,
            "Wind secondary claim target changed")
    comparison = evidence["hstechSecondaryAndFundControls"]["windDisclosedViaSina"]["reportedWeights"]
    for row in comparison:
        require(re.search(re.escape(row["label"]) + r"\s*" + re.escape(row["vendorClaimWeightPct"]), wind),
                "Wind secondary claim number changed")
    lion = read("lion_september_dated_pattern")
    require(re.search(rb"<title>\s*404\s*</title>", lion, re.I) and not lion.startswith(b"%PDF"),
            "Lion target response changed")

    fields = {
        "stocke_public_data_manual": dict(quoteCodes=quotes, weightFunction="get_index_weights",
                                          dateArgument="trad_date", authorizationRequired=True),
        "lseg_historical_constituent_reference": dict(authorizedDesktopOrPlatformSessionRequired=True),
        "dzh_ifind_partial_clue": dict(targetDate="2026-09-30", claimedCombinedPct="73.33"),
        "sina_wind_partial_clue": dict(targetDate="2026-09-30", statedProvider="Wind",
                                       claimedPartialWeights=comparison),
        "lion_september_dated_pattern": dict(httpStatus=200, documentType="html", pageTitle="404"),
    }
    return {name: dict(originalSha256=receipts[name]["sha256"], fields=content)
            for name, content in fields.items()}


def public_sources(receipts, evidence):
    expected = {"necessary-fields.json", *(name + ".body" for name in PUBLIC_BODIES)}
    with ZipFile(ROOT / "public-raw.zip") as archive:
        require(set(archive.namelist()) == expected and len(archive.namelist()) == len(expected),
                "Unexpected files in the public evidence archive")
        fields = json.loads(archive.read("necessary-fields.json"))
        names = {"stocke_public_data_manual", "lseg_historical_constituent_reference",
                 "dzh_ifind_partial_clue", "sina_wind_partial_clue", "lion_september_dated_pattern"}
        require(set(fields) == names, "Public source summary coverage changed")
        require(all(row["originalSha256"] == receipts[name]["sha256"] for name, row in fields.items()),
                "Public source summary is not linked to the archived receipts")
        docs = {name: archive.read(name + ".body") for name in PUBLIC_BODIES}
    for name, body in docs.items():
        require(sha256(body).hexdigest() == receipts[name]["sha256"] and len(body) == receipts[name]["bytes"],
                "Public archive body does not match the capture receipt: " + name)
    require("只有名单，没有成份股权重" in visible(docs["bigquant_hk_index_metadata"]),
            "BigQuant scope changed")
    require("30 September 2023" in pdf_page(BytesIO(docs["lion_2023_positive_dated"]), 2)
            and "31 October 2026" in pdf_page(BytesIO(docs["lion_fsm_rolling_factsheet"]), 3),
            "The actual dates of the two fund-document controls changed")
    claims = evidence["hstechSecondaryAndFundControls"]
    require(fields["dzh_ifind_partial_clue"]["fields"] ==
            dict(targetDate=evidence["targetWeightDate"],
                 claimedCombinedPct=claims["ifindDisclosedByFundManagerViaDzh"]["reportedTop10CombinedPct"]),
            "The published iFinD summary differs")
    require(fields["sina_wind_partial_clue"]["fields"] ==
            dict(targetDate=evidence["targetWeightDate"], statedProvider="Wind",
                 claimedPartialWeights=claims["windDisclosedViaSina"]["reportedWeights"]),
            "The published Wind summary differs")
    require(fields["lseg_historical_constituent_reference"]["fields"] ==
            dict(authorizedDesktopOrPlatformSessionRequired=True) and
            fields["stocke_public_data_manual"]["fields"] ==
            dict(quoteCodes=[view["stockeQuoteCode"] for view in evidence["indexes"].values()],
                 weightFunction="get_index_weights", dateArgument="trad_date", authorizationRequired=True),
            "The public source eligibility summary differs")
    require(fields["lion_september_dated_pattern"]["fields"] ==
            dict(httpStatus=200, documentType="html", pageTitle="404"), "The soft 404 summary differs")
    return fields


def verify_raw(receipts, evidence, base):
    def path(name):
        return base / receipts[name]["archiveGroup"] / (name + ".body")

    for name, row in receipts.items():
        content = path(name).read_bytes()
        require(sha256(content).hexdigest() == row["sha256"] and len(content) == row["bytes"],
                "Raw response bytes changed: " + name)

    extracted = necessary_fields(lambda name: path(name).read_bytes(), receipts, evidence)
    require(extracted == public_sources(receipts, evidence),
            "The minimal public summary differs from the preserved original pages")


def verify():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path,
                        help="Optional folder with complete sealed public-requests, second-pass and provider-access batches")
    args = parser.parse_args()
    rows = json.loads((ROOT / "requests.json").read_bytes())
    receipts = {row["name"]: row for row in rows}
    require(len(rows) == len(receipts) == 21, "Wrong archived request count")
    evidence = json.loads((ROOT / "evidence.json").read_bytes())
    checked_at = datetime.fromisoformat(evidence["checkedAt"])
    require(evidence["targetWeightDate"] == "2026-09-30" and evidence["outcome"] == "unknown",
            "The target audit was silently reclassified")
    require(all(datetime.fromisoformat(row["requested_at_utc"]) <= checked_at for row in rows),
            "A request timestamp is later than the audit")
    require(all(view["actualTop10"] is None and view["evidenceReadyAt"] is None
                for view in evidence["indexes"].values()), "Unknown weights or publication time filled without source")
    for row in rows:
        if "bundledBody" in row:
            raw = (ROOT / row["bundledBody"]).read_bytes()
            require(sha256(raw).hexdigest() == row["sha256"] and len(raw) == row["bytes"],
                    "The public official document bytes changed")
    vendor_path = ROOT / receipts["hsi_official_vendor_list"]["bundledBody"]
    for page, mark in [(2, "HITHINK ROYALFLUSH"), (2, "ICE DATA SERVICES"),
                       (3, "LSEG LIMITED"), (4, "WIND INFORMATION")]:
        require(mark in pdf_page(vendor_path, page), "A source is missing from the official vendor catalogue")

    methods = {
        "HSI": ("hsi_official_method", 5),
        "HSTECH": ("hstech_official_method", 3),
    }
    for label, (source, page) in methods.items():
        text = pdf_page(ROOT / receipts[source]["bundledBody"], page)
        info = evidence["indexes"][label]
        require("Vendor Codes" in text
                and info["refinitivPriceRIC"] in text and info["windPriceCode"] in text,
                "Official price-series codes changed")

    controls = evidence["hstechSecondaryAndFundControls"]
    weights = controls["windDisclosedViaSina"]["reportedWeights"]
    require(len(weights) == 9 and len({row["label"] for row in weights}) == 9
            and all(0 < Decimal(row["vendorClaimWeightPct"]) < 100 for row in weights),
            "Partial claim has wrong number of reported weights")
    require(receipts["lion_september_dated_pattern"]["status"] == 200
            and receipts["lion_2023_positive_dated"]["status"] == 200,
            "Wrong archived Lion response state")
    require(receipts["lseg_ric_documentation"]["status"] == 403 and receipts["ice_hsi_product"]["status"] == 403,
            "Wrong archived LSEG or ICE response state")
    public_sources(receipts, evidence)
    if args.raw_root:
        verify_raw(receipts, evidence, args.raw_root)
    print("PASS: 21 public request receipts; official vendor lists and index aliases verified; both target weights remain unknown")


if __name__ == "__main__":
    verify()
