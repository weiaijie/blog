"""Verify the recovered manager NAV dates without filling a missing index."""
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import re
import sys

from etf_research.admission import sessions_between
from etf_research.exchange_calendar import BASE_SHA, calendar_at
from etf_research.publication import encoded, read, sha
from nav_fx_sources import tables

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]


def verify():
    market = HERE/'market-pages'
    rows = {record['name']:record for record in read(market/'requests.json')}
    nav = {}
    received = []
    for page in range(1,7):
        name = f'hk_nav{page}'
        entry = rows[name]
        body = market/(name+'.body')
        if entry['httpStatus'] != 200 or sha(body) != entry['sha256']:
            raise ValueError('Incorrect manager NAV response')
        received.append(entry['receivedAt'])
        html = body.read_text(encoding='utf-8-sig')
        if (not re.search(r'name="fundcode"\s+value="513180"',html)
                or f"currentPage = '{page}'" not in html or "totalPage = '6'" not in html):
            raise ValueError('Unexpected manager fund or page')
        for row in tables(html):
            if not row or not re.fullmatch(r'\d{4}-\d\d-\d\d',row[0]):
                continue
            day,unit = date.fromisoformat(row[0]),Decimal(row[1])
            if day in nav or not unit.is_finite() or unit <= 0:
                raise ValueError('Duplicate or invalid manager NAV')
            nav[day] = unit
    calendar = calendar_at(PROJECT,datetime.fromisoformat(max(received)),pinned=BASE_SHA)
    dates = sessions_between(calendar.ranges,date(2025,12,31),date(2026,6,30))
    if set(dates) != set(nav):
        raise ValueError('Manager NAV dates differ from the independent calendar')
    notices = read(PROJECT/'reports/2026-12-11-etf-official-notices/full-findings.json')['securityEvidence']['513180']
    if (any(str(dates[0]) < row['exDate'] <= str(dates[-1]) for row in notices['dividends'])
            or notices['prelistingConversion'] is not None):
        raise ValueError('Manager NAV series needs in-period corporate action processing')
    result = 100*(nav[dates[-1]]/nav[dates[0]]-1)
    interim = read(PROJECT/'reports/2026-12-11-etf-tracking-disclosures/disclosures.json')['funds']['513180']['interim2026']
    if result.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP) != Decimal(interim['netValueReturnPct']):
        raise ValueError('Manager daily NAV differs from the interim return')
    chart = [rows[name] for name in ('hstech_chart','hstech_chart_hkg')]
    if any(r['httpStatus'] != 404 or sha(market/(r['name']+'.body')) != r['sha256'] for r in chart):
        raise ValueError('Unexpected index chart response')
    return {'513180':dict(status='missing_verified_daily_benchmark',fundNavMarks=len(dates),
                          netValueReturnPct=str(round(result,6)),interimNetValueReturnPct=interim['netValueReturnPct'],
                          interimBenchmarkReturnPct=interim['benchmarkReturnPct'],annualizedTrackingErrorPct=None,
                          anchor=str(dates[0]),through=str(dates[-1]),managerNavReceivedThrough=max(received),
                          benchmarkRequests=chart)}


if __name__ == '__main__':
    sys.stdout.buffer.write(encoded(verify()))
