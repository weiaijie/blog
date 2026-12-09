"""Replay the official-source preflight before the December 9 scheduled collection."""

from decimal import Decimal
import json
from pathlib import Path

from collect_policy_etf_day import usable, verify as verify_funds
from collect_sse_research_day import verify as verify_market
from probe_exchange_etf_pcf import analyze
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle


REPORT = Path(__file__).resolve().parent
SNAPSHOTS = REPORT.parents[1] / 'data/snapshots'
DAY = '2026-12-09'
MARKET = SNAPSHOTS / '20261209T103736Z-ff6d826f-sse-research-day'
FUNDS = SNAPSHOTS / '20261209T103736Z-95db23a5-policy-etf-day'
PCF = {'510300': SNAPSHOTS / '20261209T103736Z-ca58c3a1-pcf',
       '511010': SNAPSHOTS / '20261209T103736Z-16c7b1df-pcf'}
XLS = SNAPSHOTS / '20261209T103815Z-sse-margin-dec09-pre-evening'
XLS_URL = 'https://www.sse.com.cn/market/dealingdata/overview/margin/a/rzrqjygk20261209.xls'


def bodies(folder, names):
    records = {row['name']: row for row in read(folder/'requests.json')}
    return {name: {key: records[name][key] for key in ('status', 'receivedAt', 'sha256')} for name in names}


def verify_pcf(folder):
    verify_bundle(folder)
    result = read(folder/'result.json')
    if analyze(folder, instant(result['checkedAt'])) != result:
        raise ValueError('Saved creation/redemption list does not replay')
    return result


def verify_workbook():
    verify_bundle(XLS)
    name = 'margin_overview_20261209'
    row, = read(XLS/'requests.json')
    run = read(XLS/'run.json')
    if (run['day'] != DAY or run['forwardEligible'] is not False or row['name'] != name
            or row['url'] != XLS_URL or row['final_url'] != XLS_URL or row['status'] != 404
            or row['curl_exit'] != 0 or row['certificate_verification_enabled'] is not True
            or row['metrics']['ssl_verify_result'] != 0 or row['sha256'] != sha(XLS/(name+'.body'))
            or not instant(run['startedAt']) <= instant(row['requested_at_utc']) <= instant(row['receivedAt'])):
        raise ValueError('Expected the original failed official workbook response')
    return bodies(XLS, (name,))[name]


def reproduce():
    market, funds = verify_market(MARKET), verify_funds(FUNDS)
    pcf = {code: verify_pcf(folder) for code,folder in PCF.items()}
    xls = verify_workbook()
    observed = read(REPORT/'workbench.json')
    cutoff = instant(observed['reportedAt'])
    poll = instant(observed['collectionWindow']['firstPollAt'])
    if (observed['day'] != DAY or observed['status'] != 'missing' or observed['archivedAttempts'] != 0
            or observed['collectionWindow']['state'] != 'awaiting_first_poll' or cutoff >= poll):
        raise ValueError('Shared coverage did not confirm the preflight before the first registered poll')
    if (market['date'] != DAY or funds['date'] != DAY or funds['runKind'] != 'validation'
            or max(instant(value) for value in (market['checkedAt'], funds['checkedAt'],
                   xls['receivedAt'], *(item['checkedAt'] for item in pcf.values()))) > cutoff):
        raise ValueError('A diagnostic source falls outside the shared readback cutoff')

    tag = DAY.replace('-', '')
    market_raw = read(MARKET/'margin.body')
    margin_detail = read(MARKET/f'detail_{tag}_1.body')
    shares = read(FUNDS/f'shares_{tag}.body')
    nav = read(FUNDS/'nav_510300.body')
    margin_days = [row['opDate'] for row in market_raw['result']]
    nav_days = [row['date'] for row in nav['dataList']]
    if (market['status'] != 'partial_capture' or market['margin'] is not None or tag in margin_days
            or margin_detail['pageHelp']['total'] != 0 or margin_detail['result']
            or shares['pageHelp']['total'] != 0 or shares['result'] or DAY in nav_days):
        raise ValueError('Dated disclosure gaps differ from the saved observations')

    prior = read(REPORT.parent/'2026-12-09-policy-clock-audit/verification.json')
    reviewed = {item['article']['url']:item['exactArchivedReview']['sourceSha256']
                for item in prior['registeredBodies']}
    articles = {item['url']:item['sha256'] for item in funds['policy']['candidates']}
    if funds['policy']['status'] != 'archived' or articles != reviewed:
        raise ValueError('Evening candidates differ from the verified official article bytes')
    original_turnover = SNAPSHOTS/'20261209T095715Z-breadth-turnover-crosscheck'/f'market_{tag}.body'
    if sha(MARKET/f'market_{tag}.body') != sha(original_turnover):
        raise ValueError('Official turnover bytes changed from the earlier capture')

    for item in funds['etf']:
        code = item['symbol']
        matching = pcf[code]
        previous = matching['exchange']
        if (item['status'] != 'unknown' or item['featureReadyAt'] is not None or matching['valuationOn'] != DAY
                or previous['state'] != 'different_dates' or previous['valuationOn'] != market['previousDate']
                or previous['effectiveOn'] != DAY or Decimal(previous['navCny']) != Decimal(item['previousUnitNav'])):
            raise ValueError('Old creation/redemption list must not supply the same-day unit value')
    registered = (f'shares_{tag}', 'nav_510300', 'nav_511010_20261210')
    response_by_name = {row['name']:row for row in read(FUNDS/'requests.json')}
    if (any(not usable(response_by_name[name]) for name in registered[:2])
            or response_by_name[registered[2]]['status'] != 404):
        raise ValueError('Fund source receipts differ from the original report')

    snapshots = (MARKET, FUNDS, *PCF.values(), XLS)
    return dict(schemaVersion=1, day=DAY, forwardEligible=False, workbench=observed,
                manifests={folder.name:sha(folder/'manifest.json') for folder in snapshots},
                market=market, marketReceipts=bodies(MARKET, ('margin', f'market_{tag}', f'detail_{tag}_1')),
                marginSummaryDates=margin_days, marginDetailRows=margin_detail['pageHelp']['total'],
                marginWorkbookReceipt=xls, etf=funds['etf'], sharesRows=shares['pageHelp']['total'],
                huataiNavDates=nav_days, fundReceipts=bodies(FUNDS, registered), pcf=pcf,
                policyCandidateCount=len(articles), exactReviewedArticleBytes=len(reviewed))


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, allow_nan=False, indent=2))
