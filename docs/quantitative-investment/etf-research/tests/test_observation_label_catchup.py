from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from observation_price_inputs import admitted_operation, admitted_prices, published_account_bundle
from etf_research.data import SNAPSHOTS
from etf_research.official_history import parse_dayk
from etf_research.policy_events import instant
from etf_research.publication import atomic, encoded, read, seal, sha


class LabelCatchupEvidenceTests(unittest.TestCase):
    def test_replay_of_an_earlier_close_requires_its_three_sources_and_actual_catchup_time(self):
        anchor, endpoint = date(2026,11,20), date(2026,11,23)
        earlier = instant('2026-11-20T18:00:00+08:00')
        observed = instant('2026-11-23T18:00:00+08:00')
        operation, log = admitted_operation(ROOT,endpoint,observed,require_account_binding=True)
        _, bundle, available, _ = published_account_bundle(ROOT,operation,observed)
        prior_op, _ = admitted_operation(ROOT,anchor,earlier,require_account_binding=True)
        before = prior_op['account_before']
        original = admitted_prices(ROOT,anchor,earlier)['data']
        later = admitted_prices(ROOT,endpoint,observed)

        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name in (*SNAPSHOTS,'2026-11-04-expansion-07','2026-11-04-calendar-08'):
                path = Path('data/snapshots')/name
                shutil.copytree(ROOT/path,root/path)
            for proof in later['evidence'][2:]:
                path = Path(proof['path']).parent
                shutil.copytree(ROOT/path,root/path)
            for folder in (bundle,log):
                shutil.copytree(folder,root/folder.relative_to(ROOT))
            bundle = root/bundle.relative_to(ROOT)
            log = root/log.relative_to(ROOT)
            # Reproduce a two-session publication in this isolated project only.
            atomic(bundle/'started.json',dict(read(bundle/'started.json'),previous_checkpoint=before['checkpoint']))
            atomic(bundle/'ready.json',dict(read(bundle/'ready.json'),
                       previous_pointer_sha256=sha256(encoded(before)).hexdigest()))
            (bundle/'manifest.json').unlink()
            seal(bundle)
            after = dict(operation['account_after'],bundle_manifest_sha256=sha(bundle/'manifest.json'))
            atomic(log/'result.json',dict(operation,account_before=before,account_after=after))
            (log/'manifest.json').unlink()
            seal(log)

            self.assertIsNone(admitted_prices(root,anchor,available-timedelta(microseconds=1),allow_catchup=True))
            self.assertIsNone(admitted_prices(root,anchor,observed))
            result = admitted_prices(root,anchor,available,allow_catchup=True)
            self.assertEqual(result['availableAt'],available.isoformat())
            self.assertEqual(result['publicationThrough'],str(endpoint))
            self.assertEqual(result['data'].sessions[-1],anchor)
            for symbol in ('510300','511010'):
                self.assertEqual(result['data'].bars[symbol][anchor],original.bars[symbol][anchor])
                self.assertNotIn(endpoint,result['data'].bars[symbol])

            def incomplete(body,symbol):
                rows = parse_dayk(body,symbol)
                rows.pop(anchor,None)
                return rows

            with patch('observation_price_inputs.parse_dayk',side_effect=incomplete):
                with self.assertRaisesRegex(ValueError,'Missing or conflicting exchange daily bar'):
                    admitted_prices(root,anchor,available,allow_catchup=True)
