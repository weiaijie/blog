"""Compare the day-level Agent response with an independently restored public ledger."""

import argparse
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from observation_sample_ledger import sample_ledger
from etf_research.policy_events import instant
from etf_research.publication import read


PROJECT = Path(__file__).resolve().parents[2]
ENDPOINT = '/api/v1/research/observation/sample-ledger'
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'
NOVEMBER_ORIGIN = instant('2026-11-28T08:25:04.935958+08:00')
FOURTH_LABEL_READY = instant('2026-12-09T20:15:04.639284+08:00')


def fetch(base, target, expected_http=200):
    try:
        with urlopen(base.rstrip('/')+target, timeout=45) as response:
            status, contents = response.status, response.read()
    except HTTPError as response:
        status, contents = response.code, response.read()
    if status != expected_http:
        raise ValueError(f'Sample ledger returned HTTP {status} for {target}')
    return json.loads(contents), sha256(contents).hexdigest()


def summary(payload, target, body_hash):
    row = payload['rows'][0] if payload['rows'] else {}
    return dict(requestTarget=target,responseSha256=body_hash,status=payload['status'],
                day=payload['requestedDay'],state=row.get('phase'),collectionStatus=row.get('collection',{}).get('status'),
                anchorDay=row.get('anchorDay'),decisionStatus=row.get('decision',{}).get('status'),
                decisionEvidenceCutoff=row.get('inputClock',{}).get('evidenceCutoff'),
                labelStatus=row.get('label',{}).get('status'),labelReadyAt=row.get('label',{}).get('readyAt'),
                forecastStatus=row.get('forecast',{}).get('status'))


def verify(base):
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), MANIFEST)
    validations = []
    with TemporaryDirectory(prefix='etf-day-ledger-') as directory:
        destination = Path(directory)/'restored'
        chain = audit(PROJECT, catalog, destination=destination)
        root, store = destination/'ledger', destination/'pack/archive'
        cutoff = instant(chain['publishedThrough'])
        before_label = FOURTH_LABEL_READY-timedelta(microseconds=1)
        before_origin = NOVEMBER_ORIGIN-timedelta(microseconds=1)
        for entry, observed in (
                ('2026-12-09',cutoff), ('2026-12-03',before_label), ('2026-12-03',FOURTH_LABEL_READY),
                ('2026-12-05',cutoff), ('2026-11-27',cutoff), ('2026-11-26',cutoff),
                ('2026-11-28',before_origin), ('2026-11-28',NOVEMBER_ORIGIN)):
            target = ENDPOINT+'?'+urlencode(dict(day=entry,asOf=observed.isoformat()))
            restored = sample_ledger(root, store, observed, selected_day=date.fromisoformat(entry))
            actual, digest = fetch(base, target)
            if restored != actual:
                differing = [key for key in set(restored)|set(actual) if restored.get(key)!=actual.get(key)]
                raise ValueError(f'Shared response differs from the public restoration at {entry}: {differing}')
            validations.append(summary(actual, target, digest))
    rejected = []
    future = (datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
    for suffix in ('', '?day=20261209', '?day=2026-12-10&asOf=2026-12-09T22%3A20%3A00%2B08%3A00',
                   '?day=2026-12-09&day=2026-12-09', '?'+urlencode(dict(day='2026-12-09',asOf=future))):
        _, digest = fetch(base, ENDPOINT+suffix, expected_http=400)
        rejected.append(dict(requestTarget=ENDPOINT+suffix,status=400,responseSha256=digest))
    return dict(schemaVersion=1,publishedThrough=chain['publishedThrough'],publishedManifestSha256=MANIFEST,
                validated=validations,rejected=rejected)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True)
    options = parser.parse_args()
    print(json.dumps(verify(options.base),ensure_ascii=False,indent=2,allow_nan=False))
