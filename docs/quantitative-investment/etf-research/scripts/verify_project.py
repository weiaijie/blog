"""Verify a Git release or an isolated project restored from a named archive."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
IMMUTABLE_MANIFEST = 'reports/2026-12-04-first-formal-five-session-label/manifest.json'
sys.path.insert(0, str(ROOT/'src'))

from audit_observation_repository import CATALOG, audit
from etf_research.archived_bundle import verify_archived_bundle
from etf_research.evidence_archive import compare, public_catalog_history_path, read_archive_manifest
from etf_research.forward import PROTOCOL, digest, engine_digest
from etf_research.publication import inside, read, sha
from etf_research.workbench_assets import workbench_assets

ENGINE_FILES = ('forward.py', 'baselines.py', 'accounting.py', 'data.py')


# These files advance with the repository. The historical release still pins
# their original bytes for reproduction at its Git commit.
VERSIONED_RELEASE_FILES = {
    '.gitattributes',
    'CONTINUATION.md',
    'DATA_SOURCES.md',
    'PROJECT_PLAN.md',
    'README.md',
    'config/archive_inventory.json',
    'docs/CURRENT_STATUS.md',
    'docs/DAILY_PIPELINE.md',
    'docs/LONG_TERM_RESEARCH.md',
    'docs/OPERATIONS_CLOSURE.md',
    'docs/PLAN_ALIGNMENT.md',
    'docs/WORKBENCH_PLAN.md',
    'frontend/src/App.vue',
    'frontend/src/components/Chart.vue',
    'frontend/src/components/PlanEditor.vue',
    'frontend/src/domain.ts',
    'frontend/src/main.ts',
    'frontend/src/state.ts',
    'frontend/src/views/Compare.vue',
    'frontend/src/views/DataChanges.vue',
    'frontend/src/views/ForwardMilestones.vue',
    'frontend/src/views/NewWindows.vue',
    'frontend/src/views/ObservationContinuity.vue',
    'frontend/src/views/ObservationCoverage.vue',
    'frontend/src/views/Overview.vue',
    'frontend/src/views/PolicyResearch.vue',
    'frontend/src/views/Research.vue',
    'frontend/tests/browser_checks.py',
    'frontend/tests/domain.test.ts',
    'frontend/tests/new_window_checks.py',
    'scripts/audit_forward_ledger.py',
    'scripts/audit_observation_repository.py',
    'scripts/audit_sse_market_breadth.py',
    'scripts/build_observation_closeout.py',
    'scripts/check_health.py',
    'scripts/check_trading_workbench.py',
    'scripts/compare_three_markets.py',
    'scripts/forward_milestones.py',
    'scripts/nov23_market_data.py',
    'scripts/observation_baseline_audit.py',
    'scripts/observation_breadth_status.py',
    'scripts/observation_continuity.py',
    'scripts/observation_economic_audit.py',
    'scripts/observation_label_accounting_audit.py',
    'scripts/observation_label_run_audit.py',
    'scripts/observation_policy_input_audit.py',
    'scripts/observation_public_readback.py',
    'scripts/observation_sample_ledger.py',
    'scripts/observation_source_timing.py',
    'scripts/prepare_observation_publication.py',
    'scripts/prepare_research_release.py',
    'scripts/recent_backtest.py',
    'scripts/research_profile.py',
    'scripts/serve_market.py',
    'scripts/sync_observation_public_catalog.py',
    'scripts/verify_project.py',
    'site/workbench/.vite/manifest.json',
    'site/workbench/index.html',
    'src/etf_research/evidence_archive.py',
    'src/etf_research/observation_decision_receipt.py',
    'tests/test_audit_forward_ledger.py',
    'tests/test_evidence_archive.py',
    'tests/test_forward_milestones.py',
    'tests/test_health.py',
    'tests/test_observation_baseline_audit.py',
    'tests/test_observation_closeout.py',
    'tests/test_observation_continuity.py',
    'tests/test_observation_decision_status.py',
    'tests/test_observation_label_run_audit.py',
    'tests/test_observation_labels.py',
    'tests/test_observation_policy_review.py',
    'tests/test_observation_preseal_comparison.py',
    'tests/test_observation_repository.py',
    'tests/test_observation_sample_ledger.py',
    'tests/test_observation_status.py',
    'tests/test_prepare_research_release.py',
    'tests/test_prepare_observation_publication.py',
    'tests/test_runtime_integrity.py',
    'tests/test_seal_observation_decision.py',
    'tests/test_seal_observation_forecasts.py',
}


def verify(manifest, base, *, historical_release=False):
    items = json.loads(manifest.read_text())
    checked = 0
    for name, expected in items.items():
        if historical_release and name in VERSIONED_RELEASE_FILES:
            continue
        if historical_release and name == CATALOG and sha(inside(base, name)) != expected:
            name = public_catalog_history_path(expected)
        path = base/name
        if not path.resolve().is_relative_to(base.resolve()):
            raise ValueError('Unsafe manifest path')
        if sha(path) != expected:
            raise ValueError('Hash mismatch: '+str(path))
        checked += 1
    return checked


def verify_sources(root):
    snapshots = list((root/'data/snapshots').glob('*/manifest.json'))
    if not snapshots:
        raise ValueError('No source manifests')
    return len(snapshots), sum(verify(manifest, manifest.parent) for manifest in snapshots)


def verify_runtime_records(root):
    active = read(root/'config/active_run.json')
    bundle = inside(root, active['bundle'])
    checkpoint = inside(root, active['checkpoint'])
    if checkpoint != bundle/'forward_checkpoint.json':
        raise ValueError('Active checkpoint is outside the sealed bundle')
    state = read(checkpoint)
    signed = {key: value for key,value in state.items() if key != 'checkpoint_sha256'}
    if (digest(signed) != state['checkpoint_sha256'] or state['engine_sha256'] != engine_digest()
            or state['protocol_commit'] != PROTOCOL or state['real_money'] is not False):
        raise ValueError('Active checkpoint integrity failed')
    if active['checkpoint_sha256'] != state['checkpoint_sha256'] or active['as_of'] != state['as_of']:
        raise ValueError('Active pointer mismatch')
    verify_archived_bundle(bundle)
    if sha(bundle/'manifest.json') != active['bundle_manifest_sha256']:
        raise ValueError('Active bundle mismatch')

    phase = 'not_recorded'
    operation_pointer = root/'site/operation_status.json'
    if operation_pointer.exists():
        status = read(operation_pointer)
        phase = status['phase']
        operation = inside(root, status['operation'])
        if phase == 'running':
            read(operation/'started.json')
        elif phase in ('success', 'failed'):
            verify_archived_bundle(operation)
            if read(operation/'result.json') != status:
                raise ValueError('Live operation status differs from sealed record')
        else:
            raise ValueError('Unknown operation phase')
    health_pointer = root/'site/health_status.json'
    if health_pointer.exists():
        health = read(health_pointer)
        observation = inside(root, health['observation'])
        verify_archived_bundle(observation)
        if read(observation/'result.json') != health:
            raise ValueError('Health status differs from sealed observation')
    return dict(accountThrough=active['as_of'], checkpointSha256=active['checkpoint_sha256'], operationPhase=phase)


def verify_live(root):
    root = root.resolve(strict=True)
    manifests, sources = verify_sources(root)
    engine = {name: sha(inside(root, f'src/etf_research/{name}')) for name in ENGINE_FILES}
    if digest(engine) != engine_digest():
        raise ValueError('Live source differs from the frozen account engine')
    runtime = verify_runtime_records(root)
    assets = workbench_assets(root/'site')
    if not assets:
        raise ValueError('Live workbench build manifest is unavailable')
    files = {filename for filename, _ in assets.values()}
    return dict(scope='live_runtime', sourceManifests=manifests, sourceFiles=sources,
                registeredWorkbenchFiles=len(files), **runtime)


def verify_recovered(root, store, snapshot):
    if not root.is_dir() or root.is_symlink():
        raise ValueError('Expected a real restored project directory')
    _, _, manifest = read_archive_manifest(store, snapshot)
    expected = manifest['files']
    files = set()
    for path in root.rglob('*'):
        if path.is_symlink():
            raise ValueError('Restored project contains a symbolic link')
        if path.is_file():
            files.add(path.relative_to(root).as_posix())
        elif not path.is_dir():
            raise ValueError('Restored project contains an unsupported path type')
    if files != expected.keys():
        raise ValueError('Restored file set differs from sealed archive')
    check = compare(store, snapshot, root)
    if check['identical'] != len(expected) or check['added'] or check['conflicts']:
        raise ValueError('Restored file contents differ from sealed archive')

    # The checkpoint and the recovered implementation must both bind the frozen engine.
    engine = {name: expected[f'src/etf_research/{name}']['sha256']
              for name in ENGINE_FILES}
    if digest(engine) != engine_digest():
        raise ValueError('Restored source differs from the frozen account engine')
    manifests, sources = verify_sources(root)
    return dict(snapshot=snapshot, restoredFiles=len(expected), sourceManifests=manifests,
                sourceFiles=sources, **verify_runtime_records(root))


def main():
    manifests, sources = verify_sources(ROOT)
    entries = verify(ROOT/IMMUTABLE_MANIFEST, ROOT, historical_release=True)
    catalog = ROOT/CATALOG
    if catalog.exists():
        audit(ROOT, read(catalog))
    runtime = verify_runtime_records(ROOT)
    print('PASS integrity:', manifests, 'source manifests /', sources, 'source files;',
          entries, 'immutable entries; account', runtime['accountThrough'],
          'operation phase', runtime['operationPhase'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    roots = parser.add_mutually_exclusive_group()
    roots.add_argument('--recovered-root', type=Path)
    roots.add_argument('--live-root', type=Path, help='Read-only check of the active account and workbench directory')
    parser.add_argument('--archive-store', type=Path)
    parser.add_argument('--snapshot')
    args = parser.parse_args()
    recovered = (args.recovered_root, args.archive_store, args.snapshot)
    if all(value is not None for value in recovered):
        print(json.dumps(verify_recovered(*recovered), sort_keys=True))
    elif any(value is not None for value in recovered):
        parser.error('--recovered-root, --archive-store and --snapshot must be used together')
    elif args.live_root is not None:
        print(json.dumps(verify_live(args.live_root), sort_keys=True))
    else:
        main()
