"""Reconcile dated Sohu supplemental snapshots with a sealed scheduled close."""
import argparse
from datetime import date
import re

from collect_etf_expansion import ROOT, clock, quote_observation, response_body, successful
from etf_expansion_prices import dated_scope, quotes_for
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import create, read, sha, verify_bundle
from verify_etf_expansion_close import verify_close


QUOTE_NAME = re.compile(r'sohu_([0-9]{6})(?:_[0-9-]+)?')


def snapshot(root, name):
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', name):
        raise ValueError('Expected a snapshot directory name')
    return safe_path(root, 'data/snapshots/' + name)


def reconcile(root, close_receipt, supplements, observed):
    if observed.utcoffset() is None or observed > clock():
        raise ValueError('The quote review cutoff must be an observed timestamp with offset')
    if not supplements or len(set(supplements)) != len(supplements):
        raise ValueError('Use each supplemental quote snapshot once')
    close = snapshot(root, close_receipt)
    summary = verify_close(root, close, require_scheduled=True)
    now = instant(summary['readyAt'])
    if now > observed:
        raise ValueError('Scheduled close was unavailable at the review cutoff')
    day = date.fromisoformat(summary['day'])
    checks = read(close / 'result.json')['checks']
    raw = close / 'primary'
    requests = {row['name']: row for row in read(raw / 'requests.json')}
    refs = {}
    funds = {}
    for code, check in checks.items():
        if check['threeSourceOhlc']:
            continue
        original, sina = (
            quote_observation(raw, requests[f'{provider}_{code}'], provider, code, day)[1]
            for provider in ('official', 'sina')
        )
        if any('conflict' in issue.lower() for issue in check['issues']) or (
                original is not None and sina is not None and original != sina):
            state = 'blocked_conflict'
        else:
            state = 'missing_sohu'
            if original is not None and original == sina:
                refs[code] = original
        funds[code] = dict(state=state, officialVolumeAndAmount=check['volume'], attempts=[])

    seals = {}
    for name in supplements:
        folder = snapshot(root, name)
        verify_bundle(folder)
        seals[name] = sha(folder / 'manifest.json')
        seen = set()
        for row in read(folder / 'requests.json'):
            match = QUOTE_NAME.fullmatch(row['name'])
            if match is None:
                continue
            code = match[1]
            when = instant(row['requested_at_utc'])
            _, through = dated_scope(row, 'sohu', code, '', day)
            if (row['name'] in seen or code not in checks or through != day
                    or not now <= when <= observed):
                raise ValueError('Supplemental quote has a different scope or cutoff')
            seen.add(row['name'])
            body = response_body(folder, row)
            if code not in funds:
                continue
            evidence = dict(requestTime=when.isoformat(), url=row['url'], httpStatus=row['status'],
                            responseSha256=row['sha256'], snapshot=name,
                            includesTargetDay=False, matchesOriginalOfficialAndSina=None)
            funds[code]['attempts'].append(evidence)
            if not successful(row):
                continue
            try:
                quote = quotes_for(row, body, 'sohu', code, '', day).get(day)
            except (ValueError, KeyError, TypeError, IndexError, ArithmeticError) as error:
                evidence['reason'] = str(error)
                continue
            evidence['includesTargetDay'] = quote is not None
            if quote is not None and code in refs:
                evidence['matchesOriginalOfficialAndSina'] = quote == refs[code]
        if not seen:
            raise ValueError('Supplemental snapshot did not contain a Sohu daily quote request')

    for code, bar in refs.items():
        result = funds[code]
        results = {row['matchesOriginalOfficialAndSina'] for row in result['attempts']}
        result['officialAndSinaOhlcCny'] = [str(value) for value in (bar.open, bar.high, bar.low, bar.close)]
        result['state'] = ('blocked_conflict' if False in results else 'matched' if True in results else 'missing_sohu')
    return dict(day=str(day), verifiedAt=observed.isoformat(), closeReceipt=close_receipt, scheduledClose=summary,
                supplementalSeals=seals, funds=funds, researchAdmission=False,
                crossReceiptMatches=sum(row['state'] == 'matched' for row in funds.values()))


if __name__ == '__main__':
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--output', type=Path)
    mode.add_argument('--verify', type=Path)
    parser.add_argument('--close-receipt')
    parser.add_argument('--supplement', action='append')
    args = parser.parse_args()
    if args.verify is not None:
        archived = read(args.verify)
        regenerated = reconcile(args.root, archived['closeReceipt'], list(archived['supplementalSeals']),
                                instant(archived['verifiedAt']))
        if regenerated != archived:
            raise ValueError('ETF supplemental quote report differs from its originals')
        print(f"PASS: {archived['day']}, {archived['crossReceiptMatches']} supplemental matches")
    else:
        if not args.close_receipt or not args.supplement:
            parser.error('--output needs --close-receipt and at least one --supplement')
        create(args.output, reconcile(args.root, args.close_receipt, args.supplement, clock()))
