"""Check the shared Workbench and Agent view against the offline decision audit."""

import argparse
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from etf_research.policy_events import instant
from etf_research.publication import read


REPORT = Path(__file__).resolve().parent
OBSERVATION_API = '/api/v1/research/observation'


def readback(base, day, clock):
    target = OBSERVATION_API + '?' + urlencode(dict(day=day, asOf=clock.isoformat()))
    with urlopen(base.rstrip('/')+target, timeout=45) as response:
        raw = response.read()
    value = json.loads(raw)
    if instant(value['reportedAt']) != clock or value['session']['day'] != day:
        raise ValueError(f'Shared view served a different date or time for {target}')
    return value['session']['decision'], dict(requestTarget=target, responseSha256=sha256(raw).hexdigest())


def verify_shared_api(base, audit):
    results = []
    for row in audit['decisions']:
        day, ready = row['day'], instant(row['archivedAt'])
        decision, evidence = readback(base, day, ready)
        current = decision['latest']
        observed_policy = current['policyCoverage']
        if (decision['status'] != 'eligible_inputs' or current['archiveSha256'] != row['decisionArchive']
                or current['receiptSha256'] != row['decisionReceipt']
                or current['featureGaps'] != row['featureGaps']
                or current['availableVariants'] != row['availableVariants']
                or observed_policy['eventCount'] != row['policy']['eventCount']):
            raise ValueError(f'Shared decision coverage differs from the public evidence on {day}')
        if row['policy']['eventCount'] is None and (
                observed_policy['coveredIntervals'], observed_policy['expectedIntervals']) != (
                row['policy']['coveredIntervals'], row['policy']['expectedIntervals']):
            raise ValueError(f'Shared policy gap coverage differs from original evidence on {day}')
        results.append(dict(day=day, ready=evidence, archiveSha256=current['archiveSha256'],
                            featureGaps=current['featureGaps'], policyEventCount=observed_policy['eventCount']))
        if day not in ('2026-12-04','2026-12-09'):
            continue
        before, evidence = readback(base, day, ready-timedelta(microseconds=1))
        if any(item.get('archiveSha256') == row['decisionArchive'] for item in before['attempts']):
            raise ValueError(f'Shared view exposed the sealed decision early on {day}')
        results[-1]['beforeReady'] = dict(evidence, status=before['status'])
    return dict(schemaVersion=1, checkedDecisions=len(results), boundaryChecks=2, decisions=results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True)
    options = parser.parse_args()
    print(json.dumps(verify_shared_api(options.base, read(REPORT/'verification.json')),
                     ensure_ascii=False, indent=2, allow_nan=False))
