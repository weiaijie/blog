"""Shared workbench and Agent access to the frozen low-turnover cohorts."""
from bisect import bisect_left
from datetime import date
import hashlib
import json

from entry_hold import LABELS, detail_models
from entry_hold_attribution import paired
from entry_hold_engine import MODELS, run
from entry_hold_study import FEES, PARAMS, REPORT, SCOPES, context
from interactive_backtest import InputError
from research_profile import NOV27


def selection(params):
    scope, fees = params['scope'], params['fees']
    if scope not in SCOPES or fees not in FEES:
        raise InputError('请选择扩样或原区间，以及 low、base 或 high 费用。')
    return scope, fees, dict(PARAMS, start=SCOPES[scope], fees=fees)


def read_archive(scope, fees, name):
    manifest = json.loads((REPORT / 'manifest.json').read_bytes())
    expected = {f'{span}/{tier}/{file}' for span in SCOPES for tier in FEES
                for file in ('summary.json', 'entries.json', 'attribution.json')}
    if manifest['dataVersion'] != NOV27 or set(manifest['files']) != expected:
        raise ValueError('Incomplete or wrong-version expansion manifest')
    key = f'{scope}/{fees}/{name}'
    raw = (REPORT / key).read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest['files'][key]:
        raise ValueError('Expansion archive checksum mismatch: ' + key)
    return json.loads(raw)


def summary(params):
    scope, fees, settings = selection(params)
    result = read_archive(scope, fees, 'summary.json')
    if (result['dataVersion'] != NOV27 or result['parameters'] != settings
            or result['scope'] != scope):
        raise ValueError('Expansion summary identity differs from query')
    attribution = read_archive(scope, fees, 'attribution.json')
    if (attribution['dataVersion'] != NOV27 or attribution['parameters'] != settings
            or attribution['scope'] != scope):
        raise ValueError('Expansion attribution identity differs from query')
    return dict(result, attribution=attribution['comparisons'])


def windows(params):
    scope, fees, settings = selection(params)
    entries = read_archive(scope, fees, 'entries.json')
    return dict(dataVersion=NOV27, scope=scope, fees=fees, parameters=settings, models=LABELS, entries=entries)


def detail(params):
    scope, fees, settings = selection(params)
    model, reference = params['model'], params['reference']
    if model not in MODELS or reference not in MODELS or model == reference:
        raise InputError('请选择两个不同的实验模型。')
    try:
        start, end = (date.fromisoformat(params[k]) for k in ('start', 'end'))
    except ValueError as exc:
        raise InputError('日期格式为 YYYY-MM-DD。') from exc
    if (str(start) != params['start'] or str(end) != params['end']
            or not settings['start'] <= str(start) < str(end) <= settings['end']):
        raise InputError('起止日期须位于所选范围，且开始日早于结束日。')
    ctx = context(fees, scope)
    left, right = (bisect_left(ctx.days, day) for day in (start, end))
    if right == len(ctx.days) or (ctx.days[left], ctx.days[right]) != (start, end):
        raise InputError('起止日期须为已核验的交易日。')
    days = ctx.days[left:right + 1]
    books = {name: run(ctx, name, days=days) for name in (model, reference)}
    changes = paired(ctx, model, reference, books)
    gap = changes['difference']
    return dict(**params, dataVersion=NOV27, capital=settings['capital'],
                models=detail_models(ctx, books), signals=[dict(date=d, **ctx.signals[d]) for d in days],
                difference=dict(gap['totals'], byEtf=gap['byEtf']), attribution=changes)
