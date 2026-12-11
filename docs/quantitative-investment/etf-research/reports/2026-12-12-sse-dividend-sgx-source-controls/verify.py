"""Check the SGX comparisons for the unverified September SSE Dividend weights."""
from argparse import ArgumentParser
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
QUARTERS=ROOT/"reports/2026-12-11-etf-holdings-quarter-change/results.json"
COVERAGE=ROOT/"reports/2026-12-11-etf-holdings-nav-coverage/coverage.json"


def require(condition,message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_bytes())


def hashes(path):
    return sha256(path.read_bytes()).hexdigest()


def ranked(fund, period, count):
    records = sorted((row[period] for row in fund["rows"] if row[period]),
                     key=lambda row: Decimal(row["navFraction"]), reverse=True)
    return [row["codes"][0] for row in records[:count]]


def pdf(path,page):
    from pypdf import PdfReader

    return " ".join(PdfReader(path).pages[page-1].extract_text().split())


def check(raw_root):
    evidence=load(HERE/"evidence.json")
    require(evidence["indexCode"]=="000015" and evidence["targetDay"]=="2026-09-30"
            and evidence["verifiedIndexWeights"] is None and evidence["readyAt"] is None,
            "Unverified index weight was filled")
    require(hashes(QUARTERS)==evidence["fundComparison"]["quartersSha256"]
            and hashes(COVERAGE)==evidence["fundComparison"]["coverageSha256"],
            "Original 510880 holdings archive changed")
    fund=load(QUARTERS)["funds"]["510880"]
    for key in ("juneSource","septemberSource"):
        info=fund[key]
        require(hashes(ROOT/info["path"])==info["sha256"], "Original 510880 filing changed")
    same=evidence["fundComparison"]
    june,september=ranked(fund,"june",5),ranked(fund,"september",5)
    reported=[row["code"] for row in same["sgxNames"]]
    require(june==same["juneNavTopFive"]==reported and september==same["septemberNavTopFive"]
            and len(set(september)&set(reported))==4
            and sum(a==b for a,b in zip(september,reported,strict=True))==2,
            "SGX constituent-name comparison differs")
    ratio=evidence["unverifiedTranscription"]
    securities={row["september"]["codes"][0]: Decimal(row["september"]["fairValueCny"])
                for row in fund["rows"] if row["september"]}
    equity=Decimal(load(COVERAGE)["funds"]["510880"]["mainSleeveTotalByDetailsCny"])
    require(str(equity)==ratio["fundStockBookDenominatorCny"], "Actual fund equity denominator differs")
    mismatches={}
    for row in ratio["rows"]:
        result=(100*securities[row["code"]]/equity).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
        if result!=Decimal(row["claimedPercent"]):
            mismatches[row["code"]]=str(result)
    require(mismatches==ratio["differentWhenNormalizedToStockBook"]
            and len(mismatches)==3, "Rounded ETF stock-book division differs")

    records={row["id"]:row for row in evidence["requests"]}
    require({key:record["status"] for key,record in records.items()}==
            {"quarter_market_report":200,"sgx_prospectus":200,"csop_supplement":403},
            "Actual download outcome differs")
    if raw_root:
        for name, record in records.items():
            original=raw_root/(name+".body")
            require(hashes(original)==record["sha256"] and original.stat().st_size==record["bytes"],
                    "HTTP body identity differs: "+name)
        quarter=pdf(raw_root/"quarter_market_report.body",13)
        names=quarter.split("1. COSCO SHIPPING",1)[1].split("1. OCBC",1)[0]
        positions=[names.index(row["pdfText"]) for row in same["sgxNames"][1:]]
        require(positions==sorted(positions) and "%" not in names,"SGX is not the audited five-name, no-weight display")
        prospectus=raw_root/"sgx_prospectus.body"
        require("indexCode=000015" in pdf(prospectus,104)
                and "9 December 2025" in pdf(prospectus,121)
                and "Weighting (%)" in pdf(prospectus,121)
                and "COSCO SHIPPING Holdings Co Ltd 4.50" in pdf(prospectus,121),
                "Prospectus has a different index, table date or row")
    print("PASS: SHD five names match June; September differs; issuer 10-weight table belongs to Dec 2025")


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root",type=Path)
    check(parser.parse_args().raw_root)
