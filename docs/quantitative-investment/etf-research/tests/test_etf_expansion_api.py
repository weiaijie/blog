"""The holdings page and Agent use the same cutoff, allocation and evidence."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import etf_expansion_api as api
from build_etf_nasdaq_pre_gap import opening_by_year
from interactive_backtest import InputError, encode
from etf_expansion_holdings import verified_fund_data
from etf_expansion_lookthrough import ASSESSMENT, NESTED_HK_READY, READY
from etf_expansion_qualifications import qualification_scope_summary

NOW = datetime(2026, 12, 11, 7, 30, tzinfo=timezone.utc)
DIRECT_HOLDINGS = 'reports/2026-12-12-hk-h1-full-direct-equity/results.json'
DIRECT_DOMESTIC_HOLDINGS = 'reports/2026-12-12-cn-h1-full-direct-equity/results.json'
DIRECT_US_HOLDINGS = 'reports/2026-12-12-us-h1-full-direct-equity/results.json'
DIRECT_AH_HOLDINGS = 'reports/2026-12-12-ah-interim-full-holdings/results.json'
NESTED_HK_HOLDINGS = 'reports/2026-12-12-hk-03088-interim-lookthrough/results.json'
NESTED_HK_SEPTEMBER = 'reports/2026-12-12-hk-03088-september-top10/workbench.json'
GOLD_HOLDINGS = 'reports/2026-12-12-518880-gold-asset-exposure/results.json'


class ExpansionApiTests(unittest.TestCase):
    def check_direct_holdings_release(self, route, archive, ready, added_fields=()):
        ready = datetime.fromisoformat(ready)
        now = ready + timedelta(minutes=1)
        previous = ready - timedelta(microseconds=1)
        sealed = json.loads((ROOT / archive).read_bytes())
        self.assertEqual(api.PATHS[api.PREFIX + route], route)

        for observed, day in ((previous, '2026-12-12'), (ready, '2026-12-11')):
            with self.subTest(route=route, observed=observed, asOf=day):
                query = urlencode(dict(asOf=day, observedAt=observed.isoformat()))
                result = api.answer(route, query, ROOT, now)
                expected = dict(status='not_yet_available', periodEnd=sealed['periodEnd'],
                                checkedAt=sealed['checkedAt'], scope=sealed['scope'],
                                asOf=day, observedAt=observed.isoformat())
                self.assertEqual(encode(result), encode(expected))

        result = api.answer(route, urlencode(dict(observedAt=ready.isoformat())), ROOT, now)
        added = {key: result[key] for key in added_fields}
        self.assertEqual(encode(result), encode(dict(
            sealed, **added, status='verified', asOf='2026-12-12', observedAt=ready.isoformat(),
        )))
        return result

    def test_government_bond_periods_use_review_clock_and_preserve_fixed_allocation(self):
        route = 'government-bonds-periods'
        archive = 'reports/2026-12-12-government-bonds-h1-scope/results.json'
        sealed = json.loads((ROOT / archive).read_bytes())
        ready = datetime.fromisoformat(sealed['checkedAt'])
        now = ready + timedelta(minutes=1)
        self.assertEqual(api.PATHS[api.PREFIX + route], route)
        for before in ((ready - timedelta(microseconds=1), '2026-12-12'), (ready, '2026-12-11'),
                       (ready, '2026-09-30')):
            observed, as_of = before
            early = api.answer(route, urlencode(dict(asOf=as_of, observedAt=observed.isoformat())), ROOT, now)
            self.assertEqual(early, dict(status='not_yet_available', periodEnd='2026-09-30',
                                        checkedAt=sealed['checkedAt'], scope=sealed['scope'],
                                        asOf=as_of, observedAt=observed.isoformat()))

        result = api.answer(route, urlencode(dict(observedAt=ready.isoformat())), ROOT, now)
        self.assertEqual(result, dict(sealed, periodEnd='2026-09-30', status='verified', asOf='2026-12-12',
                                      observedAt=ready.isoformat()))
        june, september = result['periods']
        self.assertEqual([item['periodEnd'] for item in result['periods']], ['2026-06-30', '2026-09-30'])
        self.assertEqual(result['weights'], {'510300': '0.50', '511010': '0.25', '511160': '0.125', '511130': '0.125'})
        for period in (june, september):
            self.assertEqual((period['securityRows'], period['namedIssueCount'], period['repeatedAcrossFundCount']),
                             (15, 13, 0))
            self.assertIsNone(period['fullCrossFundOverlap'])
        leading = june['issues'][0]
        self.assertEqual(leading['exchangeCode'], '019793')
        self.assertEqual(leading['interbankCode'], '250020')
        self.assertEqual(set(leading['byMarket']), {'SSE', 'CIBM'})
        self.assertEqual(set(leading['byFund']), {'511010'})
        self.assertEqual((D(leading['portfolioFraction']) * 100).quantize(D('0.00001')), D('10.35487'))
        self.assertIsNone(result['juneSameDayIndependentBondValuation'])
        with self.assertRaises(InputError):
            api.answer(route, 'weights=511010:1', ROOT, now)
        with TemporaryDirectory() as temp:
            path = Path(temp) / archive
            path.parent.mkdir(parents=True)
            path.write_bytes((ROOT / archive).read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'digest differs'):
                api.answer(route, '', Path(temp), now)

    def test_direct_ah_holdings_require_timed_and_official_issuer_evidence(self):
        route = 'holdings-direct-ah'
        result = self.check_direct_holdings_release(route, DIRECT_AH_HOLDINGS,
                                                    '2026-12-11T17:41:05.790116Z', ('issuerIdentities',))
        self.assertEqual(result['periodEnd'], '2026-06-30')
        self.assertEqual(result['scope'], 'verified_cross_market_issuers_in_official_interim_direct_holdings')
        self.assertIsNone(result['issuerUniverseCoverage'])
        self.assertIsNone(result['indirectExposure'])
        identities_path = (ROOT / DIRECT_AH_HOLDINGS).with_name('identities.json')
        identity_body = identities_path.read_bytes()
        self.assertEqual(sha256(identity_body).hexdigest(), result['identitySha256'])
        identities = json.loads(identity_body)
        self.assertEqual(identities['periodEnd'], result['periodEnd'])
        pairs = {(row['aCode'], row['hkCode']): row['source'] for row in identities['verified']}
        self.assertEqual(len(pairs), result['verifiedIdentityCount'])
        self.assertEqual(len(result['issuerIdentities']), len(pairs))
        for code, label in (('600941', '港股港币柜台'), ('688235', '香港普通股'), ('688981', '港股')):
            pair = result['issuerIdentities']['CNHK:' + code]
            source = identities['sources'][pairs[(code, pair['hkCode'])]]
            self.assertEqual(pair['aCode'], code)
            self.assertEqual(pair['hongKongClass'], label)
            self.assertEqual(pair['sourceUrl'], source['url'])
            self.assertEqual(pair['sourceSha256'], source['sha256'])
            self.assertEqual(pair['sourceReceivedAt'], source['receivedAt'])
        self.assertEqual([(row['aCode'], row['hkCode']) for row in result['excludedRelations']],
                         [('600050', '00762')])

        expected = {
            'mainland_300_hang_seng': (21, 0, '11.65454'),
            'mainland_300_hang_seng_tech': (4, 0, '5.87141'),
            'mainland_500_hang_seng': (1, 0, '0.38470'),
            'mainland_hong_kong': (1, 1, '1.58280'),
        }
        self.assertEqual(result['comparisons'].keys(), expected.keys())
        for key, (direct_count, prior_count, contribution) in expected.items():
            with self.subTest(comparison=key):
                record = result['comparisons'][key]
                direct = record['verifiedDirect']
                self.assertEqual(len(record['issuers']), direct_count)
                self.assertEqual(direct['issuerCount'], direct_count)
                self.assertEqual(record['priorBothLeading']['issuerCount'], prior_count)
                self.assertEqual((D(direct['contribution']) * 100).quantize(D('0.00001')), D(contribution))
                self.assertEqual(sum(D(row['portfolioFraction']) for row in record['issuers']), D(direct['contribution']))
                self.assertEqual(sum(D(row['matchedLowerFraction']) for row in record['issuers']),
                                 D(direct['matchedLowerContribution']))
                for row in record['issuers']:
                    funded = row['byFund']
                    a_code = next(code for code in funded if code in ('510300', '510500'))
                    hk_code = next(code for code in funded if code in ('159920', '513180'))
                    self.assertEqual(row['identitySource'], pairs[(funded[a_code]['security'], funded[hk_code]['security'])])
                    parts = [D(part['portfolioFraction']) for part in funded.values()]
                    self.assertEqual(sum(parts), D(row['portfolioFraction']))
                    self.assertEqual(min(parts), D(row['matchedLowerFraction']))

        new_enough = datetime(2026, 12, 12, 7, tzinfo=timezone.utc)
        for query in ('company=中国联通', 'weights=510300:0.5,159920:0.5'):
            with self.subTest(query=query), self.assertRaises(InputError):
                api.answer(route, query, ROOT, new_enough)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            evidence = root / DIRECT_AH_HOLDINGS
            evidence.parent.mkdir(parents=True)
            evidence.write_bytes((ROOT / DIRECT_AH_HOLDINGS).read_bytes())
            (root / api.AH_IDENTITIES).write_bytes(identity_body + b'\n')
            before = api.answer(route, 'asOf=2026-12-11', root, new_enough)
            self.assertNotIn('issuerIdentities', before)
            with self.assertRaisesRegex(ValueError, 'digest differs'):
                api.answer(route, '', root, new_enough)

    def test_gold_holdings_separate_market_value_book_net_and_unknown_lease_balance(self):
        result = self.check_direct_holdings_release('holdings-gold', GOLD_HOLDINGS,
                                                    '2026-12-11T19:36:28.691486+00:00')
        self.assertEqual(result['code'], '518880')
        june, september = (result['periods'][day] for day in ('2026-06-30', '2026-09-30'))
        self.assertEqual((june['netAssetsCny'], september['netAssetsCny']),
                         ('86208039412.35', '102615562842.83'))
        self.assertEqual((june['spot']['fairValueCny'], september['spot']['fairValueCny']),
                         ('85848073988.40', '102395045134.80'))
        deferred = june['deferredContract']
        self.assertEqual((deferred['positionSide'], deferred['reportedPositionQuantity'],
                          deferred['marketValueCny']), ('long', '389000.00', '338752870.00'))
        self.assertEqual(deferred['fairValueChangeCny'], '60586546.69')
        self.assertEqual(deferred['offsettableFuturesReceiptsCny'], '60586546.69')
        self.assertEqual(june['derivativeAccounting']['carryingNetCny'], '0.00')
        self.assertEqual(june['spotPlusSignedDeferredMarketValueCny'], '86186826858.40')
        self.assertEqual(september['derivativeAccounting']['printedAmount'], '-')
        self.assertIsNone(september['deferredContract'])
        self.assertIsNone(september['spotPlusSignedDeferredMarketValueCny'])
        self.assertEqual(june['goldLeasing']['periodRegistrationFeeCny'], '59200.00')
        self.assertIsNone(september['goldLeasing']['periodRegistrationFeeCny'])
        for period in (june, september):
            self.assertIsNone(period['goldLeasing']['periodEndLeasedOutAmountCny'])
            self.assertIsNone(period['goldLeasing']['periodEndLeasedOutQuantity'])
            self.assertIsNone(period['goldLeasing']['counterparties'])

    def test_direct_holdings_respect_cutoff_and_preserve_interim_scope(self):
        result = self.check_direct_holdings_release('holdings-direct', DIRECT_HOLDINGS,
                                                    '2026-12-11T16:15:04.578087Z')
        self.assertEqual(result['periodEnd'], '2026-06-30')
        self.assertEqual(result['scope'], 'all_direct_hong_kong_share_rows_of_two_disclosed_interim_fund_portfolios')

        for code, count, amount in (('159920', 93, '8106049244.23'), ('513180', 31, '40606919832.59')):
            with self.subTest(fund=code):
                fund = result['funds'][code]
                self.assertEqual((fund['market'], fund['directEquityCount'], len(fund['rows'])), ('HK', count, count))
                self.assertEqual(fund['marketTableFairValueCny'], amount)
                self.assertEqual(sum(D(row['fairValueCny']) for row in fund['rows']), D(amount))
                self.assertNotIn('03088', {row['code'] for row in fund['rows']})
                self.assertIsNone(fund['source']['firstPublishedAt'])
                self.assertIsNone(fund['source']['receivedAt'])
        bank = next(row for row in result['funds']['159920']['rows'] if row['code'] == '00939')
        self.assertEqual(bank['fairValueCny'], '420520123.29')
        portfolio = result['portfolio']
        self.assertEqual(portfolio['weights'], {'159920': '0.25', '513180': '0.25', '511010': '0.50'})
        self.assertEqual((portfolio['repeatedSecurityCount'], portfolio['priorTopHoldingsRepeatedCount']), (19, 4))
        self.assertEqual(len(portfolio['repeatedSecurities']), 19)
        self.assertEqual((D(portfolio['repeatedKnownExposure']) * 100).quantize(D('0.00000001')),
                         D('28.30189939'))
        self.assertIsNone(portfolio['nestedFundLookthrough'])

    def test_direct_holdings_domestic_distinguish_index_and_active_positions(self):
        result = self.check_direct_holdings_release('holdings-direct-domestic', DIRECT_DOMESTIC_HOLDINGS,
                                                    '2026-12-11T16:42:25.529758Z')
        self.assertEqual((result['periodEnd'], result['scope']),
                         ('2026-06-30', 'official_interim_domestic_direct_equity_by_investment_role'))
        expected = {
            '510300': (300, 39, '91003211192.29', '0.00'),
            '510500': (500, 35, '36230274854.26', '271125.20'),
            '512100': (1000, 34, '10401909232.29', '1271179.29'),
            '510880': (50, 6, '22100821608.54', '0.00'),
        }
        self.assertEqual(set(result['funds']), set(expected))
        for code, (index_rows, active_rows, security_value, difference) in expected.items():
            with self.subTest(fund=code):
                fund = result['funds'][code]
                groups = fund['equitySections']
                self.assertEqual((groups['index']['rows'], groups['active']['rows']), (index_rows, active_rows))
                self.assertEqual(fund['allDisclosedStockFairValueCny'], security_value)
                self.assertEqual(fund['assetTableMinusSecurityRowsCny'], difference)
                self.assertEqual(D(fund['assetTableStockFairValueCny']) - D(security_value), D(difference))
                self.assertEqual(fund['assetTableIncludesRefundableSubstitutionValuation'], D(difference) > 0)
        portfolio = result['portfolio']
        self.assertEqual(portfolio['weights'], {'510300': '0.25', '510500': '0.25', '511010': '0.50'})
        self.assertEqual(portfolio['indexOnly']['rows'], [])
        self.assertEqual(portfolio['indexOnly']['count'], 0)
        overlap = portfolio['allNamedEquity']
        self.assertEqual((overlap['count'], overlap['bothActiveCount'], len(overlap['rows'])), (32, 31, 32))
        cross_role = next(row for row in overlap['rows'] if row['code'] == '601112')
        self.assertEqual(cross_role['byFund']['510300']['fairValueByRole'], {'active': '13632.25'})
        self.assertEqual(cross_role['byFund']['510500']['fairValueByRole'], {'index': '9970858.25'})

    def test_direct_holdings_us_reconcile_securities_and_confirmed_share_classes(self):
        result = self.check_direct_holdings_release('holdings-direct-us', DIRECT_US_HOLDINGS,
                                                    '2026-12-11T16:52:05.604330Z')
        self.assertEqual((result['periodEnd'], result['scope']),
                         ('2026-06-30', 'all_direct_us_market_equity_rows_of_two_disclosed_interim_fund_portfolios'))
        self.assertEqual(set(result['funds']), {'513500', '513100'})
        for code, count, amount, nav in (('513500', 500, '22998930462.18', '23999003872.62'),
                                         ('513100', 102, '17686928778.66', '19468268721.53')):
            with self.subTest(fund=code):
                fund = result['funds'][code]
                self.assertEqual((fund['market'], fund['directEquityCount'], len(fund['rows'])), ('US', count, count))
                self.assertEqual((fund['marketTableFairValueCny'], fund['netAssetsCny']), (amount, nav))
                self.assertEqual(sum(D(row['fairValueCny']) for row in fund['rows']), D(amount))
                self.assertIsNone(fund['source']['firstPublishedAt'])
                self.assertIsNone(fund['source']['receivedAt'])
        nasdaq = {row['code']: row['fairValueCny'] for row in result['funds']['513100']['rows']}
        self.assertEqual(nasdaq['GOOGL'], '577941386.95')
        self.assertEqual(nasdaq['GOOG'], '535303220.36')
        portfolio = result['portfolio']
        self.assertEqual(portfolio['weights'], {'513500': '0.25', '513100': '0.25', '511010': '0.50'})
        self.assertEqual((portfolio['repeatedSecurityCount'], portfolio['priorTopHoldingsRepeatedCount'],
                          portfolio['priorTopHoldingsIssuerCount']), (88, 9, 8))
        self.assertEqual(len(portfolio['repeatedSecurities']), 88)
        self.assertEqual(D(portfolio['repeatedKnownExposure']).quantize(D('0.0000000001')), D('0.3483243439'))
        self.assertEqual(D(portfolio['matchedLowerExposure']).quantize(D('0.0000000001')), D('0.1287154149'))
        alphabet = portfolio['confirmedIssuerExample']
        self.assertEqual(alphabet['id'], 'US:Alphabet')
        self.assertEqual(set(alphabet['bySecurity']), {'GOOGL', 'GOOG'})
        self.assertEqual(sum(map(D, alphabet['bySecurity'].values())), D(alphabet['portfolioFraction']))
        for key in ('portfolioCompositionFile', 'officialIndexWeights', 'indirectHoldings'):
            self.assertIsNone(portfolio[key])

    def test_nested_hong_kong_holdings_reconcile_interim_only(self):
        result = self.check_direct_holdings_release('holdings-nested-hk', NESTED_HK_HOLDINGS,
                                                    '2026-12-11T17:41:08.130738Z')
        self.assertEqual((result['periodEnd'], result['scope']),
                         ('2026-06-30', 'june_parent_etf_513180_with_03088_lookthrough'))
        fund = result['fund']
        rows = fund['rows']
        self.assertEqual((fund['code'], fund['listedEquityCount'], len({row['code'] for row in rows})),
                         ('03088', 30, 30))
        self.assertEqual(fund['netAssetsHkd'], 1007877803)
        self.assertEqual(fund['listedEquityFairValueHkd'], 1002024307)
        self.assertEqual(sum(row['fairValueHkd'] for row in rows), fund['listedEquityFairValueHkd'])
        self.assertEqual(fund['netAssetsHkd'] - fund['listedEquityFairValueHkd'], 5853496)
        source = result['source']
        self.assertEqual((source['currency'], source['sha256']),
                         ('HKD', '383645ce2c212ee03de9151e25a160b3b50f3c40efe75dd7acf6d46bdc3aeb64'))
        portfolio = result['portfolio']
        self.assertEqual(portfolio['weights'], {'159920': '0.25', '513180': '0.25', '511010': '0.50'})
        self.assertEqual(portfolio['parentFundHoldingFairValueCny'], '158701456.00')
        self.assertEqual(portfolio['repeatedSecuritiesCount'], 19)
        self.assertEqual(D(portfolio['portfolioFractionThroughListedEquities']).quantize(D('0.0000000001')),
                         D('0.0009482917'))
        self.assertAlmostEqual(sum(D(row['nestedPortfolioContribution']) for row in rows),
                               D(portfolio['portfolioFractionThroughListedEquities']), delta=D('1e-27'))
        self.assertAlmostEqual(D(portfolio['portfolioFractionThroughListedEquities']) +
                               D(portfolio['residualParentFundPortfolioFraction']),
                               D(portfolio['holdingPortfolioFraction']), delta=D('1e-27'))
        self.assertEqual(result['september'], dict(periodEnd='2026-09-30', verifiedNestedPositions=None,
                                                  status='awaiting_same_date_fund_source'))

    def test_nested_hong_kong_september_holdings_admit_the_published_partial_scope(self):
        ready = '2026-12-11T18:01:52.565154+00:00'
        result = self.check_direct_holdings_release('holdings-nested-hk-september', NESTED_HK_SEPTEMBER, ready)
        self.assertEqual((result['periodEnd'], result['scope']),
                         ('2026-09-30', 'fund_disclosed_top_ten_and_sector_allocation'))
        self.assertIsNone(result['fullHoldings'])
        self.assertIsNone(result['independentIndexWeights'])
        report = (ROOT / NESTED_HK_SEPTEMBER).parent
        source_bytes = (report / 'source.json').read_bytes()
        results_bytes = (report / 'results.json').read_bytes()
        source = json.loads(source_bytes)
        results = json.loads(results_bytes)
        self.assertEqual({field: result[field] for field in results}, results)
        self.assertEqual(result['source'], dict(
            sourceSha256=sha256(source_bytes).hexdigest(), resultsSha256=sha256(results_bytes).hexdigest(),
            holdingsPage=2, issuerCatalogPublicationTime=None, filings=source['filings'],
        ))
        self.assertEqual(result['source']['filings']['english']['sha256'],
                         '93b0a119ae3003bdcc2fd73f3317ed6370839bbd5240af497a128c0051b5b4fd')
        self.assertEqual(result['source']['filings']['traditionalChinese']['sha256'],
                         '52af633a1907c64297c3c3b39c2312b2dcbb8a5fb4c7f31ffc03fe074f7689af')
        self.assertEqual(len({row['codeIn513180'] for row in result['companies']}), 10)
        self.assertEqual(sum(D(row['fundPercent']) for row in result['companies']), D('73.01'))
        self.assertEqual(D(result['reportedTopTenPortfolioPercent']).quantize(D('0.000001')), D('0.070981'))
        self.assertEqual(result['sectorPercentAsPrinted'], source['sectorPercentAsPrinted'])
        self.assertEqual(sum(map(D, result['sectorPercentAsPrinted'].values())), D('99.99'))

        june = json.loads((ROOT / NESTED_HK_HOLDINGS).read_bytes())
        release = datetime.fromisoformat(ready)
        for observed in (release - timedelta(microseconds=1), release, release + timedelta(microseconds=1)):
            with self.subTest(june_observed=observed):
                self.assertEqual(api.answer('holdings-nested-hk', '', ROOT, observed),
                                 dict(june, status='verified', asOf='2026-12-12', observedAt=observed.isoformat()))

    def test_direct_holdings_reject_unsupported_parameters_and_changed_evidence(self):
        now = datetime(2026, 12, 11, 17, tzinfo=timezone.utc)
        for route, evidence in (('holdings-direct', DIRECT_HOLDINGS),
                                ('holdings-direct-domestic', DIRECT_DOMESTIC_HOLDINGS),
                                ('holdings-direct-us', DIRECT_US_HOLDINGS),
                                ('holdings-nested-hk', NESTED_HK_HOLDINGS),
                                ('holdings-nested-hk-september', NESTED_HK_SEPTEMBER)):
            for query in ('weights=511010:1', 'asOf=2026-12-12&asOf=2026-12-12', 'asOf=2026-12-13',
                          'observedAt=2026-12-11T16:15:04Z&observedAt=2026-12-11T16:15:04Z',
                          'observedAt=2026-12-11T17:00:00.000001Z'):
                with self.subTest(route=route, query=query), self.assertRaises(InputError):
                    api.answer(route, query, ROOT, now)

            with self.subTest(route=route), TemporaryDirectory() as tmp:
                root = Path(tmp)
                archive = root / evidence
                archive.parent.mkdir(parents=True)
                archive.write_bytes((ROOT / evidence).read_bytes() + b' ')
                with self.assertRaisesRegex(ValueError, 'digest'):
                    api.answer(route, '', root, now)

    def test_holdings_change_preserves_common_scope_and_unlisted_sides(self):
        study = api.answer('holdings-change', '', ROOT, NOW)
        self.assertEqual(study['scope'], 'disclosed_primary_position_snapshots')
        self.assertEqual((study['junePeriodEnd'], study['septemberPeriodEnd']), ('2026-06-30', '2026-09-30'))
        self.assertEqual((len(study['funds']), len(study['portfolios'])), (12, 5))
        for code, fund in study['funds'].items():
            with self.subTest(fund=code):
                for period, coverage in (('june', 'juneCoverage'), ('september', 'septemberCoverage')):
                    covered = sum(D(row[period]['navFraction']) for row in fund['rows'] if row[period])
                    self.assertAlmostEqual(covered, D(fund[coverage]), delta=D('1e-25'))
                for row in fund['rows']:
                    if row['june'] and row['september']:
                        self.assertEqual(D(row['change']),
                                         D(row['september']['navFraction']) - D(row['june']['navFraction']))
                    else:
                        self.assertIsNone(row['change'])
        issue = next(row for row in study['funds']['511010']['rows']
                     if row['id'] == 'GB:2026年记账式附息（八期）国债')
        self.assertEqual(set(issue['june']['codes']), {'019834', '260008'})
        self.assertEqual(set(issue['september']['codes']), {'019834', '260008'})
        alias, = study['portfolios']['mainland_hong_kong']['repeated']
        self.assertEqual(alias['id'], 'AH:688347')
        self.assertEqual(sum(map(D, alias['june']['byFund'].values())), D(alias['june']['navFraction']))
        self.assertIsNone(alias['september'])
        self.assertIsNone(alias['change'])
        with self.assertRaises(InputError):
            api.answer('holdings-change', 'observedAt=2026-06-30T00:00:00Z', ROOT, NOW)

    def test_pre_gap_nasdaq_retains_two_distinct_anniversary_replays(self):
        scope = api.answer('nasdaq-pre-gap', '', ROOT, NOW)
        self.assertEqual((scope['firstSession'], scope['lastSession'], scope['sessionCount']),
                         ('2023-01-03', '2025-04-03', 544))
        self.assertEqual(scope['globalHistory'], 'blocked')
        self.assertIn('nasdaq_100', api.answer('comparisons', '', ROOT, NOW)['waiting'])
        for years, count in (('1', 303), ('2', 60)):
            with self.subTest(years=years):
                periods = scope['comparison']['periods']
                candidate, reference = (periods[side][years] for side in ('candidate', 'reference'))
                self.assertEqual((candidate['count'], reference['count']), (count, count))
                replay = api.answer('nasdaq-pre-gap-worst', 'years=' + years, ROOT, NOW)
                self.assertEqual((replay['start'], replay['end']), (candidate['worstStart'], candidate['worstEnd']))
                self.assertEqual(D(replay['summary']['candidate']['pnl']), D(str(candidate['worstPnl'])))
                self.assertEqual([row['date'] for row in replay['lines']['candidate']],
                                 [row['date'] for row in replay['lines']['reference']])
        for invalid in ('', 'years=3', 'years=1&years=2'):
            with self.subTest(invalid=invalid), self.assertRaises(InputError):
                api.answer('nasdaq-pre-gap-worst', invalid, ROOT, NOW)

    def test_two_year_order_is_outside_the_one_year_count(self):
        first, second, third = (date(year, 1, 3) for year in (2023, 2024, 2025))

        def play(sessions):
            orders = [] if sessions[0] != first else [
                {'day': third, 'signal': second, 'reason': 'opening_halt', 'filled': 0},
            ]
            return [], orders

        measured = opening_by_year(play, (first, second, third))
        self.assertEqual(measured[1]['blockedOrders'], 0)
        self.assertEqual(measured[2]['ordersBySession'], {str(third): 1})

    def test_nasdaq_scope_keeps_full_history_blocked_and_worst_window_matched(self):
        scope = api.answer('nasdaq-scope', '', ROOT, NOW)
        worst = api.answer('nasdaq-scope-worst', '', ROOT, NOW)
        candidate = scope['comparison']['periods']['candidate']
        self.assertEqual((scope['admission'], scope['globalHistory']), ('qualified_scope', 'blocked'))
        self.assertIn('nasdaq_100', api.answer('comparisons', '', ROOT, NOW)['waiting'])
        self.assertEqual((scope['sessionCount'], candidate['1']['count'], candidate['2']['count']), (409, 167, 0))
        self.assertEqual((worst['start'], worst['end']), (candidate['1']['worstStart'], candidate['1']['worstEnd']))
        self.assertEqual([day['date'] for day in worst['lines']['candidate']],
                         [day['date'] for day in worst['lines']['reference']])
        self.assertEqual(D(worst['summary']['candidate']['pnl']), D(str(candidate['1']['worstPnl'])))
        self.assertEqual(scope['opening']['blockedOrders'], sum(scope['opening']['ordersBySession'].values()))
        with self.assertRaises(InputError):
            api.answer('nasdaq-scope-worst', 'years=2', ROOT, NOW)

    def test_government_issue_prices_and_per_code_contributions_reconcile(self):
        now = datetime.fromisoformat('2026-12-11T21:00:00+08:00')
        result = api.answer('government-bonds', '', ROOT, now)
        self.assertEqual(result['status'], 'verified')
        self.assertEqual(result['periodEnd'], '2026-09-30')
        sample = result['portfolios']['government_duration']
        self.assertEqual(len(sample['issues']), 13)
        self.assertEqual(len({row['isin'] for row in sample['issues']}), 13)
        self.assertTrue(all(row['isin'] and row['interbankValuation'] for row in sample['issues']))
        self.assertIsNone(sample['actualDurationYears'])
        self.assertAlmostEqual(sample['governmentPortfolioFraction'],
                               sample['namedPortfolioFraction']+sample['unknownGovernmentPortfolioFraction'],
                               delta=D('1e-24'))
        self.assertAlmostEqual(sample['namedPortfolioFraction'],sample['durationCoveredPortfolioFraction'],delta=D('1e-24'))
        self.assertEqual(sample['parallel1bpLossCnyPer100k'].quantize(D('0.01')),D('36.79'))
        self.assertEqual(sample['weightedRemainingYears'].quantize(D('0.0001')),D('11.2560'))
        issue = next(row for row in sample['issues'] if row['interbankCode']=='260015')
        self.assertEqual(issue['isin'],'CND1000BFS91')
        lines = issue['byFund']['511010']['positions']
        self.assertEqual({line['code'] for line in lines},{'019848','260015'})
        self.assertEqual(sum(line['portfolioFraction'] for line in lines),issue['portfolioFraction'])

    def test_government_issue_enrichment_is_cutoff_aware_and_supports_custom_weights(self):
        now = datetime.fromisoformat('2026-12-11T21:00:00+08:00')
        early = api.answer('government-bonds','observedAt=2026-12-11T12:57:23.451384Z',ROOT,now)
        sample = early['portfolios']['government_duration']
        self.assertTrue(all(row['isin'] is None for row in sample['issues']))
        self.assertEqual(sample['durationCoveredPortfolioFraction'],D(0))
        self.assertIsNone(sample['coveredModifiedDurationYears'])
        custom = api.answer('government-bonds','weights=511160:0.25,511010:0.5,511130:0.25',ROOT,now)
        p = custom['portfolios']['requested']
        self.assertEqual(len(p['issues']),13)
        self.assertEqual(p['parallel1bpLossCnyPer100k'].quantize(D('0.01')),D('73.58'))
        self.assertEqual(p['namedPortfolioFraction'].quantize(D('0.000001')),D('0.820707'))
        empty = api.answer('government-bonds','weights=518880:1',ROOT,now)['portfolios']['requested']
        self.assertEqual(empty['issues'],[])
        self.assertIsNone(empty['weightedRemainingYears'])
        self.assertIsNone(empty['namedGovernmentCoverage'])

    def test_cross_border_clocks_keep_close_references_and_evening_nav_separate(self):
        current = datetime.fromisoformat('2026-12-11T20:22:00+08:00')
        def rows_at(cutoff):
            report = api.answer('cross-border-timing', 'observedAt=' + cutoff, ROOT, current)
            return {(row['code'], row['tradingDay']):row for row in report['rows']}

        self.assertEqual(rows_at('2026-12-11T11:32:33Z'), {})
        self.assertEqual(len(rows_at('2026-12-11T11:32:34Z')), 4)
        before = rows_at('2026-12-11T12:20:29.777353Z')
        after_hk = rows_at('2026-12-11T12:20:29.777354Z')
        self.assertIsNone(before['159920', '2026-12-11']['sameValuationNav'])
        self.assertIsNone(after_hk['513100', '2026-12-10']['sameValuationNav'])
        after = rows_at('2026-12-11T12:21:11.094765Z')
        self.assertEqual(len(after), 8)
        hs = after['159920', '2026-12-11']
        self.assertEqual(hs['minuteIopv']['gapPct'], '-0.076570')
        self.assertIsNone(hs['minuteIopv']['disseminatedAt'])
        self.assertEqual(hs['sameValuationNav']['gapPct'], '-0.586577')
        self.assertTrue(hs['sameValuationNav']['independentMatch'])
        self.assertEqual(after['513180', '2026-12-11']['sameValuationNav']['gapPct'], '-0.763359')
        self.assertEqual(after['513100', '2026-12-10']['sameValuationNav']['valueCny'], '1.7352')
        self.assertIsNone(after['513500', '2026-12-11']['sameValuationNav'])
        self.assertTrue(all(row['closingNavPremiumPct'] is None and row['navKnownAtClose'] is None
                            for row in after.values()))
        self.assertTrue(all((ROOT / source['path']).is_file()
                            for source in api.answer('cross-border-timing', '', ROOT, current)['sources']))
        fx = api.answer('cross-border-timing', '', ROOT, current)['fxRows']
        hkd = [rate for rate in fx if rate['currency'] == 'HKD' and rate['day'] == '2026-12-11']
        self.assertEqual([rate['cnyPerUnit'] for rate in hkd], ['0.85653', '0.85264', '0.85287'])
        self.assertTrue(all('publishedAt' not in rate for rate in fx))
        with self.assertRaises(InputError):
            api.answer('cross-border-timing', 'observedAt=2026-12-12T00:00:00Z', ROOT, current)

    def test_cross_border_price_change_reconciles_without_advancing_nav_clock(self):
        current = datetime.fromisoformat('2026-12-11T20:22:00+08:00')
        prior = api.answer('cross-border-timing', 'observedAt=2026-12-11T12:20:29.777353Z', ROOT, current)
        self.assertTrue(all(row['status'] == 'missing_same_day_nav' for row in prior['changes']))
        self.assertTrue(all(row['navDrivenChangeCny'] is None for row in prior['changes']))
        current_report = api.answer('cross-border-timing', '', ROOT, current)
        rows = {row['code']: row for row in current_report['changes']}
        self.assertEqual(len(rows), 4)
        for code, price, nav, ratio in (('159920', '-0.015000', '-0.011547', '-0.003453'),
                                        ('513180', '-0.002000', '0.001494', '-0.003494')):
            with self.subTest(code=code):
                row = rows[code]
                self.assertEqual(row['status'], 'available')
                self.assertEqual(row['marketPriceChangeCny'], price)
                self.assertEqual(row['navDrivenChangeCny'], nav)
                self.assertEqual(row['premiumDrivenChangeCny'], ratio)
                self.assertEqual(D(nav) + D(ratio), D(price))
                self.assertEqual(row['reconciliationErrorCny'], '0.000000')
                self.assertEqual(row['marketFx1500ReturnPct'], '0.088040')
        for code in ('513500', '513100'):
            row = rows[code]
            self.assertEqual(row['status'], 'missing_same_day_nav')
            self.assertEqual(row['missingNavDates'], ['2026-12-11'])
            self.assertIsNone(row['premiumDrivenChangeCny'])
            self.assertEqual(row['marketFx1500ReturnPct'], '0.094441')

    def test_regulatory_nav_recheck_is_visible_only_after_verified_receipt(self):
        def at(cutoff):
            now = datetime.fromisoformat('2026-12-11T22:00:00+08:00')
            report = api.answer('cross-border-timing', 'observedAt=' + cutoff, ROOT, now)
            return {(row['code'], row['tradingDay']): row for row in report['rows']}

        earlier = at('2026-12-11T13:44:05.445676Z')
        later = at('2026-12-11T13:44:05.445677Z')
        key = ('513500', '2026-12-10')
        original = dict(later[key]['sameValuationNav'])
        control = original.pop('regulatoryCrossCheck')
        self.assertEqual(earlier[key]['sameValuationNav'], original)
        self.assertEqual(control['valueCny'], '2.2338')
        self.assertEqual(control['observedAt'], '2026-12-11T13:41:51.223956+00:00')
        self.assertTrue((ROOT / control['sourcePath']).exists())
        self.assertTrue(all(later[code, '2026-12-11']['sameValuationNav'] is None
                            for code in ('513500', '513100')))
        self.assertTrue(all(row['navKnownAtClose'] is None for row in later.values()))

    def test_candidate_qualifications_keep_history_fees_tracking_and_execution_distinct(self):
        report = api.answer('qualifications', '', ROOT, NOW)
        self.assertEqual(api.PATHS[api.PREFIX + 'qualifications'], 'qualifications')
        self.assertEqual(report['asOf'], '2026-12-10')
        self.assertEqual(report['counts'], dict(baseline=4, admitted=7, blocked=1, unreviewed=0))
        rows = {row['code']: row for row in report['rows']}
        self.assertEqual(len(rows), 12)
        candidates = {code: row for code, row in rows.items() if row['status'] != 'baseline'}
        published = api.answer('comparisons', '', ROOT, NOW)
        self.assertEqual({row['pairId'] for row in candidates.values() if row['status'] == 'admitted'},
                         {row['name'] for row in published['comparisons']})
        for code, row in candidates.items():
            with self.subTest(code=code):
                gates = {gate['label']: gate for gate in row['gates']}
                self.assertEqual(gates['流动性']['status'], 'verified')
                self.assertEqual(gates['流动性']['evidence']['thresholdCny'], '10000000')
                tracking = gates['跟踪表现']['evidence']
                self.assertEqual(tracking['reportPeriodEnd'], '2026-09-30')
                self.assertEqual(D(tracking['fundReturnPct']) - D(tracking['benchmarkReturnPct']), D(tracking['gapPp']))
                self.assertIsNone(tracking['measuredAnnualizedErrorPct'])
                daily_expected = {'510500': '0.504578', '512100': '0.480118', '510880': '0.859177',
                                  '511160': '0.088358', '518880': '0.075919', '513100': '0.150834',
                                  '513180': '0.827491'}.get(code)
                sample = tracking['independentDailySample']
                if daily_expected:
                    self.assertEqual(gates['跟踪表现']['status'], 'verified')
                    self.assertEqual(sample['annualizedTrackingErrorPct'], daily_expected)
                    self.assertEqual((sample['through'], sample['returns']), ('2026-06-30', 116))
                    self.assertTrue(sample['matchedInterimDisclosure'])
                    self.assertIsNone(tracking['independentDailyBlocker'])
                else:
                    self.assertEqual(gates['跟踪表现']['status'], 'unknown')
                    self.assertIsNone(sample)
                    self.assertIsNone(tracking['independentDailyBlocker']['annualizedTrackingErrorPct'])
                periods = tracking['managerReports']
                self.assertEqual({key: value['periodEnd'] for key, value in periods.items()},
                                 {'annual2025': '2025-12-31', 'interim2026': '2026-06-30'})
                for evidence in periods.values():
                    self.assertEqual(D(evidence['netValueReturnPct']) - D(evidence['benchmarkReturnPct']),
                                     D(evidence['differencePp']))
                    self.assertIsNone(evidence['reportedAnnualizedError'])
                self.assertEqual(periods['annual2025']['reportedDailyError'],
                                 {'page': 14, 'meanAbsoluteDeviationPct': '0.029', 'trackingErrorPct': '0.059'}
                                 if code == '510880' else None)
                self.assertIsNone(periods['interim2026']['reportedDailyError'])
                self.assertFalse(gates['停复牌与执行']['evidence']['independentlyCompleteHistoricalHaltCensus'])
                self.assertTrue(all((ROOT / source['path']).is_file() for source in row['sources']))
        short = rows['511160']
        self.assertEqual(short['windowCounts'], {'1': 226, '2': 0})
        self.assertEqual(short['from'], '2025-01-06')
        block = rows['513100']
        self.assertEqual(block['status'], 'blocked')
        self.assertNotIn('pairId', block)
        self.assertNotIn('windowCounts', block)
        gates = {gate['label']: gate for gate in block['gates']}
        history = gates['日线与量额']
        self.assertEqual(history['status'], 'blocked')
        detail = history['evidence']['amountDiscrepancy']
        self.assertEqual(D(detail['sseMinusImpliedCny']), D('-0.40'))
        self.assertIsNone(detail['authoritativeFinePrecisionAmountCny'])
        self.assertIsNone(detail['publicApiIntegerConversionRule'])
        self.assertEqual(detail['independentPrecisionCrossCheck'], dict(
            source='FtShare', amountCny='474276266.4000', distinctProviders=1,
            nearestWholeYuanMatches=13, truncationMatches=7, sampleCount=13,
        ))
        review = gates['公告、分红和折算']
        self.assertEqual(review['status'], 'verified')
        self.assertIn('全段模拟待准入', review['detail'])
        self.assertEqual(review['evidence'], dict(
            reviewedFrom='2023-12-11', reviewedThrough='2026-12-10',
            officialCatalogRows=715, officialDividends=0, bookedDividends=None, prelistingConversion=None,
            goldPrimaryMarketEvent=None, replayBookingStatus='awaiting_full_history_admission',
        ))
        paths = {source['path'] for source in block['sources']}
        self.assertIn('reports/2026-12-12-513100-source-precision/verification.json', paths)
        self.assertIn('reports/2026-12-12-matched-window-dependence/README.md', paths)
        self.assertTrue(all((ROOT / path).is_file() for path in paths))
        with self.assertRaises(InputError):
            api.answer('qualifications', 'asOf=2026-12-01', ROOT, NOW)

    def test_qualification_scope_counts_only_published_history_toward_minimum(self):
        report = api.answer('qualifications', '', ROOT, NOW)
        candidates = [row for row in report['rows'] if row['status'] != 'baseline']
        codes = ['510500', '512100', '510880', '513180', '513100', '511160', '511130', '518880']
        self.assertEqual([row['code'] for row in candidates], codes)
        self.assertEqual(report['scopeSummary'], dict(
            candidateCount=8,
            minimumAdmittedAdditions=4,
            historicalAdmitted=['510500', '512100', '510880', '513180', '511160', '511130', '518880'],
            historicalMinimumMet=True,
            dailyTrackingVerified=['510500', '512100', '510880', '513180', '513100', '511160', '518880'],
            historicalAndDailyTracking=['510500', '512100', '510880', '513180', '511160', '518880'],
            oneAndTwoYears=['510500', '512100', '510880', '513180', '511130', '518880'],
            oneAndTwoYearsAndDailyTracking=['510500', '512100', '510880', '513180', '518880'],
            officialRegisterAligned=codes,
            independentIntradayVerified=[],
            independentIntradayUnknown=codes,
        ))
        self.assertTrue(qualification_scope_summary(candidates, 7)['historicalMinimumMet'])
        self.assertFalse(qualification_scope_summary(candidates, 8)['historicalMinimumMet'])

    def test_holdings_match_sealed_report_and_custom_allocation(self):
        report = api.answer('holdings', 'asOf=2026-12-11', ROOT, NOW)
        archived = json.loads((ROOT/'reports/2026-12-11-etf-holdings-pilot/holdings.json').read_bytes())
        self.assertEqual(json.loads(encode(report)), archived)
        query = 'asOf=2026-12-11&weights=513500:0.25,513100:0.25,511010:0.5'
        custom = api.answer('holdings', query, ROOT, NOW)['portfolios']['requested']
        portfolio = report['portfolios']['us_equity']
        self.assertEqual(custom, portfolio)
        self.assertEqual(len(custom['repeated_across_funds']), 9)
        self.assertEqual(
            custom['direct_positions']['US:NVDA']['portfolio_fraction'].quantize(D('0.000001')),
            D('0.039158'),
        )

    def test_holdings_observation_cutoff_matches_lookthrough_readback(self):
        weights = 'weights=513100:0.25,511010:0.75'
        with patch('etf_expansion_holdings.verified_fund_data',
                   side_effect=AssertionError('Quarter evidence was loaded before it was available')):
            for query in ('observedAt=2026-12-11T11:03:07.034381Z',
                          'asOf=2026-12-10&observedAt=2026-12-11T11:03:07.034382Z',
                          'asOf=2026-10-28&observedAt=2026-10-28T12:00:00%2B08:00'):
                with self.subTest(query=query):
                    pending = api.answer('holdings', query + '&' + weights, ROOT, READY)
                    self.assertEqual(pending['status'], 'not_yet_available')
                    self.assertEqual((pending['funds'], pending['portfolios']), ({}, {}))
                    self.assertEqual(pending['readyAt'], READY.isoformat())

        as_of = 'asOf=2026-12-11&' + weights
        legacy = api.answer('holdings', as_of, ROOT, READY)
        observed = api.answer('holdings', as_of + '&observedAt=2026-12-11T19:03:07.034382%2B08:00', ROOT, READY)
        self.assertEqual(observed['status'], 'verified_fund_disclosures')
        self.assertEqual(observed['observedAt'], observed['readyAt'])
        self.assertEqual(len(observed['funds']), 12)
        self.assertEqual(observed['portfolios'], legacy['portfolios'])
        for code, fund in observed['funds'].items():
            with self.subTest(code=code):
                source = fund['source']
                self.assertEqual(source['sha256'], legacy['funds'][code]['source']['sha256'])
                self.assertEqual(source['requested_at'], legacy['funds'][code]['source']['captured_at_utc'])
                self.assertIsNone(source['received_at'])
        self.assertEqual(datetime.fromisoformat(observed['funds']['513100']['source']['requested_at']),
                         datetime.fromisoformat('2026-12-11T07:06:16.865623Z'))
        self.assertNotIn('received_at', legacy['funds']['513100']['source'])

    def test_lookthrough_reconciles_archived_market_issuer_and_portfolio_values(self):
        query = 'asOf=2026-12-11&observedAt=2026-12-11T11:03:07.034382Z'
        value = api.answer('lookthrough', query, ROOT, READY)
        self.assertEqual(value['status'], 'verified')
        self.assertEqual(value['periodEnd'], '2026-09-30')
        originals = json.loads((ROOT / ASSESSMENT).read_bytes())['portfolios']
        for name, source in originals.items():
            with self.subTest(name=name):
                matched = value['portfolios'][name]
                mixed = matched['assetCoverage']
                self.assertAlmostEqual(sum(row['portfolioFraction'] for row in mixed.values()), D(1), delta=D('1e-24'))
                self.assertAlmostEqual(mixed['fundInvestment']['portfolioFraction'],
                                       D(source['nestedFundWithoutSecurityDisclosureFraction']), delta=D('1e-24'))
                market = matched['stockMarkets'][source['directStockTradingMarket']]
                for key, field in (('directFraction', 'directStockFraction'), ('namedFraction', 'namedDirectStockFraction'),
                                   ('unnamedFraction', 'unnamedDirectStockFraction')):
                    self.assertAlmostEqual(market[key], D(source[field]), delta=D('1e-24'))
                    self.assertEqual(sum(row[key] for row in market['byFund'].values()), market[key])
                for sector, amount in source['sectors'].items():
                    classification = '按披露行业名称对齐' if name == 'us_equity' else 'GICS'
                    row = matched['industries'][classification+':'+sector]
                    self.assertEqual(row['classification'], classification)
                    self.assertAlmostEqual(row['portfolioFraction'], D(amount), delta=D('1e-24'))
                    self.assertAlmostEqual(row['directStockFraction'], D(source['sectorsAmongDirectStockValue'][sector]),
                                           delta=D('1e-24'))
                repeated = matched['repeatedEntities']
                self.assertIsNone(repeated['fullOverlap'])
                self.assertEqual(repeated['companies'], len(source['duplicateIssuers']))
                self.assertAlmostEqual(repeated['knownExposure'], D(source['confirmedDuplicateIssuerExposure']),
                                       delta=D('1e-24'))
                self.assertAlmostEqual(repeated['matchedLowerExposure'], D(source['confirmedMatchedSmallerContribution']),
                                       delta=D('1e-24'))
        equity = value['portfolios']['us_equity']['repeatedEntities']
        alphabet = next(row for row in equity['items'] if row['id']=='US:Alphabet')
        self.assertEqual({security for row in alphabet['byFund'].values() for security in row['securities']},
                         {'GOOG','GOOGL'})

    def test_lookthrough_reports_bloomberg_sector_evidence_and_label_alignment(self):
        observed = 'asOf=2026-12-11&observedAt=2026-12-11T11:03:07.034382Z'
        bloomberg = '彭博提供的国际通用行业分类标准'
        mixed = api.answer('lookthrough', observed, ROOT, READY)['portfolios']['us_equity']
        it = mixed['industries']['按披露行业名称对齐:信息技术']
        self.assertEqual(it['fundClassifications'], {'513500': bloomberg, '513100': 'GICS'})
        self.assertEqual(it['portfolioFraction'], sum(it['byFund'].values()))
        self.assertEqual(it['directStockFraction'], it['portfolioFraction']/mixed['stockMarkets']['US']['directFraction'])
        for code, label in (('513500', bloomberg), ('513100', 'GICS')):
            with self.subTest(code=code):
                result = api.answer('lookthrough', f'{observed}&weights={code}:1', ROOT, READY)
                sectors = result['portfolios']['requested']['industries']
                self.assertEqual({row['classification'] for row in sectors.values()}, {label})
                self.assertAlmostEqual(sum(row['directStockFraction'] for row in sectors.values()), D(1), delta=D('1e-24'))

    def test_lookthrough_respects_cutoff_and_uses_custom_weights_across_markets(self):
        for query in ('asOf=2026-12-10', 'observedAt=2026-12-11T11:03:07.034381Z'):
            with self.subTest(query=query):
                result = api.answer('lookthrough', query, ROOT, READY)
                self.assertEqual(result['status'], 'not_yet_available')
                self.assertFalse(result['portfolios'])
        query = 'weights=510300:0.2,159920:0.2,513100:0.2,511010:0.2,518880:0.2'
        requested = api.answer('lookthrough', query, ROOT, READY)['portfolios']['requested']
        self.assertEqual(set(requested['stockMarkets']), {'CN','US','HK'})
        industries = requested['industries']
        self.assertEqual({row['classification'] for row in industries.values()}, {'GICS', '证监会行业'})
        for classification in ('GICS', '证监会行业'):
            self.assertAlmostEqual(sum(row['directStockFraction'] for row in industries.values()
                                      if row['classification']==classification), D(1), delta=D('1e-24'))
        self.assertAlmostEqual(sum(row['portfolioFraction'] for row in requested['assetCoverage'].values()),
                               D(1), delta=D('1e-24'))
        for query in ('weights=000001:1', 'weights=510300:0.1', 'observedAt=2026-12-11T19:04:00%2B08:00'):
            with self.subTest(query=query), self.assertRaises(InputError):
                api.answer('lookthrough', query, ROOT, READY)

    def test_lookthrough_uses_september_disclosure_at_custom_weights_and_preserves_nav_categories(self):
        observed = NESTED_HK_READY.isoformat()
        query = urlencode(dict(asOf='2026-12-12', observedAt=observed,
                               weights='159920:0.35,513180:0.10,511010:0.55'))
        current = api.answer('lookthrough', query, ROOT, NESTED_HK_READY)
        requested = current['portfolios']['requested']
        examples = api.answer('lookthrough', '', ROOT, NESTED_HK_READY)['portfolios']
        portfolio = examples['hk_equity']
        archive = json.loads((ROOT / NESTED_HK_SEPTEMBER).read_bytes())
        nested = requested['nestedFundDisclosure']
        self.assertEqual(nested['checkedAt'], observed)
        self.assertEqual(nested['periodEnd'], current['periodEnd'])
        self.assertIsNone(nested['fullHoldings'])
        self.assertEqual(len(nested['companies']), 10)
        self.assertEqual(nested['wrapperPortfolioFraction'],
                         requested['assetCoverage']['fundInvestment']['byFund']['513180'])
        self.assertAlmostEqual(nested['knownCompaniesPortfolioFraction'],
                               D(archive['reportedTopTenPortfolioPercent']) * D('0.004'), delta=D('1e-24'))
        self.assertAlmostEqual(portfolio['nestedFundDisclosure']['knownCompaniesPortfolioFraction'],
                               D(archive['reportedTopTenPortfolioPercent']) / 100, delta=D('1e-24'))
        self.assertEqual(nested['knownCompaniesPortfolioFraction'] + nested['unallocatedCompaniesPortfolioFraction'],
                         nested['wrapperPortfolioFraction'])
        self.assertEqual(sum(nested['industriesByPortfolioFraction'].values())
                         + nested['industryUnallocatedPortfolioFraction'], nested['wrapperPortfolioFraction'])
        self.assertGreater(nested['industryUnallocatedPortfolioFraction'], 0)
        self.assertAlmostEqual(sum(row['portfolioFraction'] for row in requested['assetCoverage'].values()),
                               D(1), delta=D('1e-24'))
        self.assertEqual(sum(row['nestedPortfolioFraction'] for row in nested['companies']),
                         nested['knownCompaniesPortfolioFraction'])
        tencent = next(row for row in nested['companies'] if row['stockCode'] == '00700')
        self.assertEqual(set(tencent['directByFund']), {'159920','513180'})
        self.assertEqual(tencent['knownCombinedFraction'],
                         sum(tencent['directByFund'].values()) + tencent['nestedPortfolioFraction'])
        self.assertNotIn('nestedFundDisclosure', examples['us_equity'])

    def test_lookthrough_keeps_partial_disclosure_outside_its_time_and_selected_funds(self):
        for day, instant in (('2026-12-12', NESTED_HK_READY - timedelta(microseconds=1)),
                             ('2026-12-11', NESTED_HK_READY)):
            query = urlencode(dict(asOf=day, observedAt=instant.isoformat()))
            with self.subTest(day=day, instant=instant):
                before = api.answer('lookthrough', query, ROOT, NESTED_HK_READY)
                self.assertEqual(before['status'], 'verified')
                self.assertNotIn('nestedFundDisclosure', before['sources'])
                self.assertNotIn('nestedFundDisclosure', before['portfolios']['hk_equity'])
        current = api.answer('lookthrough', 'weights=513180:1', ROOT, NESTED_HK_READY)
        disclosure = current['portfolios']['requested']['nestedFundDisclosure']
        self.assertEqual(disclosure['knownCompaniesInMultipleFunds'], 0)
        self.assertTrue(all(set(row['directByFund']) == {'513180'} for row in disclosure['companies']))

    def test_cutoffs_and_query_rejections(self):
        old = api.answer('holdings', 'asOf=2026-10-27', ROOT, NOW)
        self.assertEqual(old['status'], 'not_yet_available')
        self.assertEqual(old['funds'], {})
        historical = api.answer('holdings', 'asOf=2026-10-28', ROOT, NOW)
        self.assertEqual(historical['status'], 'verified_fund_disclosures')
        self.assertEqual(len(historical['funds']), 12)
        for bad in ('asOf=20261211', 'asOf=2026-12-12', 'asOf=2026-12-11&asOf=2026-12-11',
                    'weights=513100:0.25,513100:0.75', 'weights=510500:0.500',
                    'weights=513100:-1,510500:2', 'weights=123456:1',
                    'observedAt=2026-12-11T15:00:00', 'observedAt=2026-12-11T07:30:01Z'):
            with self.subTest(query=bad), self.assertRaises(InputError):
                api.answer('holdings', bad, ROOT, NOW)

    def test_index_weights_are_separate_and_later_evidence_is_hidden(self):
        now = datetime(2026, 12, 11, 8, tzinfo=timezone.utc)
        index = api.answer('index', '', ROOT, now)
        self.assertEqual(index['targetWeightDate'], '2026-09-30')
        self.assertEqual(index['indexes']['NDX']['totalTop10WeightPercent'], '46.86')
        self.assertIsNone(index['indexes']['SPX']['top10'])
        previous = api.answer('index', 'asOf=2026-12-10', ROOT, now)
        self.assertEqual(previous['verifiedIndexes'], 0)
        self.assertEqual(previous['indexes'], {})

    def test_base_index_evidence_uses_verified_archive_time(self):
        deployment = json.loads((ROOT / 'reports/2026-12-11-expansion-workbench/deployment.json').read_bytes())
        self.assertEqual(deployment['state'], 'verified')
        self.assertEqual(deployment['installedSha256'][api.INDEX_REPORT], api.INDEX_SHA)
        cutoff = datetime.fromisoformat(deployment['verifiedAt'])
        self.assertEqual(cutoff, api.INDEX_BASE_VERIFIED_AT)
        now = cutoff + timedelta(minutes=1)
        early_times = (
            datetime.fromisoformat('2026-12-11T00:00:00+08:00'),
            datetime.fromisoformat('2026-12-11T15:11:52.727941+08:00'),
            cutoff - timedelta(microseconds=1),
        )
        for early in early_times:
            with self.subTest(observedAt=early):
                query = urlencode(dict(asOf='2026-12-11', observedAt=early.isoformat()))
                result = api.answer('index', query, ROOT, now)
                self.assertEqual(result['status'], 'unknown_as_of')
                self.assertEqual(result['verifiedIndexes'], 0)
                self.assertEqual(result['indexes'], {})
                self.assertNotIn(b'46.86', encode(result))

        query = urlencode(dict(asOf='2026-12-11', observedAt=cutoff.isoformat()))
        result = api.answer('index', query, ROOT, now)
        archive = json.loads((ROOT / api.INDEX_REPORT).read_bytes())
        self.assertEqual(encode(result), encode(dict(archive, asOf='2026-12-11', firstCheckedDate='2026-12-11')))
        self.assertEqual(len(result['indexes']['NDX']['top10']), 10)

    def test_september_csi_300_weights_start_at_the_verified_evidence_time(self):
        now = datetime(2026, 12, 11, 10, 30, tzinfo=timezone.utc)
        before = api.answer('index', 'observedAt=2026-12-11T10:10:37.099451Z', ROOT, now)
        after = api.answer('index', 'observedAt=2026-12-11T10:10:37.099452Z', ROOT, now)
        self.assertEqual(before['verifiedIndexes'], 1)
        self.assertIsNone(before['indexes']['000300']['top10'])
        self.assertEqual(after['verifiedIndexes'], 2)
        row = after['indexes']['000300']
        self.assertEqual((row['weightDate'], row['publishedDate'], len(row['top10'])), ('2026-09-30', '2026-10-21', 10))
        self.assertEqual(sum(D(item['weightPercent']) for item in row['top10']), D('23.10'))
        self.assertEqual(after['indexes']['000905'], before['indexes']['000905'])
        old = api.answer('index', 'asOf=2026-12-10', ROOT, now)
        self.assertEqual(old['verifiedIndexes'], 0)

    def test_spx_licensed_index_rows_preserve_share_classes_and_evidence_time(self):
        now = datetime(2026, 12, 11, 10, 40, tzinfo=timezone.utc)
        before = api.answer('index', 'observedAt=2026-12-11T10:28:28.024691Z', ROOT, now)
        after = api.answer('index', 'observedAt=2026-12-11T10:28:28.024692Z', ROOT, now)
        self.assertEqual(before['verifiedIndexes'], 2)
        self.assertIsNone(before['indexes']['SPX']['top10'])
        self.assertEqual(after['verifiedIndexes'], 3)
        self.assertEqual(before['indexes']['000300'], after['indexes']['000300'])
        row = after['indexes']['SPX']
        self.assertEqual(row['sourceScope'], 'licensed_index_tables_from_fund_issuers')
        self.assertEqual(len(row['top10']), 10)
        weights = {entry['ticker']: D(entry['weightPercent']) for entry in row['top10']}
        self.assertEqual(weights['GOOGL'] + weights['GOOG'], D('5.52'))
        self.assertEqual(sum(weights.values()), D('39.06'))

    def test_status_never_counts_manual_pilot_and_checks_timezone(self):
        result = api.answer('status', 'asOf=2026-12-11T07:30:00Z', ROOT, NOW)
        self.assertEqual(result['scheduledPairs'], 0)
        self.assertEqual(result['targetTradingDays'], 30)
        self.assertIsNone(result['firstScheduledDay'])
        for bad in ('asOf=2026-12-11T08:00:00Z', 'asOf=2026-12-11T07:29:00'):
            with self.subTest(query=bad), self.assertRaises(InputError):
                api.answer('status', bad, ROOT, NOW)

    def test_price_followup_is_bound_to_its_actual_close_and_check_time(self):
        now = datetime(2026, 12, 11, 11, 0, tzinfo=timezone.utc)
        before = api.answer('status', 'asOf=2026-12-11T09:46:59Z', ROOT, now)
        current = api.answer('status', 'asOf=2026-12-11T09:47:00Z', ROOT, now)
        day = current['latestScheduledSession']
        proof = day['priceFollowup']
        self.assertEqual((proof['scheduledAgreement'], proof['reconciledAgreement'], proof['funds']), (7, 11, 12))
        self.assertEqual(proof['fundChecks']['513180']['state'], 'missing_sohu')
        self.assertFalse(proof['researchAdmission'])
        self.assertNotIn('priceFollowup', before['latestScheduledSession'])
        self.assertEqual(before['latestScheduledSession']['closeChecks'], day['closeChecks'])
        self.assertEqual(before['scheduledPairs'], current['scheduledPairs'])
        later = api.answer('status', 'asOf=2026-12-11T10:26:34Z', ROOT, now)
        complete = later['latestScheduledSession']['priceFollowup']
        self.assertEqual((complete['scheduledAgreement'], complete['reconciledAgreement']), (7, 12))
        self.assertEqual(complete['fundChecks']['513180']['state'], 'matched')
        self.assertEqual(later['latestScheduledSession']['closeChecks'], day['closeChecks'])
        self.assertEqual(later['scheduledPairs'], current['scheduledPairs'])

    def test_day_matches_status_and_keeps_admission_separate(self):
        now = datetime(2026, 12, 11, 11, 0, tzinfo=timezone.utc)
        for cut, expected in (('09:46:59', 7), ('09:47:00', 11), ('10:26:34', 12)):
            with self.subTest(asOf=cut):
                query = f'asOf=2026-12-11T{cut}Z'
                direct = api.answer('day', f'day=2026-12-11&{query}', ROOT, now)
                status = api.answer('status', query, ROOT, now)
                evidence = direct['evidence']
                self.assertEqual(evidence, status['latestScheduledSession']['evidence'])
                self.assertEqual((evidence['scheduledPrices'], evidence['reconciledPrices']), (7, expected))
                self.assertEqual(evidence['funds']['513180']['price'],
                                 'supplemental' if expected == 12 else 'missing')
                self.assertEqual(evidence['funds']['513500']['registration'], 'pending')
                self.assertEqual(len(evidence['funds']['513500']['reviewedNotices']), 2)
                self.assertNotEqual(evidence['benchmarkAdmission'], 'admitted')
                self.assertEqual(status['scheduledPairs'], 0)
        for query in ('', 'day=2026-12-12', 'day=2026-12-06', 'day=2026-10-01',
                      'day=1991-01-02', 'day=20261211', 'day=2026-12-11&asOf=2026-12-10T14:00:00Z'):
            with self.subTest(query=query), self.assertRaises(InputError):
                api.answer('day', query, ROOT, now)

    def test_published_history_counts_only_its_live_verified_funds(self):
        now = datetime(2026, 12, 11, 11, 0, tzinfo=timezone.utc)
        for cut, admitted in (('10:40:21.161203', False), ('10:40:21.161204', True)):
            result = api.answer('day', f'day=2026-12-10&asOf=2026-12-11T{cut}Z', ROOT, now)
            evidence = result['evidence']
            codes = [code for code, item in evidence['funds'].items() if item['admission'] == 'admitted']
            self.assertEqual(set(codes), {'159920', '510300', '511010', '513500'} if admitted else set())
            self.assertEqual(evidence['benchmarkAdmission'], 'admitted' if admitted else 'unreviewed')
            self.assertEqual(evidence['allAdmission'], 'unreviewed')
            self.assertEqual(evidence['scheduledPrices'], 0)
            self.assertEqual(result['phases']['close']['state'], 'not_captured')
        self.assertEqual(evidence['publishedAdmission']['profile'], 'verified-2026-12-10')

    def test_fixed_archived_studies_match_the_shared_evidence(self):
        for route in api.ARCHIVED_STUDIES.keys() - api.TIMED_ARCHIVED_STUDIES:
            with self.subTest(route=route):
                path, _ = api.ARCHIVED_STUDIES[route]
                self.assertIn(api.PREFIX + route, api.PATHS)
                self.assertEqual(api.answer(route, '', ROOT, NOW), json.loads((ROOT / path).read_bytes()))
                with self.assertRaises(InputError):
                    api.answer(route, 'asOf=2026-10-01', ROOT, NOW)

    def test_recovery_windows_filter_the_paired_archive(self):
        report = api.answer('recovery-windows', '', ROOT, NOW)
        self.assertEqual((report['through'], report['pairedWindowCount'], report['sideWindowCount']),
                         ('2026-12-10', 2608, 5216))
        one_year, two_years = (report['cohorts'][year] for year in ('1', '2'))
        self.assertEqual((one_year['comparisonCount'], one_year['windowCount']), (7, 226))
        self.assertEqual((two_years['comparisonCount'], two_years['windowCount']), (6, 171))
        self.assertEqual(two_years['excludedForNoMatureWindow'], ['short_government'])

        selected = api.answer('recovery-windows', 'case=sse_dividend&years=2', ROOT, NOW)
        self.assertEqual((selected['pairedWindowCount'], selected['sideWindowCount'],
                          selected['verifiedDeepestSelections']), (171, 342, 2))
        self.assertEqual(set(selected['cohorts']), {'2'})
        group = selected['cohorts']['2']['comparisons']['sse_dividend']
        self.assertEqual(group, two_years['comparisons']['sse_dividend'])
        counts = group['paired']['states']
        self.assertEqual((counts['recovered']['recovered'], counts['recovered']['unrecovered'],
                          counts['unrecovered']['recovered'], counts['unrecovered']['unrecovered']),
                         (89, 47, 35, 0))
        short = api.answer('recovery-windows', 'case=short_government', ROOT, NOW)
        self.assertEqual(set(short['cohorts']), {'1'})
        self.assertEqual(short['pairedWindowCount'], 226)
        years = api.answer('recovery-windows', 'years=2', ROOT, NOW)
        self.assertEqual(years['cohorts'], {'2': two_years})
        self.assertEqual(years['pairedWindowCount'], 1026)

    def test_recovery_window_distinguishes_date_and_sessions_and_preserves_unknown(self):
        params = 'case=long_government&years=2&start=2024-09-26'
        recovered = api.answer('recovery-windows', params, ROOT, NOW)
        self.assertEqual((recovered['comparison'], recovered['years'], recovered['start'], recovered['end']),
                         ('long_government', 2, '2024-09-26', '2026-09-28'))
        candidate, reference = (recovered[side] for side in ('candidate', 'reference'))
        self.assertEqual((candidate['peak'], candidate['trough'], candidate['recovery']),
                         ('2024-10-08', '2024-10-17', '2025-07-03'))
        self.assertEqual((reference['trough'], reference['recovery']), ('2025-04-07', '2025-08-13'))
        self.assertEqual((candidate['troughToRecoverySessions'], reference['troughToRecoverySessions']), (173, 88))
        self.assertEqual((candidate['peakToRecoverySessions'], reference['peakToRecoverySessions']), (180, 209))
        self.assertEqual((candidate['maxDrawdownPct'], candidate['maxDrawdown']), ('-6.1566', '-0.061566'))
        self.assertIsNone(candidate['observedSinceTroughSessions'])

        params = 'case=hang_seng_tech&years=2&start=2024-12-02'
        censored = api.answer('recovery-windows', params, ROOT, NOW)
        self.assertEqual(censored['end'], '2026-12-02')
        for side in ('candidate', 'reference'):
            values = censored[side]
            self.assertEqual((values['state'], values['trough'], values['observedSinceTroughSessions']),
                             ('unrecovered', '2026-11-25', 5))
            for key in ('recovery', 'troughToRecoverySessions', 'peakToRecoverySessions'):
                self.assertIsNone(values[key])

    def test_recovery_window_rejects_unavailable_horizons_keys_and_changed_csv(self):
        for query in ('case=short_government&years=2', 'case=nasdaq_100&years=1', 'years=0', 'case=../unknown',
                      'case=gold&years=2&start=2018-01-01', 'case=gold&years=2&start=2024-09-29',
                      'case=gold&years=2&start=20240926', 'start=2024-09-26', 'years=1&years=2'):
            with self.subTest(query=query), self.assertRaises(InputError):
                api.answer('recovery-windows', query, ROOT, NOW)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study = root / api.RECOVERY_WINDOWS
            study.mkdir(parents=True)
            original = ROOT / api.RECOVERY_WINDOWS
            (study / 'results.json').write_bytes((original / 'results.json').read_bytes())
            (study / 'windows.csv').write_bytes((original / 'windows.csv').read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'recovery windows digest'):
                api.answer('recovery-windows', 'case=long_government&years=2&start=2024-09-26', root, NOW)
            (study / 'results.json').write_bytes((original / 'results.json').read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'study digest'):
                api.answer('recovery-windows', '', root, NOW)

    def test_common_drawdown_windows_replay_both_sides_on_selected_dates(self):
        study = api.answer('common-windows', '', ROOT, NOW)
        window_ids = set()
        selected = 0
        for years, cohort in study['cohorts'].items():
            for case, pair in cohort['comparisons'].items():
                for side in ('candidate', 'reference'):
                    with self.subTest(case=case, years=years, side=side):
                        query = f'case={case}&years={years}&side={side}'
                        actual = api.answer('drawdown-window', query, ROOT, NOW)
                        expected = pair[side]['deepestWindow']
                        self.assertEqual(actual['side'], side)
                        self.assertEqual(actual['commonCount'], cohort['windowCount'])
                        self.assertEqual(actual['summary'][side], expected)
                        self.assertEqual((actual['start'], actual['end']), (expected['start'], expected['end']))
                        self.assertEqual(set(actual['orders']), {'candidate', 'reference'})
                        dates = [row['date'] for row in actual['lines']['candidate']]
                        self.assertEqual(dates, [row['date'] for row in actual['lines']['reference']])
                        self.assertEqual((dates[0], dates[-1]), (actual['start'], actual['end']))
                        self.assertEqual(dates, sorted(set(dates)))
                        for key, values in actual['lines'].items():
                            self.assertEqual(min(D(row['drawdown']) for row in values),
                                             D(actual['summary'][key]['max_drawdown']))
                        window_ids.add(actual['windowId'])
                        selected += 1
        archive = api.read_replay_archive(ROOT, api.DRAWDOWN_REPLAYS, api.DRAWDOWN_MANIFEST_SHA)[1]('index.json')
        self.assertEqual(selected, 26)
        self.assertEqual(len(window_ids), archive['uniqueWindowCount'])

        for query in ('case=short_government&years=2&side=candidate',
                      'case=nasdaq_100&years=1&side=reference',
                      'case=../other&years=1&side=reference',
                      'case=gold&years=1&side=anything',
                      'case=gold&years=3&side=candidate'):
            with self.subTest(query=query), self.assertRaises(InputError):
                api.answer('drawdown-window', query, ROOT, NOW)

    def test_reviewed_pairs_and_same_window_overlay(self):
        result = api.answer('comparisons', 'version=initial', ROOT, NOW)
        self.assertEqual(set(result['candidateQualifications']), {'510500', '512100', '510880', '511160'})
        self.assertEqual(sum(row['bookedDividends'] for row in result['candidateQualifications'].values()), 9)
        pairs = {row['name']: row for row in result['comparisons']}
        for name, pair in pairs.items():
            for year in ('1', '2'):
                expected = pair['periods']['candidate'][year]
                query = f'case={name}&years={year}'
                if not expected['count']:
                    with self.assertRaises(InputError):
                        api.answer('worst-window', query, ROOT, NOW)
                    continue
                detail = api.answer('worst-window', query, ROOT, NOW)
                self.assertEqual((detail['start'], detail['end']), (expected['worstStart'], expected['worstEnd']))
                self.assertEqual([row['date'] for row in detail['lines']['candidate']],
                                 [row['date'] for row in detail['lines']['reference']])
                self.assertEqual(D(detail['summary']['candidate']['pnl']), D(str(expected['worstPnl'])))
        with self.assertRaises(InputError):
            api.answer('worst-window', 'case=../unreviewed&years=1', ROOT, NOW)

    def test_new_candidates_keep_the_first_cohort_and_resolve_both_old_and_new_worst_windows(self):
        initial = api.answer('comparisons', 'version=initial', ROOT, NOW)
        current = api.answer('comparisons', '', ROOT, NOW)
        old = {case['name']:case for case in initial['comparisons']}
        new = {case['name']:case for case in current['comparisons']}
        self.assertEqual({name:new[name] for name in old}, old)
        self.assertEqual(set(new)-set(old), {'hang_seng_tech', 'long_government', 'gold'})
        self.assertEqual(current['waiting'], ['nasdaq_100'])
        for name, case in new.items():
            for years in ('1','2'):
                period = case['periods']['candidate'][years]
                if not period['count']:
                    continue
                query = f'case={name}&years={years}'
                report = api.answer('worst-window', query, ROOT, NOW)
                self.assertEqual((report['start'], report['end']), (period['worstStart'], period['worstEnd']))
                self.assertEqual([row['date'] for row in report['lines']['candidate']],
                                 [row['date'] for row in report['lines']['reference']])
                if name in old:
                    self.assertEqual(report, api.answer('worst-window', query+'&version=initial', ROOT, NOW))
        with self.assertRaises(InputError):
            api.answer('comparisons', 'version=../other', ROOT, NOW)
        with self.assertRaises(InputError):
            api.answer('worst-window', 'case=gold&years=2&version=initial', ROOT, NOW)

    def test_cached_quarter_reuses_extraction_and_recomputes_each_portfolio(self):
        default = api.answer('holdings', '', ROOT, NOW)
        before = verified_fund_data.cache_info()
        with patch('etf_expansion_holdings.checked_responses', side_effect=AssertionError('Re-extracted PDFs')):
            alternate = api.answer('holdings', 'weights=510500:0.55,511010:0.45', ROOT, NOW)
        self.assertEqual(verified_fund_data.cache_info().hits, before.hits + 1)
        self.assertEqual(default['funds'], alternate['funds'])
        self.assertEqual(alternate['portfolios']['requested']['weights']['510500'], D('0.55'))
        self.assertNotEqual(default['portfolios']['us_equity']['weights'],
                            alternate['portfolios']['requested']['weights'])
