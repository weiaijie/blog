"""Reproduce the registered Nasdaq-100 and S&P 500 pair after the price-evidence gap."""
import argparse
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from pypdf import PdfReader

from audit_etf_candidate_notices import CAPTURE_SEALS, DOCUMENTS, audit, annual_catalog, Capture, CATALOG
from build_entry_windows import entry_schedule
from build_etf_expansion_replay import CONFIG, DEFAULT_CAPTURES, PRICE_REPORT, ROOT, candidate_inputs
from collect_etf_expansion import fund_universe
from dec10_market_data import THROUGH, admitted
from etf_expansion_prices import BASE_SHA, SEALS, assess_fund, audit_prices, calendar_at, snapshot_records
from etf_expansion_replay import compare, paired_worst, plans_for
from etf_research.accounting import InstrumentRules
from etf_research.publication import create, read, sha, verify_bundle
from interactive_backtest import encode

CODE = '513100'
GAP = date(2025, 4, 7)
START = date(2025, 4, 8)
LOCATION = Path('reports/2026-12-11-nasdaq-post-gap')
REPORT = ROOT / LOCATION
PROTOCOL_SHA = '21ab904ff1534a5e3e4729a1a89289d586aec97c873b3f5e1a9ae79c12824137'
DOCUMENT_ARCHIVE_SHA = '1460a20cae1ccb9ab7959e7fccb55653b2b3ea2da26975f660506dfe5df8260e'
PERIOD_MANIFEST_SHA = '528740e6a162b79d0cad48b754b865b9baf2f13c095ae89e383de0650ab4b257'
FULL_FINDINGS_SHA = '2f29d19293f823d844de1bd1b7ffcdbe7c6060255614db70812dd6829eca8b9e'
DENOMINATED_RULES = (
    'https://www.sse.com.cn/lawandrules/sselawsrules2025/repeal/rules/c/c_20250612_10824490.shtml',
    'https://www.sse.com.cn/lawandrules/sselawsrules2025/stocks/exchange/c/c_20260424_10816482.shtml',
)


def scoped_prices(sessions):
    bars, volumes, full = audit_prices()
    history = full['funds'][CODE]
    if (full != read(PRICE_REPORT) or history['priceAndLiquidityPassed']
            or set(history['volumeIssues']) != {str(GAP)}
            or any(history[key] for key in ('missingPriceDates', 'conflictingPriceDates', 'unexpectedCalendarDates'))
            or sessions[sessions.index(GAP) + 1] != START):
        raise ValueError('The registered post-gap interval no longer matches the original evidence')
    thresholds = read(ROOT / 'config/etf_expansion.json')
    lookback = thresholds['candidateLiquidityLookbackSessions']
    floor = Decimal(thresholds['commonCapitalCny']) * thresholds['candidateMedianAmountOrderMultiple']
    records, observed = snapshot_records(ROOT, SEALS, THROUGH)
    calendar = calendar_at(ROOT, observed, pinned=BASE_SHA)
    fund = next(fund for fund in fund_universe(ROOT) if fund['code'] == CODE)
    scoped, scoped_volume, proof = assess_fund(fund, records[CODE], calendar, START, THROUGH, lookback, floor)
    expected = {day for day in sessions if START <= day <= THROUGH}
    if (not proof['priceAndLiquidityPassed'] or set(scoped) != expected or set(scoped_volume) != expected
            or any(scoped[day] != bars[CODE][day] or scoped_volume[day] != volumes[CODE][day] for day in expected)):
        raise ValueError('The consecutive interval did not independently pass the original price gates')
    return scoped, proof, history['volumeIssues']


def period_controls():
    folder = REPORT / 'period-documents'
    if sha(folder / 'manifest.json') != PERIOD_MANIFEST_SHA:
        raise ValueError('Periodic report manifest differs from reviewed bytes')
    verify_bundle(folder)
    sections = {'interim_2025': ('6.4.11', 29), 'annual_2025': ('7.4.11', 42), 'interim_2026': ('6.4.11', 30)}
    expected = {*sections, 'prospectus_2026'}
    records = read(folder / 'requests.json')
    if {row['name'] for row in records} != expected or len(records) != len(expected):
        raise ValueError('Unexpected set of period disclosures')
    controls = []
    for row in records:
        name = row['name']
        path = folder / (name + '.body')
        captured = datetime.fromisoformat(row['requested_at_utc'])
        if (not row['url'].startswith('https://www.sse.com.cn/disclosure/fund/announcement/')
                or '/513100_' not in row['url'] or row['effective_url'] != row['url']
                or row['status'] != 200 or row['exit_code'] or row['error']
                or captured.utcoffset() is None or captured.date() <= THROUGH
                or sha(path) != row['sha256'] or path.stat().st_size != row['bytes']):
            raise ValueError('Unqualified original 513100 disclosure: ' + name)
        if name in sections:
            section, page = sections[name]
            body = re.sub(r'\s+', '', PdfReader(path).pages[page - 1].extract_text())
            if section + '利润分配情况本基金本报告期内无利润分配' not in body:
                raise ValueError('Formal report does not confirm no distributions: ' + name)
            controls.append(dict(name=name, section=section, page=page, url=row['url'],
                                 sha256=row['sha256'], capturedAtUtc=row['requested_at_utc']))
    return controls


def scoped_notices():
    file = REPORT / 'official-notices.zip'
    findings = DEFAULT_CAPTURES.parent / 'full-findings.json'
    if sha(file) != DOCUMENT_ARCHIVE_SHA or sha(findings) != FULL_FINDINGS_SHA:
        raise ValueError('The registered announcement evidence differs')
    original = read(DEFAULT_CAPTURES / DOCUMENTS / 'manifest.json')
    targets = {name for name in original if re.fullmatch(r'notice_513100_\d+\.body', name)}
    with TemporaryDirectory() as tmp, ZipFile(file) as archive:
        if set(archive.namelist()) != targets or len(archive.namelist()) != len(targets) or len(targets) != 148:
            raise ValueError('The announcement archive does not cover the exact reviewed 513100 set')
        for name in sorted(targets):
            body = archive.read(name)
            if sha256(body).hexdigest() != original[name]:
                raise ValueError('Announcement differs from original exchange capture: ' + name)
            (Path(tmp) / name).write_bytes(body)
        reviewed = audit(DEFAULT_CAPTURES, False, codes=(CODE,), supplemental_documents=Path(tmp))
    notice = reviewed['securityEvidence'][CODE]
    if notice != read(findings)['securityEvidence'][CODE]:
        raise ValueError('Recomputed event proof differs from the published full-interval audit')
    catalog = annual_catalog(Capture(DEFAULT_CAPTURES / CATALOG), CODE)
    conversion_titles = ('份额折算', '拆分', '合并基金份额')
    if (notice['dividends'] or notice['prelistingConversion'] is not None
            or any(any(fragment in row['TITLE'] for fragment in conversion_titles) for row in catalog)):
        raise ValueError('The registered zero-distribution or share-conversion review is no longer valid')
    halts = [row for row in notice['secondaryHalts'] if START <= date.fromisoformat(row['date']) <= THROUGH]
    scoped = dict(notice, **{'from': str(START)}, targetRegisterRows=len(halts), secondaryHalts=halts,
                  distributionPeriodControls=period_controls())
    return scoped


def opening_orders(play, days):
    counts = {}
    windows = 0
    for sessions, _ in entry_schedule(days):
        _, orders = play(sessions)
        blocked = [order for order in orders if order['symbol'] == CODE and order['reason'] == 'opening_halt']
        windows += bool(blocked)
        for order in blocked:
            if order['filled'] or order['signal'] >= order['day']:
                raise ValueError('A blocked order has inconsistent time or fill evidence')
            day = str(order['day'])
            counts[day] = counts.get(day, 0) + 1
    return dict(blockedOrders=sum(counts.values()), windows=windows, distinctSessions=len(counts),
                ordersBySession=dict(sorted(counts.items())))


def build(output):
    if sha(REPORT / 'PROTOCOL.md') != PROTOCOL_SHA:
        raise ValueError('Pre-replay protocol differs')
    (base, _, original, base_halts), _, _ = admitted()
    calendar = tuple(base.sessions)
    scoped, price, issues = scoped_prices(calendar)
    notice = scoped_notices()
    scope, dividends, opening_halts = candidate_inputs(price, notice, frozenset(calendar))
    config = read(CONFIG)
    case = next(row for row in config['comparisons'] if row['name'] == 'nasdaq_100')
    market = dict(calendar=calendar, bars={**original, CODE: scoped},
                  windows={code: scope for code in (CODE, '513500', '511010')},
                  events=[*base.dividends, *dividends], halts=set(base_halts) | opening_halts,
                  instruments={code: InstrumentRules(100, Decimal('.001'), False)
                               for code in (CODE, '513500', '511010')})
    comparison = compare(config, case, **market)
    days = tuple(sorted(scoped))
    if (comparison['sessionCount'] != len(days)
            or any(side[2]['count'] for side in comparison['periods'].values())):
        raise ValueError('Comparison window completeness differs from the registered sample')
    worst = paired_worst(config, case, json.loads(encode(comparison)), 1, **market)
    _, _, plays = plans_for(config, case, market['bars'], market['events'], market['halts'], market['instruments'])
    opening = opening_orders(plays['candidate'], days)
    opening.update(registeredOpeningSessions=len(opening_halts),
                   registeredAfternoonSessions=len(notice['secondaryHalts']) - len(opening_halts))
    summary = dict(
        admission='qualified_scope', globalHistory='blocked', firstSession=str(days[0]), lastSession=str(days[-1]),
        sessionCount=len(days), comparison=comparison, opening=opening, gap=dict(date=str(GAP), issues=issues),
        priceEvidence=price, announcementEvidence=notice,
        provenance=dict(protocolSha256=PROTOCOL_SHA, originalPriceReportSha256=sha(PRICE_REPORT),
                        originalNoticeFindingsSha256=FULL_FINDINGS_SHA, periodManifestSha256=PERIOD_MANIFEST_SHA,
                        originalNoticeManifestSha256=CAPTURE_SEALS[DOCUMENTS],
                        announcementArchiveSha256=DOCUMENT_ARCHIVE_SHA, replayConfigSha256=sha(CONFIG),
                        sseRuleSources=DENOMINATED_RULES),
        sources=[dict(label='连续区间研究与证据', path=str(LOCATION.as_posix()) + '/README.md'),
                 dict(label='全区间行情门槛', path='reports/2026-12-11-expansion-prices/README.md'),
                 dict(label='全区间公告核验', path='reports/2026-12-11-etf-official-notices/README.md')],
        limits=dict(actualFillsVerified=False, retrospective=True, overlapIndependent=False),
    )
    output.mkdir(parents=True, exist_ok=False)
    for name, result in (('comparison.json', summary), ('worst.json', worst)):
        (output / name).write_bytes(encode(result) + b'\n')
    create(output / 'manifest.json', {item.name: sha(item) for item in sorted(output.iterdir())})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    build(parser.parse_args().output)
