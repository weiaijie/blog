"""Compare a clean Vue build with the assets served from this project."""
import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))

from etf_research.workbench_assets import WORKBENCH_MANIFEST, workbench_assets


def verify(site, build):
    registered = {Path(name).relative_to('workbench').as_posix() for name,_ in workbench_assets(site).values()}
    registered.add(Path(WORKBENCH_MANIFEST).relative_to('workbench').as_posix())
    built = {path.relative_to(build).as_posix():path for path in build.rglob('*') if path.is_file()}
    if missing := registered-built.keys():
        raise ValueError('Missing registered build outputs: '+', '.join(sorted(missing)))
    if extra := built.keys()-registered:
        raise ValueError('Unregistered build outputs: '+', '.join(sorted(extra)))
    mismatched = [name for name in sorted(registered)
                  if built[name].read_bytes()!=(site/'workbench'/name).read_bytes()]
    if mismatched:
        raise ValueError('Build outputs differ from Git assets: '+', '.join(mismatched))
    return dict(exactArtifacts=len(registered),status='verified')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir',required=True,type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(ROOT/'site',args.build_dir.resolve())))


if __name__=='__main__':
    main()
