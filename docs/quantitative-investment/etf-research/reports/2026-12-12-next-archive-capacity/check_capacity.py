"""Estimate storage for the current inventory without creating an archive or taking scheduler locks."""
from datetime import datetime, timezone
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('project', 'primary', 'mirror', 'expected'):
        parser.add_argument('--' + arg, required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.project / 'src'))
    from etf_research.evidence_archive import inventory, object_path
    if args.primary.stat().st_dev == args.mirror.stat().st_dev:
        raise ValueError('Expected independent archive devices')
    expected = json.load(sys.stdin) if str(args.expected) == '-' else json.loads(args.expected.read_bytes())
    paths = inventory(args.project)
    if not expected.keys() <= set(paths):
        raise ValueError('The current inventory omits a release member')
    objects = {}
    sizes = {}
    versions = {}
    started = datetime.now(timezone.utc).isoformat()
    for name in paths:
        p = args.project / name
        before = p.stat()
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        if name in expected and digest != expected[name]:
            raise ValueError('Release source differs: ' + name)
        versions[name] = (before.st_size, before.st_mtime_ns, before.st_ino)
        sizes[name] = before.st_size
        objects[digest] = before.st_size
    if paths != inventory(args.project):
        raise ValueError('Archive inventory changed during observation')
    for name in paths:
        st = (args.project / name).stat()
        if versions[name] != (st.st_size, st.st_mtime_ns, st.st_ino):
            raise ValueError('Source changed during observation: ' + name)
    disks = {}
    for label, store in [('primary', args.primary), ('mirror', args.mirror)]:
        fs = os.statvfs(store)
        block = fs.f_frsize
        missing = []
        for digest, size in objects.items():
            path = object_path(store, digest)
            if not path.exists():
                missing.append(size)
            elif not path.is_file() or path.stat().st_size != size:
                raise ValueError('Stored object has unexpected type or size')
        disks[label] = dict(availableBytes=fs.f_bavail*block, availableInodes=fs.f_favail,
                            blockBytes=block, missingObjects=len(missing), missingContentBytes=sum(missing),
                            missingContentBlockBytes=sum((n+block-1)//block*block for n in missing))
    print(json.dumps(dict(startedAt=started, completedAt=datetime.now(timezone.utc).isoformat(),
                          scope='read_only_inventory_observation', files=len(paths), uniqueObjects=len(objects),
                          releaseMembers=len(expected), singleRestoreContentBytes=sum(sizes[n] for n in expected),
                          disks=disks), indent=2))


if __name__ == '__main__':
    main()
