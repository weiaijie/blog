"""Check the current training candidates and fold denominators from public evidence."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_observation_repository import CATALOG, audit
from build_observation_closeout import publication_catalog_at
from observation_sample_ledger import sample_ledger
from observation_training_coverage import training_coverage
from etf_research.policy_events import instant
from etf_research.publication import read


PROJECT = Path(__file__).resolve().parents[2]
MANIFEST = '138ac32bc9d68581020d13ee683d03e140c3708b63060960504f2c134279ff08'


def verify():
    catalog = publication_catalog_at(PROJECT,read(PROJECT/CATALOG),MANIFEST)
    with TemporaryDirectory(prefix='etf-fold-sample-accounting-') as directory:
        destination = Path(directory)/'verified'
        proof = audit(PROJECT,catalog,destination=destination)
        root, store = destination/'ledger', destination/'pack/archive'
        observed = instant(proof['publishedThrough'])
        ledger = sample_ledger(root,store,observed,include_fold_accounting=True)
        preview = training_coverage(root,store,observed)
    by_day = {item['day']:item for item in ledger['rows']}
    ready, holding = [], []
    for row in preview['rows']:
        day = row['entryDay']
        recorded = by_day[day]
        if recorded['phase']!='initial_training' or recorded['assessment']:
            raise ValueError('A current candidate leaked into the holdout assessment')
        label, decision = recorded['label'], recorded['decision']['latest']
        if row['reason'] is None:
            if (row['decisionArchiveSha256']!=decision['archiveSha256']
                    or row['labelArchiveSha256']!=label['latest']['archiveSha256']
                    or row['labelReadyAt']!=label['readyAt']
                    or instant(row['labelReadyAt'])>=instant(preview['trainingCutoff'])
                    or set(row['available'])!={name for name,available in decision['availableVariants'].items() if available}):
                raise ValueError('Training candidate does not reconcile with the daily evidence ledger: '+day)
            ready.append(row)
        else:
            if row['reason']!='label_holding_period_incomplete' or label['readyAt'] is not None:
                raise ValueError('The retained training gap does not match a holding window: '+day)
            holding.append(dict(row, candidateVariants=[name for name,available
                                                       in decision['availableVariants'].items() if available]))
    accounting = ledger['holdoutAccounting']
    if (len(ready)!=4 or len(holding)!=4 or accounting['status']!='calendar_incomplete'
            or any(not row['calendarMissingYear'] or row['verifiedDueDays'] for row in accounting['folds'])
            or any(item['completedPairs'] for item in accounting['pairedTotals'].values())):
        raise ValueError('Expected four verified candidates, four holding and no formal pairs')
    return dict(schemaVersion=1,manifestSha256=MANIFEST,asOf=observed.isoformat(),
                firstTrainingCutoff=preview['trainingCutoff'],trainingComparisons=preview['comparisons'],
                readyTrainingRows=ready,holdingTrainingRows=holding,holdoutAccounting=accounting)


if __name__=='__main__':
    print(json.dumps(verify(),ensure_ascii=False,indent=2))
