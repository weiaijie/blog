"""Bind the first reviewed candidate cohort and rebuild its matched-window simulations."""
import argparse
from datetime import date
from decimal import Decimal
from pathlib import Path

from audit_etf_candidate_notices import PILOT, audit as audit_notices
from dec10_market_data import THROUGH, admitted
from etf_expansion_prices import audit_prices
from etf_expansion_replay import compare, paired_worst
from etf_research.accounting import Dividend, InstrumentRules
from etf_research.publication import read, sha
from interactive_backtest import encode

ROOT = Path(__file__).resolve().parents[1]
PRICE_REPORT = ROOT / 'reports/2026-12-11-expansion-prices/prices.json'
NOTICE_REPORT = ROOT / 'reports/2026-12-11-etf-official-notices/pilot-proof.json'
DEFAULT_CAPTURES = NOTICE_REPORT.parent / 'captures'
CONFIG = ROOT / 'config/etf_expansion_comparisons.json'


def candidate_inputs(price, notice, valid_days):
    # Collection and exchange register coverage remain separately evidenced.
    through = date.fromisoformat(price['through'])
    start = date.fromisoformat(price['firstExpected'])
    if (price['priceAndLiquidityPassed'] is not True or notice['from'] != str(start)
            or notice['through'] != str(through) or notice['matchesQuarterMarketRegister'] is not True
            or notice['targetRegisterRows'] != len(notice['secondaryHalts'])
            or not notice['productFeeObservations'] or notice['dividends'] is None
            or any(notice[key] is None for key in ('contractAndFeeChanges', 'secondaryHalts'))):
        raise ValueError('Candidate price or official event eligibility has not been verified')
    prelisting = notice['prelistingConversion']
    if prelisting and (prelisting['standingAtListing'] != 'post_conversion'
                       or not date.fromisoformat(prelisting['conversionDate']) < start
                       or date.fromisoformat(prelisting['listingDate']) != start):
        raise ValueError('An unbooked share conversion intersects the replay')
    events = []
    for row in notice['dividends']:
        event = Dividend(price['code'], *(date.fromisoformat(row[key])
                                         for key in ('announced', 'recordDate', 'exDate', 'paymentDate')),
                         Decimal(row['amountPerShare']))
        if (not start <= event.record_date < event.ex_date <= event.pay_date <= through
                or any(day not in valid_days for day in (event.record_date, event.ex_date, event.pay_date))):
            raise ValueError('A distribution falls outside the verified exchange calendar')
        events.append(event)
    halts = {(date.fromisoformat(row['date']), price['code']) for row in notice['secondaryHalts']
             if row['haltsOpening']}
    if any(day not in valid_days or not start <= day <= through for day, _ in halts):
        raise ValueError('A halt falls outside the verified exchange calendar')
    return (start, through), events, halts


def inputs(notice_captures):
    config = read(CONFIG)
    verified_bars, volumes, price_report = audit_prices()
    notice_report = audit_notices(notice_captures, pilot=True)
    if price_report != read(PRICE_REPORT) or notice_report != read(NOTICE_REPORT):
        raise ValueError('Recomputed price or notice evidence differs from the public report')
    (base, _, original, original_halts), _, _ = admitted()
    valid_days = frozenset(base.sessions)
    bars = {**original, **verified_bars}
    events, halts = list(base.dividends), set(original_halts)
    # All trials lack intraday reversal and use the frozen open-only fill proxy.
    rules = {code: InstrumentRules(100, Decimal('.001'), False) for code in bars}
    start = date.fromisoformat(price_report['requestedStart'])
    windows = {code: (start, THROUGH) for code in original}
    qualifications = {}
    for code in PILOT:
        notice = notice_report['securityEvidence'][code]
        window, distributions, opening_halts = candidate_inputs(price_report['funds'][code], notice, valid_days)
        if set(verified_bars[code]) != set(volumes[code]):
            raise ValueError('Candidate volume evidence does not cover the entire price set')
        windows[code] = window
        events.extend(distributions)
        halts.update(opening_halts)
        qualifications[code] = dict(fromDate=str(window[0]), through=str(window[1]),
                                    verifiedSessions=len(verified_bars[code]),
                                    bookedDividends=len(distributions), verifiedOpeningHalts=len(opening_halts),
                                    prelistingConversion=notice['prelistingConversion'],
                                    priceEvidence=price_report['funds'][code]['priceAndLiquidityPassed'])
    cases = [row for row in config['comparisons'] if set(row['weights']) <= windows.keys()]
    if len(cases) != len(PILOT):
        raise ValueError('The registered first wave must yield one paired case per approved ETF')
    proof = dict(through=str(THROUGH), candidateQualifications=qualifications,
                 waiting=[row['name'] for row in config['comparisons'] if row not in cases],
                 provenance=dict(priceReportSha256=sha(PRICE_REPORT), noticeReportSha256=sha(NOTICE_REPORT),
                                 comparisonConfigSha256=sha(CONFIG), anchorVersion='verified-2026-12-10',
                                 calendarSha256=price_report['calendarSha256']),
                 limits=dict(realMoney=False, independentlyCompleteHistoricalHaltCensus=False,
                             actualExecutablePricesVerified=False, researchHorizon='retrospective'))
    return config, cases, dict(calendar=base.sessions, bars=bars, windows=windows, events=events,
                               halts=halts, instruments=rules), proof


def build(notice_captures):
    config, cases, market, proof = inputs(notice_captures)
    results = [compare(config, case, **market) for case in cases]
    return dict(through=proof.pop('through'), candidateQualifications=proof.pop('candidateQualifications'),
                comparisons=results, **proof)


def detail_files(notice_captures, report_path, out):
    config, cases, market, proof = inputs(notice_captures)
    archive = read(report_path)
    if {key: archive[key] for key in proof} != proof:
        raise ValueError('Worst-window archive evidence differs')
    out.mkdir(parents=True, exist_ok=False)
    for case, recorded in zip(cases, archive['comparisons'], strict=True):
        for years in config['entryHorizonsYears']:
            if recorded['periods']['candidate'][str(years)]['count']:
                detail = paired_worst(config, case, recorded, years, **market)
                line = encode(detail) + b'\n'
                with (out / f'{case["name"]}-{years}.json').open('xb') as target:
                    target.write(line)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--notice-captures', type=Path, default=DEFAULT_CAPTURES)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--detail-from', type=Path)
    args = parser.parse_args()
    if args.detail_from:
        detail_files(args.notice_captures, args.detail_from, args.output)
    else:
        result = build(args.notice_captures)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('xb') as out:
            out.write(encode(result) + b'\n')
