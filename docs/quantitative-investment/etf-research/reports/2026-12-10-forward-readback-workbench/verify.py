"""Cross-check online account publication status and the historical evidence boundary."""

import argparse
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from forward_milestones import publication_report
from forward_public_readback import public_summary
from etf_research.policy_events import instant


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
TARGET = '/api/v1/research/forward-milestones'
FIRST = instant('2026-12-10T00:26:02.168744+08:00')
LATER = instant('2026-12-10T00:26:31.332241+08:00')
DAY = instant('2026-12-09T17:10:15.281450+08:00')
EPSILON = timedelta(microseconds=1)


def fetch(base,target):
    try:
        with urlopen(base.rstrip('/')+target,timeout=45) as response:
            return response.status, response.read()
    except HTTPError as response:
        return response.code, response.read()


def verify(base):
    checks = []
    for name, clock in (('beforeLocalPublish',DAY-EPSILON), ('atLocalPublish',DAY),
                        ('beforeGitHubReadback',FIRST-EPSILON), ('atGitHubReadback',FIRST),
                        ('afterGitHubReadback',FIRST+EPSILON), ('afterOldBackfill',LATER+EPSILON)):
        target = TARGET+'?'+urlencode(dict(asOf=clock.isoformat()))
        code,body = fetch(base,target)
        expected = publication_report(PROJECT,clock)
        github = public_summary(PROJECT,clock)
        if code!=200 or not expected or json.loads(body) != dict(expected,githubReadback=github):
            raise ValueError('Shared API and original account evidence differ at '+name)
        checks.append(dict(case=name, target=target, responseSha256=sha256(body).hexdigest(),
                           ubuntuValuationThrough=expected['asOf'], github=github))
    code,body = fetch(base,TARGET)
    latest = json.loads(body)
    if code!=200 or latest['asOf']!='2026-12-09' or latest['githubReadback']!=checks[-1]['github']:
        raise ValueError('Default dashboard and historical GitHub evidence disagree')
    have_no_account = TARGET+'?'+urlencode(dict(asOf='2026-11-09T17:10:08.583371+08:00'))
    code,body = fetch(base,have_no_account)
    if code!=404 or 'githubReadback' in json.loads(body):
        raise ValueError('An early query incorrectly acquired a local account state')
    return dict(schemaVersion=1, checks=checks, defaultUbuntuThrough=latest['asOf'],
                defaultGitHub=latest['githubReadback'], earliestMissingQueryStatus=code)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.base),ensure_ascii=False,indent=2,allow_nan=False))
