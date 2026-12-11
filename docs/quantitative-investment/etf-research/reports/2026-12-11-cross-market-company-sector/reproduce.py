"""Audit same-period cross-market holdings at fund, market and security level."""

import argparse
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FOLD = {
    "电信业务": "通信服务", "通讯业务": "通信服务",
    "日常消费品": "必需消费品", "非日常生活消费品": "非必需消费品",
    "原材料": "材料", "医疗保健": "保健",
}
PAIRS = {
    "us_equity": {"513500": Decimal("0.25"), "513100": Decimal("0.25")},
    "hk_equity": {"159920": Decimal("0.25"), "513180": Decimal("0.25")},
}
MARKETS = {
    "513500": ("美国", "US"), "513100": ("美国", "US"),
    "159920": ("中国香港", "HK"), "513180": ("中国香港", "HK"),
}
PERIOD = "2026-09-30"
EPSILON = Decimal("1e-25")


def require(condition, label):
    if not condition:
        raise ValueError(label)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def check_snapshots():
    evidence = {}
    for folder in sorted(HERE.glob("capture*")):
        manifest = read(folder / "manifest.json")
        require(set(manifest) == {path.name for path in folder.iterdir()} - {"manifest.json"},
                f"Capture inventory differs in {folder.name}")
        require(all(sha(folder / name) == digest for name, digest in manifest.items()),
                f"Capture hash differs in {folder.name}")
        for row in read(folder / "requests.json"):
            require(manifest[row["name"] + ".body"] == row["sha256"], f"Bad response seal: {row['name']}")
        evidence[folder.name] = sha(folder / "manifest.json")
    return evidence


def fund_records(funds, audited):
    values = {}
    for code, (region, venue) in MARKETS.items():
        fund = funds[code]
        asset = audited[code]
        nav = Decimal(fund["net_assets_cny"])
        require(fund["source"] == asset["source"] and fund["industry_classification"] == "GICS",
                f"Unresolved accounting or industry label for {code}")
        path = ROOT / fund["source"]["path"]
        require(sha(path) == fund["source"]["sha256"], f"Original report hash differs for {code}")
        text = [page.extract_text() for page in PdfReader(path).pages]
        p = [(index, page) for index, page in enumerate(text) if "证券市场的股票及存托凭证投资分布" in page]
        require(len(p) == 1, f"Market table location is unclear for {code}")
        index, page = p[0]
        match = re.search(rf"(?m)^\s*{region}\s+([0-9,]+\.\d{{2}})\s+([\d.]+)", page)
        require(match is not None, f"Could not identify the disclosed market amount for {code}")
        market_amount = Decimal(match[1].replace(",", ""))
        stock = market_amount / nav
        require(market_amount == Decimal(asset["mainSleeveTotalByDetailsCny"])
                and abs(stock * 100 - Decimal(match[2])) < Decimal("0.005"),
                f"Market and industry totals diverge for {code}")
        sector = {FOLD.get(label, label): Decimal(value) for label, value in fund["industry_nav_fractions"].items()}
        require(len(sector) == len(fund["industry_nav_fractions"])
                and abs(sum(sector.values()) - stock) < EPSILON, f"GICS sector reconciliation failed for {code}")
        positions = {}
        for row in fund["positions"]:
            symbol = row["code"]
            require(symbol not in positions and row["market"] == venue, f"Unexpected security row for {code}")
            ratio = Decimal(row["fair_value_cny"]) / nav
            require(ratio == Decimal(row["nav_fraction"]), f"Incorrect NAV proportion {code}/{symbol}")
            positions[symbol] = {"code": symbol, "name": row["name"], "shareClass": {"GOOGL": "A", "GOOG": "C"}.get(symbol),
                                 "navFraction": ratio, "fairValueCny": row["fair_value_cny"]}
        disclosed = sum(row["navFraction"] for row in positions.values())
        require(abs(disclosed - Decimal(fund["disclosed_nav_fraction"])) < EPSILON, f"Disclosed total differs for {code}")
        nested = fund["complementary_disclosure"].get("nested_fund")
        values[code] = dict(source=fund["source"], marketPage=index + 1, tradingMarket=venue,
                            marketAsReported=region, netAssetsCny=nav, listedDirectEquityCny=market_amount,
                            directEquityNavFraction=stock, directStockDisclosureFraction=disclosed,
                            unnamedDirectStocksNavFraction=stock - disclosed,
                            coveredIndustryNavFractions=sector, positions=positions,
                            nestedFundNavFraction=Decimal(nested["nav_fraction"]) if nested else Decimal(0))
    return values


def analyze_pair(weights, funds):
    issuers = defaultdict(lambda: defaultdict(list))
    sectors = defaultdict(Decimal)
    direct_equity = disclosed = nested_funds = Decimal(0)
    market = set()
    for code, weight in weights.items():
        fund = funds[code]
        market.add(fund["tradingMarket"])
        direct_equity += weight * fund["directEquityNavFraction"]
        disclosed += weight * fund["directStockDisclosureFraction"]
        nested_funds += weight * fund["nestedFundNavFraction"]
        for name, ratio in fund["coveredIndustryNavFractions"].items():
            sectors[name] += weight * ratio
        for symbol, row in fund["positions"].items():
            name = "Alphabet" if symbol in {"GOOGL", "GOOG"} else symbol
            issuers[name][code].append(dict(**row, portfolioNavFraction=weight * row["navFraction"]))
    require(len(market) == 1 and abs(sum(sectors.values()) - direct_equity) < EPSILON,
            "Portfolio's sector and market totals differ")
    duplicate = []
    for issuer, contributions in issuers.items():
        if len(contributions) != len(weights):
            continue
        by_fund = {code: sum(row["portfolioNavFraction"] for row in rows) for code, rows in contributions.items()}
        first_row = next(iter(contributions.values()))[0]
        duplicate.append(dict(issuerKey=issuer, name=first_row["name"], securitiesByFund=contributions,
                              portfolioNavFraction=sum(by_fund.values()), matchedSmallerContribution=min(by_fund.values())))
    duplicate.sort(key=lambda row: -row["portfolioNavFraction"])
    return dict(weights={**weights, "511010": Decimal("0.50")}, directStockTradingMarket=market.pop(),
                sectors=dict(sorted(sectors.items(), key=lambda item: -item[1])),
                sectorsAmongDirectStockValue={name: ratio / direct_equity for name, ratio in sectors.items()},
                directStockFraction=direct_equity, namedDirectStockFraction=disclosed,
                unnamedDirectStockFraction=direct_equity - disclosed,
                nestedFundWithoutSecurityDisclosureFraction=nested_funds,
                confirmedDuplicateIssuerExposure=sum(row["portfolioNavFraction"] for row in duplicate),
                confirmedMatchedSmallerContribution=sum(row["matchedSmallerContribution"] for row in duplicate),
                duplicateIssuers=duplicate)


def official_filing(code, filing):
    path = HERE / "capture-followup" / f"sec_{code}_submissions.body"
    recent = read(path)["filings"]["recent"]
    index = recent["accessionNumber"].index(filing)
    result = {key: recent[key][index] for key in
              ("accessionNumber", "filingDate", "acceptanceDateTime", "reportDate", "form", "primaryDocument")}
    require(result["reportDate"] == PERIOD, "SEC period mismatch")
    result.update(sourceSha256=sha(path), secSubmissionsSource=f"capture-followup/{path.name}")
    return result


def qqq_compare(funds, sector_index):
    raw = read(HERE / "qqq-transcription.json")
    require(sector_index["weightDate"] == raw["periodEnd"] == PERIOD
            and sector_index["status"] == "verified", "Not the same disclosed index period")
    index = {row["ticker"]: Decimal(row["weightPercent"]) for row in sector_index["top10"]}
    qqq = {ticker: Decimal(value) for ticker, value in raw["top10ReportedPercentages"].items()}
    require(qqq.keys() == index.keys() and len(qqq) == 10, "QQQ does not match the official top-ten cohort")
    fund_top_ten = {}
    for ticker in index:
        fund_top_ten[ticker] = funds["513100"]["positions"][ticker]["navFraction"] * 100
    comparison = {ticker: dict(nasdaqIndexPercent=index[ticker], qqqReportedNavPercent=qqq[ticker],
                               domesticEtfNavPercent=fund_top_ten[ticker]) for ticker in index}
    selected = {
        name: dict(**row, qqqNavFraction=Decimal(row["fairValueUsd"]) / Decimal(raw["netAssetsUsd"]))
        for name, row in raw["selectedPositions"].items()
    }
    selected["SPCX"].update(domestic513100NavFraction=funds["513100"]["positions"]["SPCX"]["navFraction"],
                            ndxSeptemberExactWeightPercent=None)
    selected["PDD"].update(domestic513100Weight=None, intersectsNamedHongKongIssuers=False)
    qqq_filing = official_filing("qqq", raw["filing"])
    spy_filing = official_filing("spy", "0001193125-26-480231")
    for entity, cik in [(qqq_filing, 1067839), (spy_filing, 884394)]:
        accession = entity["accessionNumber"].replace("-", "")
        entity["documentUrl"] = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{entity['primaryDocument']}"
    return dict(qqqFiling=qqq_filing, spyFiling=spy_filing,
                qqqSourceAccess=raw["sourceAccess"], selectedDataReviewTimeUtc=raw["readAtUtc"],
                comparisonForSameTenSecurities=comparison, qqqNetAssetsUsd=raw["netAssetsUsd"],
                tenSecuritiesCombinedPercent=dict(ndx=sum(index.values()), qqq=sum(qqq.values()),
                                                   domestic513100=sum(fund_top_ten.values())),
                selected=selected, nasdaqAnnouncedSpcxIndexEntry=raw["nasdaqAnnouncedSpcxIndexEntry"])


def audit(hkex_original=None):
    scope_file = HERE / "publication-evidence.json"
    publication = read(scope_file)
    if hkex_original is not None:
        notice = publication["hkexSupplement"]
        require(sha(hkex_original) == notice["sha256"], "Official HKEX source hash differs")
        text = " ".join(PdfReader(hkex_original).pages[notice["documentPage"] - 1].extract_text().split())
        require("30 September 2026" in text and "7 December 2026" in text,
                "Official HKEX review and effective dates differ")
    holdings = ROOT / "reports/2026-12-11-etf-holdings-pilot/holdings.json"
    nav = ROOT / "reports/2026-12-11-etf-holdings-nav-coverage/coverage.json"
    indexes = ROOT / "reports/2026-12-11-etf-index-coverage/index-coverage.json"
    h, n, i = map(read, (holdings, nav, indexes))
    require(h["period_end"] == n["periodEnd"] == i["targetWeightDate"] == PERIOD
            and n["holdingsReportSha256"] == sha(holdings), "Report input period or hashes differ")
    funds = fund_records(h["funds"], n["funds"])
    pairs = {name: analyze_pair(weights, funds) for name, weights in PAIRS.items()}
    for name, pair in pairs.items():
        require(pair["weights"] == {code: Decimal(value) for code, value in h["portfolios"][name]["weights"].items()},
                f"Portfolio weights differ for {name}")
    named = {name: {row["name"] for code in weights for row in funds[code]["positions"].values()}
             for name, weights in PAIRS.items()}
    cross_matches = sorted(named["us_equity"] & named["hk_equity"])
    return dict(schemaVersion=1, periodEnd=PERIOD, sourceHashes={path.name: sha(path) for path in (holdings, nav, indexes)},
                captureManifests=check_snapshots(), publicationEvidenceSha256=sha(scope_file), funds=funds, portfolios=pairs,
                crossPortfolioRepeatInNamedDirectEquities=cross_matches,
                crossPortfolioFullCompanyOverlap=None, nestedSecurities03088=None,
                sectorExposuresUseDirectStockValue=True, turnoverOrReturnsChanged=False,
                qqqSeparateReference=qqq_compare(funds, i["indexes"]["NDX"]),
                unknownBenchmarkWeights=[code for code in ("SPX", "HSI", "HSTECH")
                                         if i["indexes"][code]["status"] != "verified"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write a newly generated report")
    parser.add_argument("--hkex-original", type=Path, help="Verify the externally retained official source PDF")
    args = parser.parse_args()
    result = (json.dumps(audit(args.hkex_original), ensure_ascii=False, indent=2, default=str) + "\n").encode()
    if args.output:
        with args.output.open("xb") as f:
            f.write(result)
    else:
        require(result == (HERE / "assessment.json").read_bytes(), "Cross-market assessment differs")
        print("Verified four official Q3 market tables, two portfolios and SEC filing metadata")


if __name__ == "__main__":
    main()
