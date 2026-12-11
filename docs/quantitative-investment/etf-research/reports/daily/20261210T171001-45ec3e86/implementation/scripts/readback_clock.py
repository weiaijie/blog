"""Timestamp a completed GitHub read-back using an optional synchronized host."""

from datetime import datetime, timezone
import re
from subprocess import SubprocessError, check_output
from time import monotonic_ns

from etf_research.policy_events import instant


SSH_HOST = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.@-]*')
UTC_SAMPLE = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}\+00:00')
REMOTE_READ = "timeout 4s timedatectl show --property=NTPSynchronized --value && date -u '+%Y-%m-%dT%H:%M:%S.%6N%:z'"


def readback_time(clock_host=None):
    if clock_host is None:
        return dict(verifiedAt=datetime.now(timezone.utc).isoformat())
    if not SSH_HOST.fullmatch(clock_host):
        raise ValueError('Expected an SSH alias for the read-back clock')
    started = datetime.now(timezone.utc)
    tick = monotonic_ns()
    try:
        raw = check_output(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','--',clock_host,REMOTE_READ],
                           text=True,timeout=12)
    except (OSError,SubprocessError) as exc:
        raise ValueError('Unable to read the synchronized SSH clock after GitHub verification') from exc
    elapsed = (monotonic_ns()-tick)//1_000_000
    finished = datetime.now(timezone.utc)
    rows = raw.splitlines()
    if len(rows)!=2 or rows[0]!='yes' or not UTC_SAMPLE.fullmatch(rows[1]):
        raise ValueError('The SSH clock did not provide an NTP-synchronized UTC sample')
    proof = dict(verifiedAt=rows[1],verificationClock=dict(source='ssh_ntp',ntpSynchronized=True,
                         sampledAt=rows[1],requestStartedAt=started.isoformat(),
                         responseReceivedAt=finished.isoformat(),roundTripMs=elapsed))
    check_readback_clock(proof)
    return proof


def check_readback_clock(proof):
    if 'verificationClock' not in proof:
        return
    sample = proof['verificationClock']
    if (sample['source']!='ssh_ntp' or sample['ntpSynchronized'] is not True
            or not UTC_SAMPLE.fullmatch(sample['sampledAt']) or sample['sampledAt']!=proof['verifiedAt']
            or type(sample['roundTripMs']) is not int or sample['roundTripMs']<0):
        raise ValueError('GitHub read-back clock evidence does not match its timestamp')
    for key in ('sampledAt','requestStartedAt','responseReceivedAt'):
        instant(sample[key])
