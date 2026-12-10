"""Generate matched attribution and seal the expanded table and ledger summaries."""
import argparse
import hashlib
import json
from pathlib import Path

from entry_hold import PAIRS
from entry_hold_attribution import paired
from entry_hold_engine import run
from entry_hold_study import FEES, PARAMS, SCOPES, context
from research_profile import NOV27


def write_new(path, data):
    body = (json.dumps(data, ensure_ascii=False, default=str, allow_nan=False, indent=2) + '\n').encode()
    with path.open('xb') as handle:
        handle.write(body)


def seal(root):
    if (root / 'manifest.json').exists():
        raise ValueError('Study results already sealed')
    sources, outputs = {}, {}
    for scope in SCOPES:
        for fees in FEES:
            folder = root / scope / fees
            parameters = dict(PARAMS, start=SCOPES[scope], fees=fees)
            source = {name: (folder / name).read_bytes() for name in ('summary.json', 'entries.json')}
            result, entries = [json.loads(body) for body in source.values()]
            if (result['dataVersion'] != NOV27 or result['scope'] != scope or result['parameters'] != parameters
                    or len(entries) != sum(row['bonds']['count'] for row in result['periods'].values())):
                raise ValueError(f'{scope} {fees} archived result identity')
            for name, raw in source.items():
                sources[folder / name] = raw
            ctx = context(fees, scope)
            pairs = {}
            for model, reference in PAIRS:
                books = {name: run(ctx, name) for name in (model, reference)}
                changes = paired(ctx, model, reference, books, include_days=False)
                # Compare the serialized fixed-point accounting, including the two ETFs.
                diff = dict(changes['difference']['totals'], byEtf=changes['difference']['byEtf'])
                if json.loads(json.dumps(diff, default=str)) != result['differences'][model]:
                    raise ValueError(f'{scope} {fees} summary and attribution disagree for {model}')
                pairs[model] = changes
            outputs[folder / 'attribution.json'] = dict(
                dataVersion=NOV27, scope=scope, parameters=parameters, comparisons=pairs)
    if any(path.exists() for path in outputs):
        raise ValueError('Refusing to overwrite a partially sealed output')
    for path, content in outputs.items():
        write_new(path, content)
    for path in outputs:
        sources[path] = path.read_bytes()
    write_new(root / 'manifest.json', dict(dataVersion=NOV27, files={
        path.relative_to(root).as_posix(): hashlib.sha256(data).hexdigest()
        for path, data in sorted(sources.items())
    }))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='Root of fresh extended/original fee cohorts')
    seal(parser.parse_args().output)
