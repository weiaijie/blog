"""Verify the disclosed equity restriction and its evidence clock."""
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import etf_expansion_api as api
from etf_expansion_holdings_restrictions import READY_AT, REPORT, fund_restrictions
from interactive_backtest import InputError


ROUTE = 'holdings-restrictions'
CODE_TOTALS = {'510500': '16187815.53', '512100': '13920165.74', '510880': '45365.91'}
NOW = READY_AT + timedelta(minutes=1)


def query(at, **params):
    return urlencode(dict(observedAt=at.isoformat(), **params))


class HoldingsRestrictionsTests(unittest.TestCase):
    def test_one_microsecond_earlier_hides_originals_even_if_no_archives_exist(self):
        self.assertEqual(api.PATHS[api.PREFIX + ROUTE], ROUTE)
        with TemporaryDirectory() as folder:
            absent = Path(folder) / 'absent'
            before = api.answer(ROUTE, query(READY_AT - timedelta(microseconds=1)), absent, NOW)
            historical = api.answer(ROUTE, query(READY_AT, asOf='2026-12-11'), absent, NOW)
        self.assertEqual(before['status'], 'not_yet_available')
        self.assertEqual(historical['status'], 'not_yet_available')
        self.assertEqual(before['funds'], {})
        self.assertNotIn('reportPath', before)
        self.assertEqual(before['periodEnd'], '2026-09-30')

    def test_readiness_displays_fifteen_original_evidence_rows_and_bond_non_applicability(self):
        payload = api.answer(ROUTE, query(READY_AT), ROOT, NOW)
        self.assertEqual(payload['status'], 'verified')
        self.assertEqual(payload['reportPath'], REPORT)
        self.assertEqual(list(payload['funds']), [*CODE_TOTALS, '511160'])
        for code, amount in CODE_TOTALS.items():
            with self.subTest(code=code):
                fund = payload['funds'][code]
                self.assertEqual(fund['indexTopTenRestrictedCount'], 0)
                self.assertTrue(fund['equityApplicable'])
                self.assertEqual(Decimal(fund['activeRestrictedFairValueCny']), Decimal(amount))
                rows = fund['restrictedActivePositions']
                self.assertEqual(len(rows), 5)
                self.assertEqual(sum(Decimal(row['restrictedFairValueCny']) for row in rows), Decimal(amount))
                self.assertTrue(all(row['holdingQuantityShares'] > 0 for row in rows))
                self.assertTrue(all(row['restrictedQuantityShares'] is None for row in rows))
        self.assertTrue(any(row['code'] == '400174' for row in payload['funds']['510500']['restrictedActivePositions']))
        bonds = payload['funds']['511160']
        self.assertFalse(bonds['equityApplicable'])
        self.assertIsNone(bonds['indexTopTenRestrictedCount'])
        self.assertIsNone(bonds['activeRestrictedNavFraction'])
        self.assertEqual(bonds['restrictedActivePositions'], [])

    def test_data_damage_cannot_be_read_as_clean_evidence(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            copy = root / REPORT
            copy.parent.mkdir(parents=True)
            copy.write_bytes((ROOT / REPORT).read_bytes() + b'\n')
            with self.assertRaisesRegex(ValueError, 'checksum differs'):
                api.answer(ROUTE, query(READY_AT), root, NOW)

    def test_stated_restricted_share_count_and_changed_totals_are_rejected(self):
        archived = json.loads((ROOT / REPORT).read_bytes())['funds']['510500']
        holdings = api.answer('holdings', query(READY_AT), ROOT, NOW)['funds']['510500']
        disclosed = archived['activeRestrictedPositions']
        changed = dict(archived, activeRestrictedPositions=dict(disclosed))
        changed['activeRestrictedPositions']['rows'] = [
            dict(disclosed['rows'][0], restrictedQuantityShares=1), *disclosed['rows'][1:],
        ]
        with self.assertRaisesRegex(ValueError, 'disagrees with the filing of 510500'):
            fund_restrictions('510500', changed, holdings)
        first = disclosed['rows'][0]
        changed['activeRestrictedPositions']['rows'] = [
            dict(first, holdingQuantityShares=first['holdingQuantityShares'] + 0.5), *disclosed['rows'][1:],
        ]
        with self.assertRaisesRegex(ValueError, 'disagrees with the filing of 510500'):
            fund_restrictions('510500', changed, holdings)
        changed['activeRestrictedPositions']['rows'] = disclosed['rows']
        changed['activeRestrictedPositions']['knownFairValueCny'] = '0.01'
        with self.assertRaisesRegex(ValueError, 'totals disagree'):
            fund_restrictions('510500', changed, holdings)

    def test_rejects_unknown_parameters_and_naive_or_future_observations(self):
        for target in (
            query(READY_AT, code='510500'), query(READY_AT, asOf='2026-12-13'),
            'observedAt=2026-12-12T05:00:00', query(NOW + timedelta(microseconds=1)),
        ):
            with self.subTest(target=target), self.assertRaises(InputError):
                api.answer(ROUTE, target, ROOT, NOW)
