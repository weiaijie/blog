"""Read back the candidate's complete Vite build and study/API inputs at one Git commit."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '2026-12-12-next-worst-workbench'))
from prepare_package import remote, source

PREDECESSOR = 'f877458863ab332bca16e324dd5798273fada774'
RESEARCH = '8cb5059c17b46b216107eb52964eae2452d4eac3'
RECEIPT = 'reports/2026-12-12-index-weight-workbench/public-readback.json'
API = 'scripts/etf_expansion_api.py'
PREVIEW = 'reports/2026-12-12-index-weight-workbench/isolated-runtime.json'
BUILD = 'site/workbench/'
VITE = BUILD + '.vite/manifest.json'
STUDIES = {
    'reports/2026-12-12-etf-index-weight-gaps/results.json',
    'reports/2026-12-12-spx-amd-index-weight/results.json',
    'reports/2026-12-12-hk-index-daily-weights/results.json',
}


def candidate_files(commit):
    vite = json.loads(source(commit, VITE))
    assets = {entry['file'] for entry in vite.values()}
    for entry in vite.values():
        assets.update(entry.get('css', []))
        assets.update(entry.get('assets', []))
        for imported in (*entry.get('imports', []), *entry.get('dynamicImports', [])):
            if imported not in vite:
                raise ValueError('Unresolved import in Vite manifest: ' + imported)
    for name in assets:
        path = PurePosixPath(name)
        if path.parent != PurePosixPath('assets') or str(path) != name:
            raise ValueError('Unexpected Vite output path: ' + name)
    study_receipt = json.loads(source(commit, RECEIPT))
    if set(study_receipt['files']) != STUDIES or study_receipt['commit'] != RESEARCH:
        raise ValueError('Research sources differ from this candidate')
    for name, expected in study_receipt['files'].items():
        if sha256(source(commit, name)).hexdigest() != expected:
            raise ValueError('Study source differs from the previous public readback: ' + name)
    preview = json.loads(source(commit, PREVIEW))
    asset_hashes = {name: sha256(source(commit, BUILD + name)).hexdigest()
                    for name in sorted(assets | {'index.html', '.vite/manifest.json'})}
    encoded = json.dumps(asset_hashes, sort_keys=True, separators=(',', ':')).encode()
    if sha256(encoded).hexdigest() != preview['sha256OfSortedViteMemberHashes']:
        raise ValueError('Build differs from the independently exercised Ubuntu preview')
    inputs = preview['runtimeInputs']
    if not {API, RECEIPT, 'scripts/serve_market.py', *STUDIES}.issubset(inputs):
        raise ValueError('Preview evidence is missing a required study or runtime input')
    for name, expected in inputs.items():
        if sha256(source(commit, name)).hexdigest() != expected:
            raise ValueError('Runtime input differs from Ubuntu preview: ' + name)
    return sorted({BUILD + n for n in asset_hashes} | set(inputs) | {PREVIEW})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit', required=True, help='Full candidate SHA on redesign-pc')
    parser.add_argument('--out', type=Path, required=True, help='New JSON receipt file')
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9a-f]{40}', args.commit):
        parser.error('Pass a full commit SHA')
    tip = subprocess.check_output(['git', 'ls-remote', 'https://github.com/weiaijie/blog',
                                   'refs/heads/redesign-pc'], text=True).split()[0]
    for older, newer in ((PREDECESSOR, args.commit), (args.commit, tip)):
        subprocess.run(['git', 'merge-base', '--is-ancestor', older, newer], check=True)
    paths = candidate_files(args.commit)
    with ThreadPoolExecutor(max_workers=8) as pool:
        files = dict(zip(paths, pool.map(lambda path: sha256(remote(args.commit, path)).hexdigest(), paths),
                         strict=True))
    result = dict(scope='candidate_inputs_and_vite_files', productionInspectedByThisCommand=False,
                  commit=args.commit, predecessor=PREDECESSOR, branchTipAtRead=tip,
                  completedAt=datetime.now(timezone.utc).isoformat(), sha256=files)
    with args.out.open('x', encoding='utf-8', newline='\n') as handle:
        handle.write(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(len(files), 'GitHub files match the exact candidate')


if __name__ == '__main__':
    main()
