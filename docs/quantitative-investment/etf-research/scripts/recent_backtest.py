"""Versioned research API/Agent CLI. Calculations share request-local verified inputs."""
import argparse
import json
import hashlib
from pathlib import Path

import interactive_backtest as work
import model_replay
import method_windows
import factor_lab
import entry_hold
import entry_hold_study_api
from research_profile import RECENT, LATEST, NOV23, NOV26, NOV27, DEC09, DEC10, DEC11, API_VERSIONS, data_module, using

REPORT = Path(__file__).resolve().parents[1]/'reports/2026-11-13-recent-data'
DEFAULT_ARCHIVES = {
    'method-windows': ('default-methods.json','5beab53ecf29df44451520848b274e963e4a50a97940fd6c71fa846925af25f8'),
    'technical-factors': ('default-technical.json','4645a3d701c48f34bf5ff6ebb6cbacda318eea644bab5832a09dc60cab78ab7e'),
}

OPERATIONS = {'account':work.backtest, 'windows':work.entry_windows,
              'compare':work.compare_windows, 'overlay':work.same_window,
              'replay':model_replay.replay, 'method-windows':method_windows.compare,
              'method-detail':method_windows.detail, 'technical-factors':factor_lab.compare,
              'technical-detail':factor_lab.detail}

ENTRY_HOLD = {'entry-hold': entry_hold.summary, 'entry-hold-entries': entry_hold.windows,
              'entry-hold-detail': entry_hold.detail}
OPERATIONS.update(ENTRY_HOLD)

LOW_TURNOVER = {'entry-hold-study': entry_hold_study_api.summary,
                'entry-hold-study-entries': entry_hold_study_api.windows,
                'entry-hold-study-detail': entry_hold_study_api.detail}
OPERATIONS.update(LOW_TURNOVER)


LATEST_REPORT = REPORT.parent/'2026-11-22-admission'
LATEST_ARCHIVES = {
    'method-windows': ('default-methods.json','f5968aad853905e79b34f154989c5cbd3df1597350fad2033c4514379ec983b7'),
    'technical-factors': ('default-technical.json','3e94b6cf9af759f9ffcd4b62d184469c7c8d1fa1888b7a6d205234838f10ebf2'),
}


NOV23_REPORT = REPORT.parent/'2026-11-24-admission'
NOV23_ARCHIVES = {
    'method-windows': ('default-methods.json', 'c2eeb580fdc045cea91096fd17d1322703b96d6b70553b608aaa54fbb94f3893'),
    'technical-factors': ('default-technical.json', '31a73e50960ca989562ad5c58a9af291b7858e088635ef4745a84a0c73d77e6e'),
}


NOV26_REPORT = REPORT.parent/'2026-11-27-admission'
NOV26_ARCHIVES = {
    'method-windows': ('default-methods.json', '9eb3d56ae3b679f6403103fb6f95da25c4ebfaafce2b0b5f8da008f1b193ebd1'),
    'technical-factors': ('default-technical.json', 'd32143fc93ede6f2fe27bc70cb1cbf42ab9bda5d2f8e7448b7e2ea80d82e0658'),
}


NOV27_REPORT = REPORT.parent/'2026-11-30-nov27-replay'
NOV27_ARCHIVES = {
    'method-windows': ('default-methods.json', '557327cdcefdcb6890db563046141b9cd5b75eedd37a91567faabb49b653ef7c'),
    'technical-factors': ('default-technical.json', 'bd71870342a6c79a4b473cbc856485861ffdb75abab89240eec01848a642bf29'),
}

DEC09_REPORT = REPORT.parent/'2026-12-11-dec09-replay'
DEC09_ARCHIVES = {
    'method-windows': ('default-methods.json', 'fdaa96d54abe3a93fb97dc7aea7d50920f04d9d8b20c91ba2bffdeb9e65942eb'),
    'technical-factors': ('default-technical.json', 'd103f604831947e22df245198973801aaf305dcca0e3b21749a5f0493d001159'),
}

DEC10_REPORT = REPORT.parent/'2026-12-11-dec10-replay'
DEC10_ARCHIVES = {
    'method-windows': ('default-methods.json', 'fbb1253d1bbc5d65d19449585974ee4fb5112483637389a368642ccb60a43f4c'),
    'technical-factors': ('default-technical.json', 'bd44b19b90400b49a62dcb0f1985d9ff58729e74431ab7a22e089d073923d91e'),
}
def options(profile=RECENT):
    provider = data_module(profile)
    end = str(provider.THROUGH)
    # Eager verification: the UI should only offer approved sessions.
    result = dict(work.OPTIONS, last=end, dataVersion=profile, evidence=provider.admitted()[1],
                  defaults=dict(work.DEFAULTS,end=end),
                  methodWindowsDefaults=dict(method_windows.DEFAULTS,end=end),
                  technicalFactorsDefaults=dict(factor_lab.DEFAULTS,end=end))
    prefix = '/api/'+API_VERSIONS[profile]+'/backtest'
    for key, value in list(result.items()):
        if isinstance(value,str) and value.startswith('/api/v1/backtest'):
            result[key] = value.replace('/api/v1/backtest',prefix,1)
    if profile == NOV27:
        result.update(entryHoldEndpoint=prefix+'/entry-hold', entryHoldDetailEndpoint=prefix+'/entry-hold-detail',
                      entryHoldEntriesEndpoint=prefix+'/entry-hold-entries', entryHoldDefaults=entry_hold.PARAMS)
        result.update(lowTurnoverEndpoint=prefix+'/entry-hold-study',
                      lowTurnoverEntriesEndpoint=prefix+'/entry-hold-study-entries',
                      lowTurnoverDetailEndpoint=prefix+'/entry-hold-study-detail',
                      lowTurnoverDefaults={'scope': 'extended', 'fees': 'base'})
    if profile in (RECENT, LATEST, DEC11):
        result.update(dataChangeEndpoint=prefix+'/data-change',dataChangeDetailEndpoint=prefix+'/data-change-detail')
    if profile == RECENT:
        result.update(newWindowAttributionEndpoint=prefix+'/new-window-attribution',
                      newWindowAttributionDetailEndpoint=prefix+'/new-window-attribution-detail')
    return result


def parameters(operation, query):
    keys, optional = work.DEFAULTS, ()
    if operation in LOW_TURNOVER:
        keys = ('scope', 'fees')
        if operation == 'entry-hold-study-detail':
            keys += ('start', 'end', 'model', 'reference')
    elif operation in ENTRY_HOLD:
        keys = ('start','end','model','reference') if operation == 'entry-hold-detail' else ()
    elif operation in ('method-windows','method-detail'):
        keys = method_windows.DEFAULTS
    elif operation in ('technical-factors','technical-detail'):
        keys = factor_lab.DEFAULTS
    elif operation == 'replay':
        keys, optional = (*work.DEFAULTS,'model','step'), ('installments',)
    return work.request_params(query,keys,optional)


def calculate(operation, params, profile=RECENT):
    if (operation in ENTRY_HOLD or operation in LOW_TURNOVER) and profile != NOV27:
        raise work.InputError('入场与持有实验使用 2026-11-27 版数据。')
    provider = data_module(profile)
    end = provider.THROUGH
    if profile != RECENT:
        provider.admitted()
    if operation not in OPERATIONS:
        raise work.InputError('不支持的研究操作。')
    defaults = {'method-windows':method_windows.DEFAULTS,'technical-factors':factor_lab.DEFAULTS}.get(operation)
    is_default = defaults is not None and params == dict(defaults,end=str(end))
    if profile == DEC11 and is_default:
        return provider.default_report(operation, params)
    archive, folder = {
        RECENT: (DEFAULT_ARCHIVES, REPORT),
        LATEST: (LATEST_ARCHIVES, LATEST_REPORT),
        NOV23: (NOV23_ARCHIVES, NOV23_REPORT),
        NOV26: (NOV26_ARCHIVES, NOV26_REPORT),
        NOV27: (NOV27_ARCHIVES, NOV27_REPORT),
        DEC09: (DEC09_ARCHIVES, DEC09_REPORT),
        DEC10: (DEC10_ARCHIVES, DEC10_REPORT),
        DEC11: ({}, None),
    }[profile]
    if operation in archive and is_default:
        if profile == RECENT:
            provider.admitted()
            provider.volumes()
        name, expected = archive[operation]
        body = (folder/name).read_bytes()
        if hashlib.sha256(body).hexdigest() != expected:
            raise ValueError('Versioned default comparison changed')
        result = json.loads(body)
        if result['parameters'] != params or result['dataVersion'] != profile or result['admittedThrough'] != str(end):
            raise ValueError('Versioned response identity differs')
        return result
    with using(profile):
        result = OPERATIONS[operation](params)
    return dict(result, dataVersion=profile, admittedThrough=str(end))


if __name__ == '__main__':
    from urllib.parse import urlencode
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--operation',required=True,choices=OPERATIONS)
    parser.add_argument('--params',required=True,help='JSON object; same string parameters as HTTP')
    parser.add_argument('--profile',choices=API_VERSIONS,default=RECENT)
    args = parser.parse_args()
    params = json.loads(args.params)
    if not isinstance(params,dict) or any(not isinstance(v,str) for v in params.values()):
        parser.error('Parameters must be a JSON object with string values')
    print(work.encode(calculate(args.operation,parameters(args.operation,urlencode(params)),args.profile)).decode())
