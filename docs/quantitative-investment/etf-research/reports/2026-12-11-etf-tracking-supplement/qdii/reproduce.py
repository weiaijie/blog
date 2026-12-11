"""Reproduce the sourced RMB total-return diagnostic for Nasdaq ETF 513100."""
import argparse
from bisect import bisect_right
import csv
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from statistics import stdev
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

from etf_research.admission import sessions_between
from etf_research.exchange_calendar import BASE_SHA, calendar_at
from etf_research.publication import encoded, read, sha, verify_bundle
from nav_fx_sources import tables

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
START, END = date(2025, 12, 31), date(2026, 6, 30)
CLOSED = {date(2026, 1, 19), date(2026, 4, 3), date(2026, 5, 25)}
PUBLISHER_SERIES_SHA256 = 'c1badbc086c87dcf00fd3600fbbeaee3eb308fb62cb3fb68cf3c47af8e52dd8c'
DISCLOSURES = 'reports/2026-12-11-etf-tracking-disclosures/disclosures.json'
NOTICES = 'reports/2026-12-11-etf-official-notices/full-findings.json'
FX_PATH = 'data/snapshots/2026-11-08-nav-fx-0536c/safe_full.body'


def publisher_levels(export):
    with ZipFile(export) as workbook:
        labels = ElementTree.fromstring(workbook.read('xl/sharedStrings.xml'))
        headings = [node.text for node in labels.findall('.//{*}t')]
        if headings != ['Trade Date', 'Index Value', 'Net Change', 'High', 'Low']:
            raise ValueError('Unrecognized Nasdaq workbook')
        sheet = ElementTree.fromstring(workbook.read('xl/worksheets/sheet1.xml'))
    levels = {}
    for row in sheet.findall('.//{*}row')[1:]:
        cells = [c.findtext('{*}v') for c in row.findall('{*}c')[:2]]
        if cells == [None, None]:
            continue
        serial, level = cells
        day = date(1899, 12, 30) + timedelta(days=int(serial))
        value = Decimal(level)
        if not START <= day <= END or not value.is_finite() or value <= 0 or day in levels:
            raise ValueError('Invalid Nasdaq index level')
        levels[day] = value
    return levels


def currency_marks(root, sessions):
    file = root / FX_PATH
    if sha(file) != read(file.parent/'manifest.json')['safe_full.body']:
        raise ValueError('Official SAFE exchange rates differ from the frozen snapshot')
    column = None
    fx = {}
    for row in tables(file.read_text(encoding='utf-8-sig')):
        if '美元' in row and '港元' in row:
            column = row.index('美元')
        if row and row[0] in sessions and column is not None:
            if row[0] in fx:
                raise ValueError('Duplicate USD central parity')
            fx[row[0]] = Decimal(row[column])/100
    if set(fx) != sessions or any(not value.is_finite() or value <= 0 for value in fx.values()):
        raise ValueError('Central parity lacks eligible dates')
    return {date.fromisoformat(day): value for day, value in fx.items()}


def pct(value):
    return str((100*value).quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP))


def audit(export, fred):
    official = HERE/'tracking-qdii-capture'
    verify_bundle(official)
    nav_receipt = {row['name']:row for row in read(official/'requests.json')}['nav_513100']
    windows = {row['name']:row for row in read(HERE/'windows-requests.json')}
    market = {row['name']:row for row in read(HERE/'market-pages/requests.json')}
    details = {row['name']:row for row in read(HERE/'source-details/requests.json')}
    closure = HERE/'source-details/nasdaq_holidays.body'
    if sha(fred) != windows['fred_graph_window']['sha256'] or sha(closure) != details['nasdaq_holidays']['sha256']:
        raise ValueError('Source bytes differ from the recorded public retrieval')
    holiday_html = closure.read_text(encoding='utf-8')
    if not all(f'{day:%B} {day.day}, {day.year}' in holiday_html for day in CLOSED):
        raise ValueError('Could not find the non-overlapping official Nasdaq holiday dates')
    levels = publisher_levels(export)
    series = ''.join(f'{day},{level:f}\n' for day,level in sorted(levels.items()))
    if sha256(series.encode()).hexdigest() != PUBLISHER_SERIES_SHA256:
        raise ValueError('Publisher history differs from the archived daily values')
    fed = {date.fromisoformat(row['observation_date']):Decimal(row['NASDAQXNDX'])
           for row in csv.DictReader(StringIO(fred.read_text(encoding='utf-8'))) if row['NASDAQXNDX']}
    rounded = {day:level.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) for day,level in levels.items()}
    if rounded != fed:
        raise ValueError('Publisher close does not match its FRED distribution')

    receipt_at = datetime.fromisoformat(nav_receipt['requested_at_utc'])
    schedule = sessions_between(calendar_at(PROJECT,receipt_at,pinned=BASE_SHA).ranges,START,END)
    source_nav = read(official/'nav_513100.body')
    rows = source_nav['aaData']
    nav = {date.fromisoformat(row['valuationDate']):Decimal(row['shareNetValue']) for row in rows}
    if (nav_receipt['status'] != 200 or nav_receipt['sha256'] != sha(official/'nav_513100.body')
            or len(rows) != len(nav) or set(nav) != set(schedule)
            or any(row['code'] != '513100' for row in rows)
            or any(not unit.is_finite() or unit <= 0 for unit in nav.values())):
        raise ValueError('Wrong or incomplete official Nasdaq fund NAV dates')
    if set(schedule)-levels.keys() != CLOSED:
        raise ValueError('Nasdaq index close missing on a day beyond confirmed holiday differences')
    notices = read(PROJECT/NOTICES)['securityEvidence']['513100']
    if (any(str(START) < row['exDate'] <= str(END) for row in notices['dividends'])
            or notices['prelistingConversion'] is not None):
        raise ValueError('Unexpected dividend or conversion requiring a new calculation')

    fx = currency_marks(PROJECT,{str(day) for day in schedule})
    us_days = sorted(levels)
    matched = {day:us_days[bisect_right(us_days,day)-1] for day in schedule}
    benchmark = {day:levels[day_us]*fx[day] for day,day_us in matched.items()}
    active = [nav[b]/nav[a] - benchmark[b]/benchmark[a] for a,b in zip(schedule,schedule[1:])]
    common = [day for day in schedule if day not in CLOSED]
    active_common = [nav[b]/nav[a] - benchmark[b]/benchmark[a] for a,b in zip(common,common[1:])]
    gain = nav[END]/nav[START]-1
    baseline = benchmark[END]/benchmark[START]-1
    report = read(PROJECT/DISCLOSURES)['funds']['513100']['interim2026']
    def round_pct(value):
        return (100*value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    if (round_pct(gain),round_pct(baseline)) != tuple(Decimal(report[k])
            for k in ('netValueReturnPct','benchmarkReturnPct')):
        raise ValueError('NAV or matched CNY total-return benchmark conflicts with the published interim filing')

    output = dict(benchmarkCode='XNDX',benchmark=report['benchmark'],
                  begin=str(schedule[1]),through=str(END),anchor=str(START),marks=len(schedule),returns=len(active),
                  netValueReturnPct=pct(gain),benchmarkReturnPct=pct(baseline),differencePp=pct(gain-baseline),
                  dailyTrackingErrorPct=pct(stdev(active)),annualizedTrackingErrorPct=pct(stdev(active)*Decimal(252).sqrt()),
                  matchedInterimDisclosure=True,interimFundReturnPct=report['netValueReturnPct'],
                  interimBenchmarkReturnPct=report['benchmarkReturnPct'],interimSha256=report['sourceSha256'],
                  estimationScope='CNY benchmark reconstructed from XNDX closes and official USD central parity',
                  exchangeHolidayCarry=[dict(valuationDate=str(day),indexCloseDate=str(matched[day])) for day in sorted(CLOSED)],
                  commonDateSensitivity=dict(marks=len(common),intervals=len(active_common),
                                             annualizedIntervalDispersionPct=pct(stdev(active_common)*Decimal(252).sqrt())),
                  returnsSource=dict(officialIndexSha256=market['nasdaq_export']['sha256'],
                                     officialIndexSeriesSha256=PUBLISHER_SERIES_SHA256,
                                     officialNavSha256=nav_receipt['sha256'],
                                     fredTwoDecimalCheckCount=len(fed),officialUsdCnySha256=sha(PROJECT/FX_PATH),
                                     indexRequestedAt=market['nasdaq_export']['requestedAt'],
                                     navRequestedAt=nav_receipt['requested_at_utc']),
                  dividends=[])
    return dict(schemaVersion=1,scope='retrospective_fx_adjusted_interim_nav_tracking',calendarSha256=BASE_SHA,
                interimLedgerSha256=sha(PROJECT/DISCLOSURES),noticeLedgerSha256=sha(PROJECT/NOTICES),
                annualizationSessions=252,activeReturnStdev='sample',funds={'513100':output})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nasdaq-export',type=Path,required=True)
    parser.add_argument('--fred-close',type=Path,required=True)
    args = parser.parse_args()
    sys.stdout.buffer.write(encoded(audit(args.nasdaq_export,args.fred_close)))
