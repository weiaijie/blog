"""Check comparison identity across accounts, fee changes and historical boundaries."""
import json
import sys
from decimal import Decimal as D
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'scripts')]

import entry_hold_study_api as study
from interactive_backtest import InputError, encode
from recent_backtest import calculate, options, parameters
from research_profile import NOV26, NOV27


SCOPE = dict(scope='extended', fees='base')
OPERATION = 'entry-hold-study'


class EntryHoldStudyApiTests(TestCase):
    def test_validation_and_version_scope(self):
        with self.assertRaises(InputError):
            calculate(OPERATION, SCOPE, NOV26)
        with self.assertRaises(InputError):
            parameters(OPERATION, 'scope=extended&fees=base&fees=low')
        for arguments in (dict(scope='../../', fees='base'), dict(scope='extended', fees='none')):
            with self.assertRaises(InputError):
                study.summary(arguments)
        request = dict(SCOPE, start='2019-03-20', end='2020-03-20', model='both_entry', reference='volume_daily')
        for change in (dict(reference='both_entry'), dict(model='unknown'), dict(start='2019-03-23'),
                       dict(start='20190320'), dict(scope='original')):
            with self.subTest(change=change), self.assertRaises(InputError):
                study.detail(dict(request, **change))

    def test_summaries_windows_and_same_period_pair(self):
        output = json.loads(encode(calculate(OPERATION, SCOPE, NOV27)))
        entries = study.windows(SCOPE)['entries']
        self.assertEqual((output['scope'], output['parameters']['fees'], len(output['sessions'])),
                         ('extended', 'base', 1867))
        self.assertEqual(len(entries), 3007)
        self.assertEqual(output['differenceReferences']['both_entry'], 'volume_daily')
        self.assertEqual(output['periods']['2']['both_entry']['count'], 1382)
        worst = output['periods']['2']['both_entry']
        ends = dict(start=worst['worstStart'], end=worst['worstEnd'])
        result = study.detail(dict(SCOPE, **ends, model='both_entry', reference='bonds'))
        day = result['attribution']['days'][-1]
        self.assertEqual(day['cumulative'], result['difference']['net'])
        self.assertEqual(D(str(worst['worstPnl'])), result['models']['both_entry']['pnl'])
        self.assertIn('lowTurnoverDetailEndpoint', options(NOV27))
        self.assertNotIn('lowTurnoverDetailEndpoint', options(NOV26))

    def test_original_fee_identity_and_hash(self):
        self.assertEqual(study.summary(dict(scope='original', fees='high'))['parameters']['fees'], 'high')
        f = study.REPORT / 'original' / 'high' / 'summary.json'
        read_bytes = Path.read_bytes
        with patch.object(Path, 'read_bytes', lambda p: b'{}' if p == f else read_bytes(p)):
            with self.assertRaisesRegex(ValueError, 'checksum'):
                study.summary(dict(scope='original', fees='high'))
