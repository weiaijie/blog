"""Reconcile the two US ETFs' precise-date public NAV responses."""
import argparse
from json import loads
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from etf_research.policy_events import instant
from etf_research.publication import create, read, sha, verify_bundle

REPORT = Path(__file__).resolve().parent
SOURCE = REPORT / 'regulatory-sources'
PRIOR = REPORT.parent / '2026-12-11-us-etf-nav-evening' / 'capture02'
SOURCE_SEAL = '1853312e534cc267075d3c60896ab9a5780af6d50b907083790eaead699d84ff'
CODES = ('513500', '513100')
DAYS = ('2026-12-10', '2026-12-11')
PUBLIC_CLOCK_FIELDS = ('reportSendDate', 'uploadDate', 'uploadDatetime', 'importDatetime', 'propertyTime')


def verify(now):
    if sha(SOURCE / 'manifest.json') != SOURCE_SEAL:
        raise ValueError('The new precise-date NAV snapshot differs')
    verify_bundle(SOURCE)
    receipts = {row['name']: row for row in read(SOURCE / 'requests.json')}
    expected = {(code, day): f'csrc_nav_{code}_{day[-2:]}_{day[-2:]}' for code in CODES for day in DAYS}
    if set(receipts) != {*expected.values(), 'bosera_fund_nav'}:
        raise ValueError('Unexpected official query scope')
    payloads = {}
    for name, item in receipts.items():
        path = SOURCE / (name + '.body')
        started = instant(item['requested_at_utc'])
        received = instant(item['receivedAtUtc'])
        if (item['status'] != 200 or item['curl_exit'] != 0 or item['final_url'] != item['url']
                or not item['certificate_verification_enabled'] or path.stat().st_size != item['bytes']
                or sha(path) != item['sha256'] or not started <= received <= now):
            raise ValueError('Invalid official NAV response receipt: ' + name)
        payloads[name] = read(path)

    result = {}
    for (code, day), name in expected.items():
        url = urlsplit(receipts[name]['url'])
        if (url.scheme, url.hostname, url.path) != (
                'https', 'eid.csrc.gov.cn', '/fund/disclose/getPublicFundJZInfoMore.do'):
            raise ValueError('Unexpected NAV disclosure authority')
        query = {item['name']: item['value'] for item in loads(parse_qs(url.query)['aoData'][0])}
        if (query['fundCode'], query['startDate'], query['endDate']) != (code, day, day):
            raise ValueError('The official request did not target the exact valuation date and fund')
        payload = payloads[name]
        rows = payload['aaData']
        required_count = int(day == DAYS[0])
        if payload['iTotalRecords'] != required_count or len(rows) != required_count:
            raise ValueError('Unexpected number of official NAV rows')
        if rows:
            row = rows[0]
            if ((row['code'], row['valuationDate']) != (code, day)
                    or any(row.get(field) for field in PUBLIC_CLOCK_FIELDS)
                    or row['uploadInfoDetail']['createTime'] is not None):
                raise ValueError('Unexpected official NAV identity or public timestamp')
            result[code] = dict(valueCny=row['shareNetValue'], observedAt=receipts[name]['receivedAtUtc'],
                                sourceSha256=receipts[name]['sha256'])

    verify_bundle(PRIOR)
    name = expected['513500', DAYS[0]]
    prev = next(row for row in read(PRIOR / 'requests.json') if row['name'] == name)
    earlier = read(PRIOR / (name + '.body'))
    new_source = receipts[name]
    if (prev['url'] != new_source['url'] or prev['httpStatus'] != 200 or prev['exitCode'] != 0
            or earlier['iTotalRecords'] or earlier['aaData']
            or instant(prev['receivedAtUtc']) >= instant(new_source['receivedAtUtc'])):
        raise ValueError('Prior precise-date empty receipt did not match')
    manager = {day: value for row in payloads['bosera_fund_nav']['data']['resultList'] for day, value in row.items()}
    manager_url = urlsplit(receipts['bosera_fund_nav']['url'])
    manager_query = parse_qs(manager_url.query)
    if ((manager_url.scheme, manager_url.hostname, manager_url.path) !=
            ('https', 'www.bosera.com', '/fund/fundNetValue.json')
            or manager_query['fundCode'] != ['513500'] or manager_query['netValueType'] != ['NETVALUEPER']
            or manager.get('20261210') != result['513500']['valueCny'] or '20261211' in manager):
        raise ValueError('Fund manager NAV did not match the regulator')
    return dict(valuationDay=DAYS[0], availableBy=now.isoformat(), funds=result,
                unreportedValuationDay=DAYS[1], unreportedFunds=list(CODES),
                boseraCheckedAt=receipts['bosera_fund_nav']['receivedAtUtc'],
                csrc513500PreviousEmptyAt=prev['receivedAtUtc'], firstPublicAt=None,
                sourceManifestSha256=SOURCE_SEAL)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ready-at', help='Actual verification cutoff used to seal the evidence')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if bool(args.ready_at) != bool(args.output):
        parser.error('--ready-at and --output must be used together')
    if args.output:
        create(args.output, verify(instant(args.ready_at)))
    else:
        recorded = read(REPORT / 'regulatory-nav.json')
        if verify(instant(recorded['availableBy'])) != recorded:
            raise ValueError('The published NAV evidence does not reproduce')
        print('Verified the five official receipts and the previous empty response')
