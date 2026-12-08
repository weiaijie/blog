"""Compare an Ubuntu deployment with the unit and source files in a reference checkout."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess

from etf_research.publication import inside, sha


ENTRYPOINT = re.compile(r'(?<![/\w])scripts/[a-z_0-9]+\.py\b')
WORKING_ROOT = re.compile(r'^WorkingDirectory=(%h/projects/[a-zA-Z_0-9/.-]+)$', re.MULTILINE)
PROPERTIES = (
    'LoadState', 'ActiveState', 'NeedDaemonReload', 'FragmentPath', 'DropInPaths', 'WorkingDirectory',
    'ExecStart', 'Triggers', 'LastTriggerUSec', 'NextElapseUSecRealtime',
    'Result', 'ExecMainStatus', 'ExecMainExitTimestamp',
)
ACCOUNT_FILES = (
    'PROTOCOL_V1.md',
    'scripts/audit_sse_market_breadth.py',
    'scripts/run_daily.py',
    'scripts/verify_project.py',
    'site/workbench/.vite/manifest.json',
    'site/workbench/index.html',
    *(f'src/etf_research/{name}.py' for name in ('accounting', 'baselines', 'data', 'forward')),
)
OBSERVATION_FILES = (
    'PROTOCOL_OBSERVATION_V1.md',
    'config/research_observation.json',
    'scripts/policy_source_watch.py',
    'scripts/observation_labels.py',
    'src/etf_research/observation_experiment.py',
    'src/etf_research/observation_slots.py',
)


def unit_properties(name):
    output = subprocess.check_output(
        ['systemctl', '--user', 'show', '--no-pager',
         *(f'--property={property_name}' for property_name in PROPERTIES), name],
        text=True,
    )
    return dict(line.split('=', 1) for line in output.splitlines() if '=' in line)


def hashes(reference, actual):
    expected = sha(reference) if reference.is_file() else None
    installed = sha(actual) if actual is not None and actual.is_file() else None
    if expected is None:
        state = 'reference_missing'
    elif installed is None:
        state = 'installed_missing'
    else:
        state = 'matched' if expected == installed else 'different'
    return dict(state=state, referenceSha256=expected, installedSha256=installed)


def compare_unit(reference, properties):
    installed = properties.get('FragmentPath')
    base = dict(loadState=properties.get('LoadState'), activeState=properties.get('ActiveState'),
                hasDropIns=bool(properties.get('DropInPaths')),
                needsDaemonReload=properties.get('NeedDaemonReload') == 'yes',
                fragment=hashes(reference, Path(installed) if installed else None))
    if reference.suffix == '.timer':
        return dict(base, triggeredUnits=properties.get('Triggers', '').split(),
                    lastTrigger=properties.get('LastTriggerUSec') or None,
                    nextTrigger=properties.get('NextElapseUSecRealtime') or None)

    text = reference.read_text(encoding='utf-8')
    working = properties.get('WorkingDirectory')
    expected = WORKING_ROOT.search(text)
    expected_root = Path.home()/expected[1].removeprefix('%h/') if expected else None
    actual_root = Path(working) if working else None
    checkout = reference.parent.parent
    expected_entries = sorted(set(ENTRYPOINT.findall(text)))
    actual_entries = sorted(set(ENTRYPOINT.findall(properties.get('ExecStart', ''))))
    return dict(base, workingDirectoryMatches=expected_root is not None and actual_root == expected_root,
                entrypointNamesMatch=expected_entries == actual_entries,
                result=properties.get('Result'), mainExitStatus=properties.get('ExecMainStatus'),
                mainExitedAt=properties.get('ExecMainExitTimestamp') or None,
                entrypointNames=actual_entries,
                entrypointFiles={name: hashes(inside(checkout, name), inside(actual_root, name) if actual_root else None)
                                 for name in sorted(set(expected_entries + actual_entries))})


def audit(reference, read_unit=unit_properties):
    deploy = reference/'deploy'
    units = sorted(path for path in deploy.glob('etf-research-*') if path.suffix in ('.service', '.timer'))
    if not units:
        raise ValueError('Reference tree has no ETF service and timer files')
    properties = {path.name: read_unit(path.name) for path in units}
    shared = {}
    for role, unit, names in (
        ('accounts_and_workbench', 'etf-research-dashboard.service', ACCOUNT_FILES),
        ('independent_observation', 'etf-research-observation.service', OBSERVATION_FILES),
    ):
        working = properties[unit].get('WorkingDirectory')
        root = Path(working) if working else None
        shared[role] = {name: hashes(inside(reference, name), inside(root, name) if root else None) for name in names}
    return dict(schemaVersion=1, observedAt=datetime.now(timezone.utc).isoformat(),
                units={path.name: compare_unit(path, properties[path.name]) for path in units},
                selectedSharedFiles=shared)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', type=Path, required=True, help='Verified reference Git checkout or archive')
    print(json.dumps(audit(parser.parse_args().reference), ensure_ascii=False, indent=2))
