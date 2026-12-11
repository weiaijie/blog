"""Recheck public ETF 513180 qualification evidence without running a simulation."""
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
import json
import re

from pypdf import PdfReader

from audit_etf_candidate_notices import Capture, CATALOG, annual_catalog, register, register_control
from collect_etf_expansion import ROOT
from etf_research.baselines import SCENARIOS, fill_price, guard_reason
from etf_research.publication import read, sha, verify_bundle


REPORT = ROOT / 'reports/2026-12-11-expansion-513180'
SECURITY = '513180'


def pdf_text(blob):
    return [''.join(page.extract_text().split()).replace('：', ':')
            for page in PdfReader(BytesIO(blob)).pages]


def validate_origins(evidence):
    verify_bundle(evidence)
    records = {}
    for row in read(evidence / 'requests.json'):
        key = row['name']
        path = evidence / (key + '.body')
        if (key in records or sha(path) != row['sha256'] or path.stat().st_size != row['bytes']
                or row['status'] != 200 or row['exit_code'] or row['effective_url'] != row['url']):
            raise ValueError('Invalid public evidence: ' + key)
        records[key] = path.read_bytes()
    return records


def verify(root=ROOT):
    report = root / REPORT.relative_to(ROOT)
    audit = read(report / 'audit.json')
    bodies = validate_origins(report / 'evidence')
    first, last = (date.fromisoformat(audit[key]) for key in ('dataFrom', 'dataThrough'))
    bars = json.loads(bodies['sse_513180_dayk_pre_close'], parse_float=Decimal)
    scoped = [(prior, row, datetime.strptime(str(row[0]), '%Y%m%d').date())
              for prior, row in zip(bars['kline'], bars['kline'][1:])
              if int(first.strftime('%Y%m%d')) <= row[0] <= int(last.strftime('%Y%m%d'))]
    if (bars['code'] != SECURITY or len(scoped) != audit['priceAndVolumeDays']
            or audit['officialPriorCloseMatchesPreviousCloseDays'] != len(scoped)
            or any(prior[2] != row[3] or row[5] <= 0 for prior, row, _ in scoped)):
        raise ValueError('Historical opening quote or previous close mismatch')
    frozen = SCENARIOS['base']
    guards = [str(day) for prior, row, day in scoped if any(
        guard_reason(row[1], prior[2], fill_price(row[1], side, frozen), ex_day=False)
        for side in ('buy', 'sell')
    )]
    if guards != [row['date'] for row in audit['modeledOpeningGuard']]:
        raise ValueError('Existing opening buffer does not reproduce recorded dates')

    catalogdir = root / 'reports/2026-12-11-etf-official-notices/captures' / CATALOG
    catalog = Capture(catalogdir)
    entries = annual_catalog(catalog, SECURITY)
    market = [row for row in register_control(catalog) if row['secCode'] == SECURITY]
    direct = register(catalog, 'register_' + SECURITY, SECURITY, first, last)
    targeted = ['暂停' in row['TITLE'] and '停牌' not in row['TITLE'] for row in entries]
    if (len(entries) != 81 or direct != market or direct or len(guards) != 1
            or sum(targeted) != len(audit['primaryMarketDocuments'])
            or audit['officialSecondaryHaltIntervals'] or audit['accountingCashDistributionEvents']
            or audit['bookedShareConversions']):
        raise ValueError('Official announcement or accounting event scope differs')
    days = [str(day) for _, _, day in scoped]
    for row in audit['primaryMarketDocuments']:
        path = root / row['archivedBody']
        resolved = path.resolve()
        if not resolved.is_relative_to(root.resolve()) or sha(resolved) != row['sha256']:
            raise ValueError('Primary-market notice source changed')
        text = ''.join(pdf_text(resolved.read_bytes()))
        end = row['resumeDate']
        expected = [day for day in days if day == row['fromDate']] if end is None else [
            day for day in days if row['fromDate'] <= day < end
        ]
        if (row['secondaryOrderBlock'] is not False or not row['secondaryTradingExplicitlyAllowed']
                or row['secondaryClause'] not in text or '513180' not in text
                or expected != row['shanghaiSessions']):
            raise ValueError('Primary-market notice is inconsistent with recorded execution treatment')

    for key, code, expected in [('camc_dividend_history','513180',False),
                                ('camc_dividend_positive_510050','510050',True)]:
        text = bodies[key].decode('utf8')
        if f'value="{code}"' not in text or bool(re.search(r'<td>20\d{2}-\d\d-\d\d</td>', text)) != expected:
            raise ValueError('Manager distribution history and control do not match')
    source = pdf_text(bodies['sse_launch_note_20210525'])[0]
    if ('于2021年5月25日开始在上海证券交易所上市交易' not in source
            or '交易代码:513180，申购赎回代码:513181' not in source):
        raise ValueError('Listing identity changed')
    for item, key in zip(audit['fundReports'][-2:], ('interim_2026', 'q3_2026'), strict=True):
        pages = pdf_text(bodies[key])
        if ('跟踪偏离度为'+item['trackingDeviationPct']+'%' not in pages[item['trackingDeviationPage']-1]
                or '基金拆分变动份额-' not in pages[item['splitNoneReportedOnPage']-1]):
            raise ValueError('Periodic report tracking or split evidence changed')
    for day, control in audit['choiceExchangeCoverageControls'].items():
        payload = json.loads(bodies['eastmoney_market_'+day])
        if [row['SECURITY_CODE'] for row in payload['result']['data']] != control['visibleCodes']:
            raise ValueError('Independent suspension source scope changed')
    return len(scoped), len(audit['primaryMarketDocuments']), len(guards)


if __name__ == '__main__':
    rows, notices, guards = verify()
    print(f'ETF 513180: {rows} daily prices, {notices} primary notices, {guards} opening proxy day verified.')

