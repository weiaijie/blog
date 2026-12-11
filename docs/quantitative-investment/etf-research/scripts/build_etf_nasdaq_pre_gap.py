"""Reproduce the registered matched Nasdaq-100 study before the unresolved amount gap."""
import argparse
from datetime import date, datetime
from decimal import Decimal
import json
from pathlib import Path

from build_entry_windows import entry_schedule
from build_etf_expansion_replay import CONFIG, ROOT, candidate_inputs
from collect_etf_expansion import fund_universe, sohu
from dec10_market_data import admitted
from etf_expansion_prices import BASE_SHA, SEALS, THROUGH, assess_fund, calendar_at, snapshot_records
from etf_expansion_replay import compare, paired_worst, plans_for
from etf_research.accounting import InstrumentRules
from etf_research.publication import create, read, sha, verify_bundle
from interactive_backtest import encode

CODE = '513100'
START = date(2023, 1, 3)
END = date(2025, 4, 3)
GAP = date(2025, 4, 7)
LOCATION = 'reports/2026-12-11-nasdaq-pre-gap'
REPORT = ROOT / LOCATION
PROTOCOL_SHA = '3ab3caa0855d8fae5e16d08d03353b9e964e59d962abda9d22284399442809f2'
QUOTE_SEAL = '2f83574f7e348a39448b685d121d3c4b49db27fa9d1ee05fdb2e086115be8d11'
EVENT_PROOF_SHA = 'd84d239f781a1a20f9769c1a540a25cfa97483689f227253b7fe71652af163b2'


def verified_prices():
    sources = REPORT / 'quote-sources'
    if sha(sources / 'manifest.json') != QUOTE_SEAL:
        raise ValueError('The new historical quote collection differs from the reviewed snapshot')
    verify_bundle(sources)
    request, = read(sources / 'requests.json')
    expected = sohu(CODE, START, END)
    if any(request[key] != value for key, value in expected.items()):
        raise ValueError('The new Sohu request is outside the registered history scope')
    body = sources / (request['name'] + '.body')
    if sha(body) != request['sha256'] or body.stat().st_size != request['bytes']:
        raise ValueError('The new Sohu request does not match the raw body')
    prior, captured = snapshot_records(ROOT, SEALS, THROUGH)
    selected = [(path, row) for path, row in prior[CODE] if row['name'] in ('official_' + CODE, 'sina_' + CODE)]
    if len(selected) != 2:
        raise ValueError('The original SSE and Sina quotes cannot be bound uniquely')
    selected.append((body, request))
    observed = max(captured, datetime.fromisoformat(request['requested_at_utc']))
    calendar = calendar_at(ROOT, observed, pinned=BASE_SHA)
    fund = next(row for row in fund_universe(ROOT) if row['code'] == CODE)
    policy = read(ROOT / 'config/etf_expansion.json')
    floor = Decimal(policy['commonCapitalCny']) * policy['candidateMedianAmountOrderMultiple']
    bars, volumes, price = assess_fund(
        fund, selected, calendar, START, END, policy['candidateLiquidityLookbackSessions'], floor,
    )
    if price != read(REPORT / 'price-proof.json'):
        raise ValueError('Recomputed prices differ from the published audit')
    if (not price['priceAndLiquidityPassed'] or any(d != price['expectedDays'] for d in
                                                  (len(bars), len(volumes), price['threeSourcePriceDays']))
            or set(bars) != set(volumes) or not price['hasTwoYearCalendarSpan']):
        raise ValueError('The interval did not independently pass the original price gates')
    return bars, price, calendar.digest


def opening_by_year(play, days):
    orders_by_year = {years: {} for years in (1, 2)}
    windows_by_year = {years: 0 for years in orders_by_year}
    for sessions, endpoints in entry_schedule(days):
        _, orders = play(sessions)
        blocks = [order for order in orders if order['reason'] == 'opening_halt']
        if any(order['filled'] or order['signal'] >= order['day'] for order in blocks):
            raise ValueError('An opening halt has inconsistent order timing or quantity')
        for years, offset in endpoints.items():
            relevant = [str(order['day']) for order in blocks if order['day'] <= sessions[offset]]
            windows_by_year[years] += bool(relevant)
            counts = orders_by_year[years]
            for day in relevant:
                counts[day] = counts.get(day, 0) + 1
    return {years: dict(blockedOrders=sum(counts.values()), windows=windows_by_year[years],
                        distinctSessions=len(counts), ordersBySession=dict(sorted(counts.items())))
            for years, counts in orders_by_year.items()}


def results():
    if sha(REPORT / 'PROTOCOL.md') != PROTOCOL_SHA:
        raise ValueError('The registered study protocol differs')
    scoped_bars, price, calendar_digest = verified_prices()
    (base, _, prior_bars, prior_halts), _, _ = admitted()
    sessions = tuple(base.sessions)
    days = tuple(day for day in sessions if START <= day <= END)
    if days != tuple(sorted(scoped_bars)) or sessions[sessions.index(END) + 1] != GAP:
        raise ValueError('The new quote interval and independent baseline do not agree')
    notice_path = REPORT / 'event-proof.json'
    if sha(notice_path) != EVENT_PROOF_SHA:
        raise ValueError('The official event review differs from the approved proof')
    notice = read(notice_path)
    if notice['code'] != CODE:
        raise ValueError('The official event review is for the wrong fund')
    scope, dividends, opening_halts = candidate_inputs(price, notice, frozenset(sessions))
    config = read(CONFIG)
    case = next(row for row in config['comparisons'] if row['name'] == 'nasdaq_100')
    market = dict(calendar=sessions, bars={**prior_bars, CODE: scoped_bars},
                  windows={code: scope for code in (CODE, '513500', '511010')},
                  events=[*base.dividends, *dividends], halts=set(prior_halts) | opening_halts,
                  instruments={code: InstrumentRules(100, Decimal('.001'), False)
                               for code in (CODE, '513500', '511010')})
    comparison = compare(config, case, **market)
    if any((side[1]['count'], side[2]['count']) != (303, 60) for side in comparison['periods'].values()):
        raise ValueError('The same-start maturities differ from the registered calendar')
    reviewed = json.loads(encode(comparison))
    worst = {str(years): paired_worst(config, case, reviewed, years, **market) for years in (1, 2)}
    _, _, plays = plans_for(config, case, market['bars'], market['events'], market['halts'], market['instruments'])
    summary = dict(
        admission='qualified_scope', globalHistory='blocked', firstSession=str(START), lastSession=str(END),
        sessionCount=len(days), comparison=comparison, openingByYears=opening_by_year(plays['candidate'], days),
        referenceOpeningByYears=opening_by_year(plays['reference'], days),
        provenance=dict(protocolSha256=PROTOCOL_SHA, quoteManifestSha256=QUOTE_SEAL,
                        priceReportSha256=sha(REPORT / 'price-proof.json'), calendarSha256=calendar_digest,
                        noticeProofSha256=EVENT_PROOF_SHA, comparisonConfigSha256=sha(CONFIG)),
        sources=[dict(label='缺口前区间原件与计算', path=LOCATION + '/README.md'),
                 dict(label='全区间原报价与阻断', path='reports/2026-12-11-expansion-prices/README.md')],
        limits=dict(actualFillsVerified=False, retrospective=True, overlapIndependent=False),
    )
    return summary, worst


def build(output):
    summary, worst = results()
    output.mkdir(parents=True, exist_ok=False)
    for name, value in {'comparison.json': summary, **{f'worst-{year}.json': result
                                                      for year, result in worst.items()}}.items():
        (output / name).write_bytes(encode(value) + b'\n')
    create(output / 'manifest.json', {item.name: sha(item) for item in sorted(output.iterdir())})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--prices-only', action='store_true')
    args = parser.parse_args()
    if args.prices_only:
        _, proof, _ = verified_prices()
        print(f'Verified {proof["verifiedPriceVolumeDays"]} price and volume sessions')
    elif args.output:
        build(args.output)
    else:
        parser.error('--output is required unless only the prices are being checked')
