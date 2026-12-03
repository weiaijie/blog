"""Capture, verify, mirror and restore sealed project evidence."""
from pathlib import Path
import argparse, json, sys
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'src'))
from etf_research.evidence_archive import capture, verify, restore, restore_preflight, compare, mirror_snapshot, mirror_preflight

def main():
    p=argparse.ArgumentParser(); p.add_argument('action', choices=['capture','verify','restore','restore-preflight','compare','mirror','mirror-preflight'])
    p.add_argument('--store', type=Path, required=True); p.add_argument('--snapshot'); p.add_argument('--destination', type=Path)
    p.add_argument('--compress-manifest',action='store_true',help='Store a new archive manifest as gzip')
    a=p.parse_args()
    if a.compress_manifest and a.action!='capture': p.error('--compress-manifest is only valid for capture')
    if a.action=='capture':
        result=capture(ROOT,a.store,compress_manifest=a.compress_manifest)
    else:
        if not a.snapshot: p.error('--snapshot required')
        if a.action=='verify': result=dict(snapshot=a.snapshot,verified_files=len(verify(a.store,a.snapshot)['files']))
        else:
            if not a.destination: p.error('--destination required')
            operation = {'restore': restore, 'restore-preflight': restore_preflight, 'compare': compare,
                         'mirror': mirror_snapshot, 'mirror-preflight': mirror_preflight}[a.action]
            result=operation(a.store,a.snapshot,a.destination)
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
