"""Reconcile the November and December monthly views with the rolling label ledger."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import urlopen

from audit_observation_repository import CATALOG, audit, verified_cutoff
from build_observation_closeout import publication_catalog_at
from observation_sample_ledger import sample_ledger
from seal_observation_monthly import monthly_research_view
from etf_research.forward import digest
from etf_research.policy_events import instant
from etf_research.publication import read


PROJECT = Path(__file__).resolve().parents[2]
BATCH = '97eb644e8ce2c6b6d6e847f3fbb5505b718d72e8a2d2192d6e4f1de2705055b6'
CUTOFF = instant('2026-12-08T22:20:00.656876+08:00')
MONTHS = ('2026-11', '2026-12')


def month_summary(view):
    coverage = view['report']
    return dict(viewSha256=digest(view), coverageCutoff=coverage['asOf'], sealState=view['archive']['state'],
                archiveSha256=view['archive']['archiveSha256'], verifiedAt=view['archive']['verifiedAt'],
                expected=coverage['expected'], archived=coverage['archived'], qualified=coverage['qualified'],
                qualificationGaps=coverage['qualificationGaps'], studyProgress=view['studyProgress'])


def reproduce(agent_base):
    catalog = publication_catalog_at(PROJECT, read(PROJECT/CATALOG), BATCH)
    with TemporaryDirectory(prefix='etf-month-reconcile-') as directory:
        restored = Path(directory)/'restored'
        chain = audit(PROJECT, catalog, destination=restored)
        checked = verified_cutoff(instant(chain['publishedThrough']), CUTOFF)
        paths = (restored/'ledger', restored/'pack/archive')
        summaries = {}
        for month in MONTHS:
            public = monthly_research_view(*paths, month, checked)
            if agent_base:
                query = urlencode(dict(month=month, asOf=checked.isoformat()))
                url = agent_base.rstrip('/')+'/api/v1/research/observation/monthly?'+query
                with urlopen(url, timeout=25) as response:
                    live = json.load(response)
                if public != live:
                    raise ValueError(f'Public replay differs from the Agent response for {month}')
            summaries[month] = month_summary(public)

        ledger = sample_ledger(*paths, checked)
        completed = []
        for row in ledger['rows']:
            label = row.get('label', {})
            if label.get('status') == 'evidence_complete':
                month = row['day'][:7]
                included = instant(label['readyAt']) <= instant(summaries[month]['coverageCutoff'])
                completed.append(dict(entryDay=row['day'], labelReadyAt=label['readyAt'],
                                      labelSessions=label['sessions'], archiveSha256=label['latest']['archiveSha256'],
                                      entryMonth=month, includedInEntryMonthAtItsCutoff=included))
        for month, result in summaries.items():
            tally = sum(row['entryMonth'] == month and row['includedInEntryMonthAtItsCutoff'] for row in completed)
            if tally != result['studyProgress']['completedLabels']:
                raise ValueError(f'Five-session label total does not reconcile for {month}')
    return dict(schemaVersion=1, publicManifestSha256=BATCH, reportedThrough=checked.isoformat(),
                comparedWithAgent=bool(agent_base), completedLabels=completed, months=summaries)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--agent-base', help='Optionally compare the existing live API at the same cutoff')
    args = parser.parse_args()
    print(json.dumps(reproduce(args.agent_base), ensure_ascii=False, indent=2))
