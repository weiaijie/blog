"""Rebuild the next three registered ETF allocations and preserve the reviewed first cohort."""
import argparse
from datetime import date
from decimal import Decimal
from pathlib import Path

from audit_etf_candidate_notices import audit as audit_notices
from build_etf_expansion_replay import CONFIG, DEFAULT_CAPTURES, PRICE_REPORT, candidate_inputs
from dec10_market_data import THROUGH, admitted
from etf_expansion_prices import audit_prices
from etf_expansion_replay import compare, paired_worst
from etf_research.accounting import InstrumentRules
from etf_research.publication import create, read, sha, verify_bundle
from interactive_backtest import encode

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / 'reports/2026-12-11-expansion-next-pairs'
FULL_NOTICES = DEFAULT_CAPTURES.parent / 'full-findings.json'
FULL_NOTICES_SHA = '2f29d19293f823d844de1bd1b7ffcdbe7c6060255614db70812dd6829eca8b9e'
FIRST = ROOT / 'reports/2026-12-11-expansion-first-pairs/comparisons.json'
FIRST_SHA = '73b8f4c42ec54c1a8613640d27352db2a6d96e401db0683ebf8dac3fb4b08a24'
CANDIDATES = ('513180', '511130', '518880')


def inputs(notice_bodies):
    if sha(FULL_NOTICES) != FULL_NOTICES_SHA or sha(FIRST) != FIRST_SHA:
        raise ValueError('Official audit or first comparison differs from its reviewed version')
    config = read(CONFIG)
    bars, volumes, prices = audit_prices()
    if prices != read(PRICE_REPORT):
        raise ValueError('Recomputed three-source price and volume evidence differs')
    evidence = audit_notices(DEFAULT_CAPTURES, False, codes=CANDIDATES, supplemental_documents=notice_bodies)
    rows = evidence['securityEvidence']
    original_notices = read(FULL_NOTICES)['securityEvidence']
    if rows != {code: original_notices[code] for code in CANDIDATES}:
        raise ValueError('Rebuilt candidate official evidence differs')
    (base, _, anchors, basis_halts), _, _ = admitted()
    sessions = frozenset(base.sessions)
    initial_day = date.fromisoformat(prices['requestedStart'])
    windows = {code: (initial_day, THROUGH) for code in anchors}
    events, halts = list(base.dividends), set(basis_halts)
    approved = {}
    for code in CANDIDATES:
        verified = prices['funds'][code]
        notice = rows[code]
        window, distributions, opening_blocks = candidate_inputs(verified, notice, sessions)
        marks = set(bars[code])
        if marks != set(volumes[code]) or marks != {day for day in sessions if window[0] <= day <= window[1]}:
            raise ValueError('Official session, price and volume coverage differ: ' + code)
        windows[code] = window
        events.extend(distributions)
        halts.update(opening_blocks)
        approved[code] = dict(fromDate=str(window[0]), through=str(window[1]), verifiedSessions=len(marks),
                              bookedDividends=len(distributions), verifiedOpeningHalts=len(opening_blocks),
                              prelistingConversion=notice['prelistingConversion'], priceEvidence=True)
    all_marks = {**anchors, **{code:bars[code] for code in CANDIDATES}}
    rules = {code: InstrumentRules(100, Decimal('.001'), False) for code in all_marks}
    new_pairs = [row for row in config['comparisons'] if set(row['weights']) <= windows.keys()]
    if len(new_pairs) != len(CANDIDATES):
        raise ValueError('Each additional qualified ETF must have one registered comparison')
    market = dict(calendar=base.sessions, bars=all_marks, windows=windows, events=events, halts=halts, instruments=rules)
    return config, market, new_pairs, approved


def write_once(path, result):
    with path.open('xb') as out:
        out.write(encode(result) + b'\n')


def build(notice_bodies, output):
    config, market, new_pairs, approved = inputs(notice_bodies)
    archive = read(FIRST)
    first = {row['name']: row for row in archive['comparisons']}
    added = {row['name']: compare(config, row, **market) for row in new_pairs}
    if first.keys() & added.keys():
        raise ValueError('Additional comparisons would replace a first-cohort result')
    available = dict(first, **added)
    archive['comparisons'] = [available[row['name']] for row in config['comparisons'] if row['name'] in available]
    archive['waiting'] = [row['name'] for row in config['comparisons'] if row['name'] not in available]
    archive['candidateQualifications'].update(approved)
    archive['provenance'].update(priorComparisonSha256=FIRST_SHA, additionalNoticeAuditSha256=FULL_NOTICES_SHA,
                                 additionalCases=list(added))
    output.mkdir(parents=True, exist_ok=False)
    worst = output / 'worst'
    worst.mkdir()
    write_once(output / 'comparisons.json', archive)
    persisted = {row['name']: row for row in read(output / 'comparisons.json')['comparisons']}
    for case in new_pairs:
        summary = persisted[case['name']]
        for years in config['entryHorizonsYears']:
            if summary['periods']['candidate'][str(years)]['count']:
                detail = paired_worst(config, case, summary, years, **market)
                write_once(worst / f'{case["name"]}-{years}.json', detail)
    manifest = {file.relative_to(output).as_posix():sha(file)
                for file in sorted(output.rglob('*')) if file.is_file()}
    create(output / 'manifest.json', manifest)
    verify_bundle(output)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--notice-bodies', type=Path, default=RELEASE / 'notice-bodies')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    hashes = build(args.notice_bodies, args.output)
    print(f'Rebuilt {len(hashes) - 1} additional worst windows and the combined comparison')
