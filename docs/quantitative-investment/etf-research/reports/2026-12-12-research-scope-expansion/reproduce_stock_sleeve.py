"""Reproduce fixed 50/50 stock-sleeve replacement from disclosed A-share holdings."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FILING = "reports/2026-12-12-cn-h1-full-direct-equity/results.json"
OVERLAP = "reports/2026-12-12-research-scope-expansion/direct-stock-overlap.json"
OUTPUT = HERE / "stock-sleeve-scenarios.json"
SOURCES = {
    FILING: "0dde36daf72cc436e4df30e8f8334feea0b43b8d22843f5a0912c88d046b9a13",
    OVERLAP: "e51f76ea2176f4c87751062807d793f791aba5bf16bb13db213755460b0cbdf1",
}
PERIOD_END = "2026-06-30"
BOND_ETF = "511010"
EQUITY_ETFS = ("510300", "510880")
HYDRO = "600900"
BANKS = ("601398", "601288", "601988", "601939")
HALF = Decimal("0.50")
ZERO = Decimal(0)
SWITCHES = (Decimal("0.05"), Decimal("0.10"))


def read_source(relative):
    raw = (ROOT / relative).read_bytes()
    if sha256(raw).hexdigest() != SOURCES[relative]:
        raise ValueError(f"Disclosed source changed: {relative}")
    return json.loads(raw)


def disclosed_weights():
    filing = read_source(FILING)
    overlap = read_source(OVERLAP)
    if (
        filing["periodEnd"] != PERIOD_END
        or overlap["periodEnd"] != PERIOD_END
        or overlap["sourceInputs"][FILING] != SOURCES[FILING]
        or overlap["existingDisclosureVerifiedAt"] != filing["checkedAt"]
    ):
        raise ValueError("The filing and overlap must describe the same verified interim period")
    chosen_codes = (HYDRO, *BANKS)
    rows = {row["code"]: row for row in overlap["stocks"] if row["code"] in chosen_codes}
    if set(rows) != set(chosen_codes):
        raise ValueError("The overlapped report must contain all five A-share issuers")

    funds = {}
    for etf in EQUITY_ETFS:
        fund = filing["funds"][etf]
        nav = Decimal(fund["netAssetsCny"])
        source = overlap["allFundSources"][etf]
        if not (nav > 0 and nav == Decimal(source["netAssetsCny"]) and source["source"] == fund["source"]):
            raise ValueError(f"Fund disclosure metadata disagree: {etf}")
        positions = {}
        for code in chosen_codes:
            position = rows[code]["byFund"][etf]
            fair_value = Decimal(position["fairValueCny"])
            role_total = sum(map(Decimal, position["fairValueByInvestmentRole"].values()), ZERO)
            weight = Decimal(position["fundNavFraction"])
            if fair_value != role_total or weight != fair_value / nav or not ZERO <= weight <= 1:
                raise ValueError(f"Fund disclosure amount does not reconcile: {etf}/{code}")
            positions[code] = weight
        funds[etf] = {"netAssetsCny": nav, "positions": positions}
    return funds, {code: rows[code]["name"] for code in chosen_codes}, filing["checkedAt"]


def scenario(etf, weights, target, replaced, direct_codes):
    original_etf = HALF
    remaining_etf = original_etf - replaced
    direct_each = replaced / len(direct_codes) if direct_codes else ZERO
    direct = {code: direct_each for code in direct_codes}
    if remaining_etf + sum(direct.values(), ZERO) != HALF:
        raise ValueError("Direct equity and the remaining equity ETF must still sum to 50%")
    issuers = {}
    for code, fund_fraction in weights.items():
        baseline = original_etf * fund_fraction
        through_etf = remaining_etf * fund_fraction
        direct_fraction = direct.get(code, ZERO)
        combined = through_etf + direct_fraction
        issuers[code] = {
            "fundNavFraction": fund_fraction,
            "baselinePortfolioFraction": baseline,
            "throughEquityEtfPortfolioFraction": through_etf,
            "directPortfolioFraction": direct_fraction,
            "combinedPortfolioFraction": combined,
            "changePortfolioFraction": combined - baseline,
        }
    bank_totals = {
        key: sum((issuers[code][key] for code in BANKS), ZERO)
        for key in issuers[BANKS[0]]
    }
    return {
        "equityEtf": etf,
        "replacement": target,
        "replacedPortfolioFraction": replaced,
        "allocation": {BOND_ETF: HALF, etf: remaining_etf, **direct},
        "issuers": issuers,
        "fourBanks": bank_totals,
    }


def build(checked_at):
    funds, names, disclosed_at = disclosed_weights()
    scenarios = []
    for etf, fund in funds.items():
        weights = fund["positions"]
        scenarios.append(scenario(etf, weights, "none", ZERO, ()))
        for fraction in SWITCHES:
            scenarios.append(scenario(etf, weights, "yangtze_power", fraction, (HYDRO,)))
            scenarios.append(scenario(etf, weights, "big_four_equal", fraction, BANKS))
    return {
        "schemaVersion": 1,
        "periodEnd": PERIOD_END,
        "checkedAt": checked_at,
        "filingEvidenceCheckedAt": disclosed_at,
        "sourceInputs": SOURCES,
        "scope": "static_disclosed_direct_a_share_exposure",
        "weightDenominator": "whole_hypothetical_portfolio_net_assets",
        "stockSleeveFraction": HALF,
        "bondSleeveFraction": HALF,
        "issuerNames": names,
        "fundNetAssetsCny": {code: fund["netAssetsCny"] for code, fund in funds.items()},
        "scenarios": scenarios,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--check", action="store_true")
    options.add_argument("--output", type=Path)
    args = parser.parse_args()
    observed = (
        json.loads(OUTPUT.read_bytes())["checkedAt"]
        if args.check
        else datetime.now(timezone.utc).isoformat()
    )
    body = (json.dumps(build(observed), ensure_ascii=False, indent=2, default=str) + "\n").encode("utf-8")
    if args.check:
        if body != OUTPUT.read_bytes():
            raise ValueError("The archived static sleeve results differ")
        print("PASS: 2 source hashes, 5 disclosed issuers, 10 stock/bond scenarios")
    elif args.output:
        with args.output.open("xb") as stream:
            stream.write(body)
    else:
        sys.stdout.buffer.write(body)


if __name__ == "__main__":
    main()
