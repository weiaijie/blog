"""Inspect same-date numeric source versions in the verified observation ledger."""
from collections import defaultdict
from decimal import Decimal

from market_state_pilot import amount, result
from observation_archive import open_attempt
from observation_status import archive_index
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import read

FINANCING_FIELDS = (
    ('financingBalanceCny','rzye'),
    ('financingBuyCny','rzmre'),
    ('financingRepaymentCny','rzche'),
)


def requests_for(root, folder):
    return {row['name']: dict(receivedAt=row['receivedAt'], responseSha256=row['sha256'],
                             responsePath=(folder/(row['name']+'.body')).relative_to(root).as_posix())
            for row in read(folder/'requests.json')}


def captured_values(root, receipt, record, attempt):
    source = attempt['policyFolder']
    funds = requests_for(root,source)
    run = read(source/'run.json')
    reference = dict(targetDay=receipt['session'], archiveSha256=receipt['archive'],
                     archivedAt=receipt['archiveVerifiedAt'], attempt=receipt['attempt'],
                     phase=receipt['phase'], forwardEligible=receipt['forwardEligible'])
    for row in attempt['policyEtf']['etf']:
        symbol = row['symbol']
        for day, effective, shares, nav in (
            (row['previousDate'],row['date'],row['previousShares'],row['previousUnitNav']),
            (row['date'],run['followingDate'],row['totalShares'],row['unitNav']),
        ):
            nav_name = 'nav_510300' if symbol=='510300' else (
                'nav_511010_'+effective.replace('-','') if effective else None)
            for series, value, request in (
                ('clearedShares',shares,'shares_'+day.replace('-','')),
                ('unitNavCny',nav,nav_name),
            ):
                if value is not None:
                    yield (day,series,symbol), dict(value=value,**reference,**funds[request])

    source = safe_path(root,record['coverage']['evidence']['sse']['path'])
    market = requests_for(root,source)
    value = attempt['sse']['turnoverCny']
    if value is not None:
        day = receipt['session']
        yield (day,'stockTurnoverCny','SSE'), dict(value=value,**reference,**market['market_'+day.replace('-','')])
    if attempt['sse']['margin'] is not None:
        rows = result(source,'margin','RZRQ_HZ_INFO')['result']
        for row in rows:
            stamp = row['opDate']
            day = f'{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}'
            for series, field in FINANCING_FIELDS:
                yield (day,series,'SSE'), dict(value=str(amount(row,field)),**reference,**market['margin'])


def version_series(samples):
    grouped = defaultdict(list)
    for key, proof in samples:
        grouped[key].append(proof)
    series = []
    for (day, field, symbol), observations in sorted(grouped.items()):
        ordered = sorted(observations,key=lambda row:(instant(row['archivedAt']),
                                                      instant(row['receivedAt']), row['attempt']))
        versions = []
        before = None
        for row in ordered:
            value = Decimal(row['value'])
            if before is None:
                state = 'first_verified_value'
            elif value != Decimal(before['value']):
                state = 'value_changed'
            elif row['responseSha256'] != before['responseSha256']:
                state = 'same_value_different_response'
            else:
                state = 'same_response'
            versions.append(dict(row,state=state))
            before = row
        series.append(dict(valuationDay=day, field=field, symbol=symbol,
                           valueChanges=sum(row['state']=='value_changed' for row in versions),
                           observations=versions))
    return series


def audit_source_versions(destination, observed):
    root, store = destination/'ledger', destination/'pack/archive'
    config = read(root/'config/research_observation.json')
    entries, issues = archive_index(root,store,config,observed)
    samples = []
    verified, without_data = 0, 0
    for records in entries.values():
        for receipt,record in records:
            if record['coverage'] is None:
                without_data += 1
                continue
            folder = safe_path(root,receipt['attempt'])
            attempt = open_attempt(root,store,folder,config)
            samples.extend(captured_values(root,receipt,record,attempt))
            verified += 1
    series = version_series(samples)
    return dict(asOf=observed.isoformat(), verifiedCaptureAttempts=verified,
                attemptsWithoutCoverage=without_data, archiveIssues=issues,
                changedSeries=sum(row['valueChanges']>0 for row in series),
                valueChanges=sum(row['valueChanges'] for row in series), series=series)
