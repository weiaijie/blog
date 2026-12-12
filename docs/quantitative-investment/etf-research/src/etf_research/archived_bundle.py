"""Read and validate frozen Ubuntu bundles on research clients."""
import os
from pathlib import Path

from .publication import inside, read, sha, verify_bundle


def verify_archived_bundle(folder):
    if os.name != 'nt':
        return verify_bundle(folder)

    folder = Path(folder)
    manifest_path = folder / 'manifest.json'
    manifest = read(manifest_path)
    members = [p.relative_to(folder) for p in folder.rglob('*') if p.is_file() and p != manifest_path]
    names = set(manifest)
    # Compare the complete original key set; normalising arbitrary aliases would hide duplicate members.
    if names != {p.as_posix() for p in members} and names != {str(p) for p in members}:
        raise ValueError('Bundle file set changed')
    for name, expected in manifest.items():
        if sha(inside(folder, name)) != expected:
            raise ValueError('Bundle hash mismatch: ' + name)
