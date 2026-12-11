"""Rebuild the three domestic ETF daily tracking audits from sealed records."""
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
from statistics import stdev
from urllib.parse import parse_qs, urlsplit

from etf_research.admission import sessions_between
from etf_research.exchange_calendar import BASE_SHA, calendar_at
from etf_research.publication import encoded, read, sha, verify_bundle

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PERIOD = (date(2025, 12, 31), date(2026, 6, 30))
BENCHMARKS = {'510500': '000905', '512100': '000852', '510880': '000015'}
INTERIM = ROOT / 'reports/2026-12-11-etf-tracking-disclosures/disclosures.json'
NOTICES = ROOT / 'reports/2026-12-11-etf-official-notices/full-findings.json'


def fetch_record(folder, receipts, name, host):
    row = receipts[name]
    file = folder / (name + '.body')
    url = urlsplit(row['url'])
    if (url.scheme != 'https' or url.hostname != host or row['final_url'] != row['url']
            or row['status'] != 200 or row['curl_exit'] != 0 or row['sha256'] != sha(file)):
        raise ValueError('Invalid official response: ' + name)
    return json.loads(file.read_bytes(), parse_float=Decimal), parse_qs(url.query), row


def series(rows, code, identity, timestamp, value, schedule):
    values = {}
    for row in rows:
        day = date.fromisoformat(row[timestamp])
        amount = Decimal(row[value])
        if row[identity] != code or day in values or not amount.is_finite() or amount <= 0:
            raise ValueError(f'Invalid daily record: {code} {day}')
        values[day] = amount
    if set(values) != set(schedule):
        raise ValueError('Date coverage disagrees with the independent exchange calendar: ' + code)
    return values


def signed_pct(factor):
    return str((100 * factor).quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP))


def audit():
    index_dir, nav_dir = HERE/'tracking-source-pilot', HERE/'tracking-csrc-history'
    for folder in (index_dir, nav_dir, HERE/'tracking-manager-detail'):
        verify_bundle(folder)
    index_requests = {row['name']: row for row in read(index_dir/'requests.json')}
    nav_requests = {row['name']: row for row in read(nav_dir/'requests.json')}
    observed = max(datetime.fromisoformat(row['requested_at_utc']) for row in nav_requests.values())
    calendar = calendar_at(ROOT, observed, pinned=BASE_SHA)
    sessions = sessions_between(calendar.ranges, *PERIOD)
    disclosures = read(INTERIM)['funds']
    notices = read(NOTICES)['securityEvidence']
    output = {}
    for code, index in BENCHMARKS.items():
        nav, nav_parameters, nav_meta = fetch_record(nav_dir, nav_requests, 'nav_'+code, 'eid.csrc.gov.cn')
        index_rows, index_parameters, index_meta = fetch_record(
            index_dir, index_requests, 'index_'+index, 'www.csindex.com.cn')
        request = {item['name']: item['value'] for item in json.loads(nav_parameters['aoData'][0])}
        if ((request['fundCode'], request['startDate'], request['endDate'], request['iDisplayStart'])
                != (code, *map(str, PERIOD), 0)
                or (nav['iTotalRecords'], nav['iTotalDisplayRecords']) != (len(sessions), len(sessions))
                or index_parameters != {'indexCode': [index], 'startDate': ['20251231'], 'endDate': ['20260630']}
                or index_rows['code'] != '200'):
            raise ValueError('Wrong date range, benchmark, or truncated official response: ' + code)
        levels = series(index_rows['data'], index, 'indexCode', 'tradeDate', 'close', sessions)
        units = series(nav['aaData'], code, 'code', 'valuationDate', 'shareNetValue', sessions)
        distributions = [row for row in notices[code]['dividends']
                         if str(PERIOD[0]) < row['exDate'] <= str(PERIOD[1])]
        cash = {date.fromisoformat(row['exDate']): Decimal(row['amountPerShare']) for row in distributions}
        if len(cash) != len(distributions) or not set(cash) <= set(sessions[1:]):
            raise ValueError('Duplicate dividend or non-session ex-date: ' + code)
        conversion = notices[code]['prelistingConversion']
        if conversion and str(PERIOD[0]) < conversion['conversionDate'] <= str(PERIOD[1]):
            raise ValueError('This comparison does not model in-period conversion: ' + code)
        growth = Decimal(1)
        differences = []
        for before, day in zip(sessions, sessions[1:]):
            base = units[before] - cash.get(day, Decimal(0))
            if base <= 0:
                raise ValueError('Invalid ex-dividend base: ' + code)
            fund_factor = units[day] / base
            index_factor = levels[day] / levels[before]
            growth *= fund_factor
            differences.append(fund_factor - index_factor)
        fund_return = growth - 1
        index_return = levels[PERIOD[1]] / levels[PERIOD[0]] - 1
        interim = disclosures[code]['interim2026']
        reported = (Decimal(interim['netValueReturnPct']), Decimal(interim['benchmarkReturnPct']))
        rounded = tuple((100 * value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                        for value in (fund_return, index_return))
        if rounded != reported or (interim['periodStart'], interim['periodEnd']) != ('2026-01-01', str(PERIOD[1])):
            raise ValueError('Fund or benchmark differs from its filed interim return: ' + code)
        daily = stdev(differences)
        output[code] = dict(
            benchmarkCode=index, benchmark=interim['benchmark'], begin=str(sessions[1]),
            through=str(sessions[-1]), anchor=str(sessions[0]), marks=len(sessions), returns=len(differences),
            netValueReturnPct=signed_pct(fund_return), benchmarkReturnPct=signed_pct(index_return),
            differencePp=signed_pct(fund_return-index_return),
            dailyTrackingErrorPct=signed_pct(daily),
            annualizedTrackingErrorPct=signed_pct(daily * Decimal(252).sqrt()),
            matchedInterimDisclosure=True, interimFundReturnPct=interim['netValueReturnPct'],
            interimBenchmarkReturnPct=interim['benchmarkReturnPct'], interimSha256=interim['sourceSha256'],
            returnsSource=dict(officialIndexSha256=index_meta['sha256'], officialNavSha256=nav_meta['sha256'],
                               indexRequestedAt=index_meta['requested_at_utc'],
                               navRequestedAt=nav_meta['requested_at_utc']),
            dividends=distributions)
    return dict(schemaVersion=1, scope='retrospective_domestic_interim_nav_tracking', calendarSha256=BASE_SHA,
                interimLedgerSha256=sha(INTERIM), noticeLedgerSha256=sha(NOTICES), annualizationSessions=252,
                activeReturnStdev='sample', funds=output)


if __name__ == '__main__':
    import sys
    sys.stdout.buffer.write(encoded(audit()))
