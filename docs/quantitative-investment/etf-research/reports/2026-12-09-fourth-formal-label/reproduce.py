"""Restore and reproduce the fourth sealed label from the public evidence interval."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from audit_observation_label_release import label_release
from observation_label_run_audit import read_journal
from etf_research.evidence_archive import safe_path
from etf_research.policy_events import instant
from etf_research.publication import read, sha


REPORT = Path(__file__).resolve().parent
PROJECT = REPORT.parents[1]
EXPECTATION = PROJECT/'reports/2026-12-09-forward-publication/preseal.json'


def reproduce():
    identity = read(REPORT/'capture.json')
    journal = REPORT/'formal-journal.jsonl'
    package = REPORT/'evidence.zip'
    if sha(journal) != identity['journalSha256'] or sha(package) != identity['zipSha256']:
        raise ValueError('A published journal or evidence ZIP differs from the original capture')
    with TemporaryDirectory(prefix='etf-label-evidence-') as working:
        pack = Path(working)
        with ZipFile(package) as source:
            for item in source.infolist():
                path = safe_path(pack, item.filename)
                if item.is_dir() or path.exists():
                    raise ValueError('Unexpected or repeated ZIP entry in label evidence')
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(source.read(item))
        if sha(pack/'manifest.json') != identity['packManifestSha256']:
            raise ValueError('Label package manifest differs from the original verified interval')
        result = label_release(PROJECT, EXPECTATION, pack, read_journal(journal), instant(identity['journalThrough']))
        if result['interval'] != identity['pack']:
            raise ValueError('Verified evidence interval differs from its capture receipt')
        return result


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
