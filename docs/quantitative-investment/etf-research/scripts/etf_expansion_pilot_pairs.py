"""Release and serve the isolated December 11 ETF pilot research."""

from datetime import date
import json
from pathlib import Path
import re

from etf_research.evidence_archive import safe_path
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha


THROUGH = date(2026, 12, 11)
PREVIOUS = '2026-12-10'
FOLDER = 'reports/2026-12-12-pilot-dec11-pairs'
NOTICES = 'reports/2026-12-12-pilot-post-register-notices/raw'
REPLAYS = 'reports/2026-12-12-pilot-pairs-workbench/replays'
OLD = 'reports/2026-12-11-expansion-first-pairs'
CONFIG = 'config/etf_expansion_comparisons.json'
REGISTRY = 'config/etf_expansion_pilot_pair_releases.json'
MANIFEST = f'{FOLDER}/release-manifest.json'
READBACK = f'{FOLDER}/public-readback.json'
RESULTS = f'{FOLDER}/results.json'
VERIFICATION = f'{FOLDER}/verification.json'
NOTICE_RESULT = f'{NOTICES}/candidates/result.json'
NOTICE_CONTROL = f'{NOTICES}/positive/control.json'
REPLAY_INDEX = f'{REPLAYS}/index.json'
WINDOW_ENDPOINT = '/api/v1/research/etf-expansion/pilot-pair-window'
LEGACY_ENDPOINT = '/api/v1/research/etf-expansion/worst-window'
SCOPE = 'isolated_historical_research'
CANDIDATES = {'csi_500': '510500', 'csi_1000': '512100', 'sse_dividend': '510880', 'short_government': '511160'}
KINDS = ('latest', 'worst')
YEARS = ('1', '2')
DIGEST = re.compile(r'[0-9a-f]{64}')
COMMIT = re.compile(r'[0-9a-f]{40}')

# The original report and independent physical evidence are immutable.
FIXED_SHA = {
    RESULTS: '3174f47f178492a4d0f23f7fda0930a22385c8303d3e9a3a9a04a37c5d234810',
    VERIFICATION: '09b7b05190f48854ee5819bb60e9c6c3b02feef849824d9cc123a5ff4a156f19',
    f'{FOLDER}/reproduce.py': 'eb206abaaa6c8f0052f2853069d7ebb4612baef8c12b8e6120fdf53264fcab19',
    REPLAY_INDEX: '406daa3c56ee23c6b92cb96ea31ef183615d0c7060c840fd7ad0fc5894bd8caa',
    'reports/2026-12-12-pilot-pairs-workbench/reproduce_windows.py':
        'd7acc55e668500f88deb5fba14e6b8581a5f4eafc48128f1fbd922c0f5dac3f9',
    CONFIG: 'b94db215076abb0f7c6b797d80a6f66e5733eb7d8a9c24b9719ef7ca50280656',
    f'{OLD}/manifest.json': 'abfb9a2272936129c148f94dd857c8fb52f8e747e7780ad6fcbbe5add9fbe507',
    f'{NOTICES}/candidates/manifest.json': '0d56d550c84c99d8787d2520ea8f898a631d935315bd47fa575624526a284afb',
    f'{NOTICES}/positive/manifest.json': '916778c7c63bf266f13d23fbce973f4a646de79a06465c37d0c01d4c4a3676ce',
}


def require(good, reason):
    if not good:
        raise ValueError(reason)


def digest_value(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def fixed_file(root, name, digest):
    path = safe_path(root, name)
    require(digest_value(digest) and sha(path) == digest, 'Pilot pair file differs: ' + name)
    return path


def raw_notice_files(root, files, group):
    prefix = f'{NOTICES}/{group}'
    members = read(fixed_file(root, f'{prefix}/manifest.json', FIXED_SHA[f'{prefix}/manifest.json']))
    for name, digest in members.items():
        relative = f'{prefix}/{name}'
        fixed_file(root, relative, digest)
        files[relative] = digest


def research_evidence(root):
    files = dict(FIXED_SHA)
    for name, digest in files.items():
        fixed_file(root, name, digest)
    for group in ('candidates', 'positive'):
        raw_notice_files(root, files, group)
    result = read(safe_path(root, RESULTS))
    proof = read(safe_path(root, VERIFICATION))
    notices = read(safe_path(root, NOTICE_RESULT))
    control = read(safe_path(root, NOTICE_CONTROL))
    inputs, verified, reviewed = map(instant, (result['observedAt'], proof['verificationFinishedAt'],
                                               control['completedAt']))
    require(result['scope'] == proof['scope'] == SCOPE and result['through'] == str(THROUGH)
            and result['oldThrough'] == PREVIOUS and proof['inputsAsOf'] == result['observedAt']
            and proof['resultsSha256'] == FIXED_SHA[RESULTS]
            and proof['reproduceSha256'] == FIXED_SHA[f'{FOLDER}/reproduce.py']
            and proof['byteIdentical'] is True and proof['exitCode'] == 0
            and inputs < instant(proof['verificationStartedAt']) < verified
            and not result['blocked'] and result['publishedVersionChanged'] is False
            and result['forwardAccountsChanged'] is False and result['actualExecutionVerified'] is False,
            'Pilot paired calculations do not identify the exact isolated report')
    require(notices['marketDay'] == result['through']
            and notices['sourceRegistration']['manifestSha256'] == result['sourceSha256']['scheduledRegistration']
            and notices['sourceRegistration']['readyAt'] == result['scheduledPair']['register']
            and notices['priorCloseManifestSha256'] == result['sourceSha256']['scheduledClose']
            and instant(notices['sourceRegistration']['readyAt']) <= inputs
            < instant(notices['startedAt']) <= instant(notices['checkedAt'])
            <= instant(control['requestedAt']) <= reviewed
            and notices['researchAdmission'] is False and notices['v9Changed'] is False
            and set(notices['catalogs']) == {'dec11', 'publication_window'}
            and all(set(rows) == set(CANDIDATES.values()) and all(
                row['state'] == 'verified' and row['httpStatus'] == 200 and not row['rows']
                for row in rows.values()) for rows in notices['catalogs'].values())
            and not notices['documents'] and control['code'] == '513500'
            and control['priorMatchesExactly'] is True and len(control['rows']) == 2,
            'Pilot post-registration announcement evidence is inconsistent')
    require({pair['name'] for pair in result['pairs']} == CANDIDATES.keys()
            and len(result['pairs']) == len(CANDIDATES)
            and set(result['candidateEvidence']) == set(CANDIDATES.values()),
            'Pilot study does not contain the four approved candidate scopes')
    config = read(safe_path(root, CONFIG))
    settings = dict(capitalCny=config['capitalCny'], feeScenario=config['feeScenario'],
                    rebalance=config['rebalance'], annualTarget=config['targetAnnualizedReturn'])
    return result, files, verified, reviewed, settings


def windows_index(root, result, files):
    index = read(safe_path(root, REPLAY_INDEX))
    require(index['schemaVersion'] == 1 and index['through'] == str(THROUGH)
            and index['sourceResultsSha256'] == FIXED_SHA[RESULTS]
            and index['windows'].keys() == CANDIDATES.keys(), 'Invalid pilot replay index')
    legacy = read(safe_path(root, f'{OLD}/manifest.json'))
    for pair in result['pairs']:
        case = pair['name']
        periods = index['windows'][case]
        require(set(periods) == set(YEARS), 'Unknown pilot replay horizons')
        for years, pair_window in periods.items():
            record = pair['sides']['candidate'][years]
            if record['after']['count'] == 0:
                require(pair_window is None, 'An immature pilot period cannot have a replay')
                continue
            require(set(pair_window) == set(KINDS) and len(record['newWindows']) == 1,
                    'Missing pilot replays or multiple new maturities')
            latest = record['newWindows'][0]['outcome']
            worst = record['after']['worstWindow']
            for kind, outcome in (('latest', latest), ('worst', worst)):
                row = pair_window[kind]
                filename = f'{case}-{years}.json'
                expected = f'{REPLAYS}/{filename}' if kind == 'latest' else f'{OLD}/worst/{filename}'
                require(row['path'] == expected and row['start'] == outcome['start']
                        and row['end'] == outcome['end'] and digest_value(row['sha256']),
                        'Pilot replay does not match its published window')
                if kind == 'worst':
                    require(row['sha256'] == legacy[f'worst/{filename}'],
                            'Pilot minimum P&L replay differs from the legacy archive')
                files[expected] = row['sha256']
    return index['windows']


def prepare_manifest(root):
    result, files, verified, reviewed, _ = research_evidence(root)
    windows_index(root, result, files)
    for name, digest in files.items():
        fixed_file(root, name, digest)
    return dict(schemaVersion=1, scope=SCOPE, through=str(THROUGH), inputsAsOf=result['observedAt'],
                resultsVerifiedAt=verified.isoformat(), noticeReviewedAt=reviewed.isoformat(),
                files=dict(sorted(files.items())))


def release_entry(root, day, observed):
    path = safe_path(root, REGISTRY)
    if not path.exists():
        return None
    registry = read(path)
    require(registry['schemaVersion'] == 1
            and isinstance(registry['releases'], list) and len(registry['releases']) <= 1,
            'Unknown pilot-pair release registry scope')
    if not registry['releases']:
        return None
    entry, = registry['releases']
    require(entry['through'] == str(THROUGH)
            and entry['manifestPath'] == MANIFEST and entry['publicReadbackPath'] == READBACK
            and digest_value(entry['manifestSha256']) and digest_value(entry['publicReadbackSha256']),
            'Invalid pilot-pair release registration')
    clock = instant(entry['publishedAt'])
    if day < clock.astimezone(TZ).date() or observed < clock:
        return None
    return entry


def published_study(root, entry):
    manifest = read(fixed_file(root, MANIFEST, entry['manifestSha256']))
    result, files, verified, reviewed, settings = research_evidence(root)
    windows = windows_index(root, result, files)
    require(manifest == dict(schemaVersion=1, scope=SCOPE, through=str(THROUGH),
                            inputsAsOf=result['observedAt'], resultsVerifiedAt=verified.isoformat(),
                            noticeReviewedAt=reviewed.isoformat(), files=files),
            'Published pilot pair manifest does not bind this study')
    readback = read(fixed_file(root, READBACK, entry['publicReadbackSha256']))
    published = instant(readback['observedAt'])
    require(readback['schemaVersion'] == 1 and readback['repository'] == 'weiaijie/blog'
            and readback['branch'] == 'redesign-pc' and isinstance(readback['commit'], str)
            and COMMIT.fullmatch(readback['commit']) is not None
            and published == instant(entry['publishedAt']) and max(verified, reviewed) <= published
            and readback['files'] == {**files, MANIFEST: entry['manifestSha256']},
            'Pilot pair publication is not bound to the exact public Git readback')
    return result, windows, settings, reviewed


def pilot_pair_report(root, day, observed, window=None):
    clock = dict(asOf=day.isoformat(), observedAt=observed.isoformat())
    entry = release_entry(root, day, observed)
    if entry is None:
        return dict(status='not_yet_available', through=str(THROUGH), publishedAt=None, **clock)
    result, windows, settings, reviewed = published_study(root, entry)
    metadata = dict(**clock, inputsAsOf=result['observedAt'], noticeReviewedAt=reviewed.isoformat(),
                    publishedAt=entry['publishedAt'], through=str(THROUGH))
    if window is not None:
        case, years, kind = window
        item = windows[case][years]
        if item is None:
            return dict(status='insufficient_mature_windows', comparison=case, duration=int(years),
                        kind=kind, **metadata)
        link = item[kind]
        replay = read(fixed_file(root, link['path'], link['sha256']))
        require(replay.get('comparison') == case and replay.get('duration') == int(years)
                and replay.get('start') == link['start'] and replay.get('end') == link['end'],
                'Pilot pair detail has a different window identity')
        return dict(replay, status='verified', kind=kind, **metadata)
    legacy = {
        case: {years: dict(through=PREVIOUS, endpoint=f'{LEGACY_ENDPOINT}?case={case}&years={years}&version=initial')
               for years in YEARS if periods[years] is not None}
        for case, periods in windows.items()
    }
    return dict(result, status='verified', settings=settings, legacyWorst=legacy,
                windowEndpoint=WINDOW_ENDPOINT, reportPath=RESULTS, verificationPath=VERIFICATION,
                noticeEvidencePath=NOTICE_RESULT, releaseManifestSha256=entry['manifestSha256'], **metadata)


if __name__ == '__main__':
    import argparse
    from etf_research.publication import create

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--manifest-output', type=Path, required=True)
    options = parser.parse_args()
    manifest = prepare_manifest(options.root)
    create(options.manifest_output, manifest)
    print(json.dumps(dict(files=len(manifest['files']), sha256=sha(options.manifest_output))))
