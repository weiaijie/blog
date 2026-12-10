"""Protect the new endpoint from reusing an old cohort or inheriting a position."""
import sys
from decimal import Decimal as D
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'scripts')]

import entry_hold
import recent_backtest as api
from interactive_backtest import InputError
from research_profile import NOV26, NOV27


class EntryHoldApiTest(TestCase):
    def test_version_and_input_boundaries(self):
        with self.assertRaises(InputError):
            api.calculate('entry-hold', {}, NOV26)
        with self.assertRaises(InputError):
            api.parameters('entry-hold', 'fees=low')
        with self.assertRaises(InputError):
            api.parameters('entry-hold-detail', 'model=x&model=y&start=a&end=b')
        request = dict(start='2022-03-30', end='2026-11-27', model='both_entry', reference='volume_daily')
        for change in (dict(reference='both_entry'), dict(model='unknown'), dict(start='2022-03-29'),
                       dict(start='2022-04-02'), dict(end='2026-11-28'), dict(start='20220330')):
            with self.subTest(change=change), self.assertRaises(InputError):
                entry_hold.detail({**request, **change})

    def test_report_integrity(self):
        with patch.object(Path, 'read_bytes', return_value=b'{}'):
            for name in ('summary.json', 'entries.json'):
                with self.assertRaisesRegex(ValueError, 'archive has changed'):
                    entry_hold.archived(name)

    def test_matched_windows_and_difference_sign(self):
        summary = api.calculate('entry-hold', {}, NOV27)
        windows = api.calculate('entry-hold-entries', {}, NOV27)['entries']
        indexed = {(item['start'], item['end']): item['equity'] for item in windows}
        for model, reference in entry_hold.PAIRS:
            for horizon in ('1', '2'):
                worst = summary['periods'][horizon][model]
                pair = (worst['worstStart'], worst['worstEnd'])
                request = dict(start=pair[0], end=pair[1], model=model, reference=reference)
                result = api.calculate('entry-hold-detail', request, NOV27)
                for key in (model, reference):
                    rows = result['models'][key]['curve']
                    self.assertEqual((rows[0]['stock'], rows[0]['bond'], rows[0]['cash']), (0, 0, D(100000)))
                    self.assertEqual(rows[-1]['equity'], D(indexed[pair][key]))
                gap = result['difference']
                self.assertEqual(gap['net'], D(indexed[pair][model]) - D(indexed[pair][reference]))
                self.assertEqual(gap['net'], sum(gap[key] for key in ('price','dividend','commission','slippage')))
                self.assertEqual(gap['net'], sum(row['net'] for row in gap['byEtf'].values()))

    def test_nonoverlapping_chain_uses_anniversary_boundary(self):
        summary = entry_hold.summary({})
        entries = entry_hold.windows({})['entries']
        for term in (1, 2):
            start = entry_hold.PARAMS['start']
            expected = []
            for item in entries:
                if item['start'] == start and item['years'] == term:
                    expected.append((start, item['end']))
                    start = item['end']
            actual = [(r['start'], r['end']) for r in summary['nonOverlapping'][str(term)]]
            self.assertEqual(actual, expected)
