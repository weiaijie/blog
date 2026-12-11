"""Rebuild the HKD and USD rates from CFETS disclosures already archived."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

REPORT = Path(__file__).resolve().parent
EARLIER = REPORT.parent / '2026-12-11-us-etf-nav-after-close'
CAPTURED = '2026-12-11T20:20:10.564283+08:00'
DAYS = ('2026-12-10', '2026-12-11')


def extract():
    local = REPORT / 'cfets'
    for name, expected in json.loads((local / 'manifest.json').read_bytes()).items():
        if sha256((local / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f'CFETS capture changed: {name}')
    requests = json.loads((local / 'requests.json').read_bytes())
    assert len(requests) == 2 and all(item['status'] == 200 for item in requests)
    current = {}
    for code, filename in (('HKD', 'hkd_two_days.body'), ('USD', 'usd_same_endpoint_control.body')):
        records = json.loads((local / filename).read_bytes())['records']
        assert len(records) == 2 and {row['dealDate'] for row in records} == set(DAYS)
        assert {row['ccyPair'] for row in records} == {f'{code}/CNY'}
        current[code] = {row['dealDate']:row for row in records}

    previous = json.loads((EARLIER / 'observations.json').read_bytes())['cnyPerUsd']
    with ZipFile(EARLIER / 'raw.zip') as source:
        parity_sources = {
            '2026-12-10': ('matched', 'cfets_central_1210', 'e1735cfcd8f405436b5933ddd85bf73753144ea227ed69c9369cc5cb1acdcfae'),
            '2026-12-11': ('initial', 'cfets_central_1211', '465cb25ab5210fea3788a0859e4e93b44603c4621e0f675b0e39239af8d50be8'),
        }
        result = []
        for day, (group, name, expected) in parity_sources.items():
            body = source.read(f'{group}/{name}.body')
            assert sha256(body).hexdigest() == expected
            proof = json.loads(body)['data']['vo']
            assert proof['showDateForCn'] == '2026年12月' + day[-2:] + '日'
            prior = previous[day]
            for currency, title, hours in (('USD', '美元', ('15', '16', '18')), ('HKD', '港元', ('15', '16'))):
                parity = re.search(f'1{title}对人民币(\\d+\\.\\d+)元', proof['price'])[1]
                if currency == 'USD':
                    assert parity == prior['centralParity0915']
                row = current[currency][day]
                if currency == 'HKD':
                    assert row['rateOf18hour'] == '/'
                result.append(dict(day=day, currency=currency, cnyPerUnit=parity,
                                   referenceAt=f'{day}T09:15:00+08:00',
                                   observedAt=prior['referenceAvailableBy'], kind='central_parity'))
                for hour in hours:
                    value = row[f'rateOf{hour}hour']
                    earlier = prior.get(f'reference{hour}00') if currency == 'USD' else None
                    if earlier is not None:
                        assert value == earlier
                    result.append(dict(day=day, currency=currency, cnyPerUnit=value,
                                       referenceAt=f'{day}T{hour}:00:00+08:00', kind='domestic_reference',
                                       observedAt=prior['referenceAvailableBy'] if earlier else CAPTURED))
    return dict(captureCompletedAt=CAPTURED, rates=result)


if __name__ == '__main__':
    sys.stdout.buffer.write((json.dumps(extract(), ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
