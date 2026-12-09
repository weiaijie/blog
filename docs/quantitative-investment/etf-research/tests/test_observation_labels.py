from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from etf_research.policy_events import instant
from etf_research.exchange_calendar import BASE_PATH
from etf_research.publication import create, read, sha

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from audit_observation_repository import PROTOCOL, reproduce_training_labels
from observation_label_accounting_audit import audit_book, match_sealed_book, reconcile_complete_payload
from observation_label_pnl import daily_components, label_pnl_attribution
from observation_labels import assemble_label, check_opens, label_window, match_opening, serial_results
from etf_research.baselines import SCENARIOS
from etf_research.accounting import Dividend
from etf_research.data import Dataset
from observation_price_inputs import admitted_prices
import observe_opening_quotes as opening
import seal_observation_labels as sealer

DAY=date(2026,11,23)
PROOF=ROOT/'reports/2026-11-27-five-session-labels/label-validation.json'


class OpeningAndLabelTests(unittest.TestCase):
    def test_manager_slot_and_missed_opening_leave_verified_no_request_evidence(self):
        friday = date(2026,11,27)
        started = instant('2026-11-27T09:26:02+08:00')
        actual = started-timedelta(seconds=2)
        stale = actual-timedelta(days=1)
        environment = dict(TRIGGER_UNIT=opening.TIMER,INVOCATION_ID='f'*32,
                           TRIGGER_TIMER_REALTIME_USEC=str(int(stale.timestamp()*1_000_000)))
        identity = opening.trigger_event(environment)
        calendar = ['*-*-* 09:26:00 Asia/Shanghai','*-*-* 09:28:00 Asia/Shanghai']
        clock = dict(identity,managerTimer=dict(lastTriggerUsec=int(actual.timestamp()*1_000_000),calendar=calendar),
                     managerTimerCheckedAt=started.isoformat(),managerTimerError=None)
        self.assertFalse(opening.scheduled_opening(identity,started))
        self.assertTrue(opening.scheduled_opening(clock,started))
        self.assertFalse(opening.scheduled_opening(clock,actual+timedelta(minutes=1)))
        missing = dict(identity,realtimeUsec=int(actual.timestamp()*1_000_000),managerTimer=None,
                       managerTimerCheckedAt=started.isoformat(),managerTimerError='TimeoutExpired')
        self.assertFalse(opening.scheduled_opening(missing,started))

        with tempfile.TemporaryDirectory() as directory:
            root,store = Path(directory)/'project',Path(directory)/'store'
            for name in ('scripts/observe_opening_quotes.py',opening.CALENDAR,opening.LOADER,
                         'src/etf_research/observation_slots.py','config/collection.json'):
                local = root/name
                local.parent.mkdir(parents=True,exist_ok=True)
                local.write_bytes((ROOT/name).read_bytes())
            with (patch.dict(opening.os.environ,environment,clear=True),
                  patch.object(opening,'now',return_value=started),
                  patch.object(opening,'with_manager_clock',return_value=missing),
                  patch.object(opening,'fetch') as fetch,
                  patch('etf_research.evidence_archive.datetime') as archive_clock):
                archive_clock.now.return_value=started
                result = opening.collect(root,store,probe=False)
                self.assertEqual(result['status'],'missed_opening_slot')
                self.assertFalse(result['scheduled'])
                self.assertEqual(read(root/result['path']/'records/requests.json'),[])
                fetch.assert_not_called()
                quotes,evidence,issues = check_opens(root,store,friday,started)
                self.assertTrue(all(not rows for rows in quotes.values()))
                self.assertEqual(evidence[0]['archiveSha256'],result['archiveSha256'])
                self.assertEqual(len(issues),2)

    def test_open_is_supported_only_by_timed_auction_or_explicit_halt(self):
        day=date(2026,11,27)
        start=instant('2026-11-27T09:26:00+08:00')
        finish=instant('2026-11-27T09:26:08+08:00')
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            path=root/'510300.body'
            source=opening.request_url('510300')
            meta=dict(url=source,final_url=source,status=200,curl_exit=0,
                      requested_at_utc=start.isoformat(),certificate_verification_enabled=True)
            quote=dict(code='510300',date=20261127,time=92600,
                       snap=['300ETF',4.021,4.035,4.035,4.035,4.035,4.425,3.619,'T110    ',''])
            def inspect(changes):
                path.write_text(opening.json.dumps(dict(quote,**changes)),encoding='utf-8')
                return opening.quote_state(root,dict(meta,sha256=sha(path)),'510300',day,start,finish)
            self.assertEqual(inspect({})['openingPrice'],'4.035')
            halted=quote['snap'][:]
            halted[8]='P010    '
            self.assertEqual(inspect({'snap':halted})['status'],'blocked')
            for change in ({'time':92459},{'time':93000},{'date':20261126},{'code':'511010'}):
                with self.assertRaisesRegex(ValueError,'outside opening'):
                    inspect(change)
            halt_flag=quote['snap'][:]
            halt_flag[9]='P'
            with self.assertRaisesRegex(ValueError,'completed auction'):
                inspect({'snap':halt_flag})

    def test_horizon_preserves_weekend_and_waits_for_last_close(self):
        window=label_window(ROOT,date(2026,11,26))
        self.assertEqual([str(day) for day in window.sessions],
                         ['2026-11-26','2026-11-27','2026-11-30','2026-12-01','2026-12-02'])
        incomplete=assemble_label(ROOT,ROOT,ROOT,DAY,instant('2026-11-27T15:59:59+08:00'))
        self.assertEqual(incomplete['status'],'holding_period_incomplete')
        self.assertEqual(incomplete['prices'],{})
        self.assertIsNone(incomplete['labels'])

    def test_real_published_dates_replay_but_opening_remains_unknown(self):
        saved=read(PROOF)
        with tempfile.TemporaryDirectory() as empty:
            actual=assemble_label(ROOT,Path(empty),Path(empty),DAY,instant(saved['observedAt']))
        self.assertEqual(actual,saved)
        self.assertEqual(len(actual['prices']),6)
        self.assertEqual(actual['gaps'],{'510300':'opening_evidence_missing','511010':'opening_evidence_missing'})
        self.assertIsNone(actual['labels'])

    def test_price_match_conflict_and_accounting_use_exact_compared_dates(self):
        # This test supplies explicit hypothetical opening states for real, admitted daily bars.
        window=label_window(ROOT,DAY)
        data=admitted_prices(ROOT,window.last,instant(read(PROOF)['observedAt']))['data']
        quotes={symbol:[dict(status='tradable',openingPrice=str(bars[DAY].open),
                             reference=str(bars[window.anchor].close))] for symbol,bars in data.bars.items()}
        accepted,gaps=match_opening(quotes,data,window)
        self.assertEqual(gaps,{})
        self.assertEqual(accepted,{'510300':'tradable','511010':'tradable'})
        alternative=dict(quotes,**{'510300':[*quotes['510300'],{'status':'blocked'}]})
        _,gaps=match_opening(alternative,data,window)
        self.assertEqual(gaps,{'510300':'opening_sources_conflict'})
        curves=serial_results(data,window,accepted)
        base=curves['stock_bond_50_50']['base']
        positions={symbol:order['filled'] for symbol,order in base['orders'].items()}
        cash=D('100000')-D(base['commission'])-D(base['slippage'])-sum(
            D(units)*data.bars[symbol][DAY].open for symbol,units in positions.items())
        marks=[D('100000'),*(cash+sum(D(units)*data.bars[symbol][day].close
                    for symbol,units in positions.items()) for day in window.sessions)]
        self.assertEqual(list(map(D,base['marks'])),marks)
        self.assertEqual(D(base['endingCash']),cash)
        self.assertEqual(D(base['availableCash']),cash)
        self.assertEqual(D(base['dividendReceivable']),0)
        self.assertEqual(D(base['terminalReturn']),marks[-1]/marks[0]-1)
        self.assertEqual(D(base['maxDrawdown']),max(1-mark/max(marks[:i+1]) for i,mark in enumerate(marks)))
        self.assertTrue(all(set(variants)=={'low','base','high'} for variants in curves.values()))

    def test_complete_payload_is_bound_to_final_price_evidence_before_publish(self):
        window=label_window(ROOT,DAY)
        observed=instant(read(PROOF)['observedAt'])
        source=admitted_prices(ROOT,window.last,observed)
        openings={'510300':'tradable','511010':'tradable'}
        source_proof=dict(readyAt=source['availableAt'],evidence=source['evidence'])
        payload=dict(sessions=list(map(str,window.sessions)),anchorDay=str(window.anchor),
                     lastSession=str(window.last),opening=openings,observedAt=observed.isoformat(),
                     prices={str(window.last):source_proof},labels=serial_results(source['data'],window,openings))
        expected=dict(matchedCases=6,marksPerCase=6,verifiedAtCutoff=observed.isoformat())
        self.assertEqual(reconcile_complete_payload(ROOT,payload),expected)
        final_price=payload['prices'][str(window.last)]
        final_price['readyAt']=(observed+timedelta(microseconds=1)).isoformat()
        with self.assertRaisesRegex(ValueError,'after the original label cutoff'):
            reconcile_complete_payload(ROOT,payload)
        final_price['readyAt']=source['availableAt']
        final_price['evidence']=[]
        with self.assertRaisesRegex(ValueError,'could not bind the final close'):
            reconcile_complete_payload(ROOT,payload)

    def test_training_audit_replays_archived_prices_and_six_cost_cases(self):
        # Use admitted historical bars with explicitly hypothetical opening evidence in isolation.
        observed = instant(read(PROOF)['observedAt'])
        window = label_window(ROOT,DAY,observed)
        anchor_at = window.cutoff - timedelta(seconds=20)
        anchor = admitted_prices(ROOT,window.anchor,anchor_at)
        final = admitted_prices(ROOT,window.last,observed)['data']
        quotes = {symbol:[dict(status='tradable',openingPrice=str(bars[DAY].open),
                               reference=str(bars[window.anchor].close))] for symbol,bars in final.bars.items()}
        with tempfile.TemporaryDirectory() as directory:
            root,store = Path(directory)/'observations',Path(directory)/'archive'
            for name in (BASE_PATH,PROTOCOL):
                path = root/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes((ROOT/name).read_bytes())
            decision_path = f"{sealer.DECISIONS}/{DAY}/{'b'*32}"
            folder = root/decision_path
            create(folder/'records/decision.json',dict(startedAt=anchor_at.isoformat()))
            create(folder/'records/inputs.json',dict(cells={
                key: dict(evidence=anchor['evidence']) for key in ('stockReturn5','bondReturn5')}))
            create(folder/'receipt.json',dict(study='isolated historical accounting'))
            sealed = dict(status='eligible_inputs',entryDay=str(DAY),decisionPath=decision_path,
                          archiveSha256='c'*64,availableVariants={'baseline':True})
            decision = dict(status='eligible_inputs',latest=dict(id=folder.name,archiveSha256='c'*64,
                                                                receiptSha256=sha(folder/'receipt.json')))
            ready = observed + timedelta(seconds=1)
            with (patch('observation_labels.verify_decision',return_value=sealed),
                  patch('observation_labels.check_opens',return_value=(quotes,[],[])),
                  patch('observation_decision_status.decision_row',return_value=decision),
                  patch.object(sealer,'now',return_value=ready),patch.object(sealer,'BINDINGS',(PROTOCOL,)),
                  patch('etf_research.evidence_archive.datetime') as clock):
                clock.now.return_value=ready
                payload=assemble_label(ROOT,root,store,DAY,observed,decision_folder=folder)
                self.assertEqual(payload['status'],'evidence_complete')
                self.assertEqual(len(payload['prices']),6)
                receipt=sealer.archive_label(root,store,'a'*32,payload)
                primary=payload['labels']['stock_bond_50_50']['base']
                row=dict(entryDay=str(DAY),anchorDay=str(window.anchor),lastSession=str(window.last),
                         labelReadyAt=receipt['labelReadyAt'],labelArchiveSha256=receipt['archiveSha256'],
                         decisionArchiveSha256='c'*64,decisionReceiptSha256=sha(folder/'receipt.json'),
                         targets=[float(primary[key]) for key in ('terminalReturn','maxDrawdown')])
                cohort=dict(trainingCutoff=(ready+timedelta(hours=1)).isoformat(),rows=[row])
                proof=reproduce_training_labels(ROOT,root,store,cohort,{})
                self.assertEqual(proof['verified'],1)
                self.assertEqual(proof['windows'][0]['accountingAudit']['matchedCases'],6)
                self.assertEqual(proof['windows'][0]['evidenceCutoff'],observed.isoformat())

    def test_independent_marks_reconcile_all_fee_scenarios_and_dividend_cash(self):
        window=label_window(ROOT,DAY)
        data=admitted_prices(ROOT,window.last,instant(read(PROOF)['observedAt']))['data']
        record,ex,pay=window.sessions[1:4]
        event=Dividend('510300',window.entry,record,ex,pay,D('.01'))
        original=Dataset(data.sessions,data.bars,(event,),{})
        tradable={'510300':'tradable','511010':'tradable'}
        sealed=serial_results(original,window,tradable)
        for allocation,weight in (('stock_bond_50_50', D('.5')), ('bond_100', D(0))):
            for scenario,cost in SCENARIOS.items():
                with self.subTest(allocation=allocation,scenario=scenario):
                    book=audit_book(original,window.anchor,window.sessions,tradable,weight,cost)
                    match_sealed_book(book,sealed[allocation][scenario])
                    dividend=D(book['orders'].get('510300',{}).get('filled',0))*event.per_share
                    self.assertEqual(D(book['daily'][2]['dividendReceivableCny']),dividend)
                    attribution=daily_components(book)
                    self.assertEqual(attribution[2][2]['dividends'],dividend)
                    self.assertEqual(attribution[3][2]['dividends'],D(0))
                    payment=book['daily'][3]
                    self.assertEqual(D(payment['cashCny'])-D(payment['availableCashCny']),dividend)
                    self.assertEqual(D(book['daily'][4]['cashCny']),D(book['daily'][4]['availableCashCny']))
                    sealed[allocation][scenario]['marks'][4] = '1'
                    with self.assertRaisesRegex(ValueError,'disagree with the sealed label'):
                        match_sealed_book(book,sealed[allocation][scenario])

    def test_paired_pnl_reconciles_all_scenarios_and_rejects_unsealed_or_misaligned_marks(self):
        window=label_window(ROOT,DAY)
        data=admitted_prices(ROOT,window.last,instant(read(PROOF)['observedAt']))['data']
        tradable={'510300':'tradable','511010':'tradable'}
        cases={
            allocation:{scenario:audit_book(data,window.anchor,window.sessions,tradable,weight,cost)
                        for scenario,cost in SCENARIOS.items()}
            for allocation,weight in (('stock_bond_50_50',D('.5')),('bond_100',D(0)))
        }
        accounting=dict(status='sealed_label_reconciled', verifiedPrefix=list(map(str,window.sessions)),cases=cases)
        result=label_pnl_attribution(accounting)
        self.assertEqual(set(result['scenarios']),set(SCENARIOS))
        for scenario, attribution in result['scenarios'].items():
            with self.subTest(scenario=scenario):
                mix, bond = (cases[name][scenario] for name in ('stock_bond_50_50','bond_100'))
                expected=D(mix['daily'][-1]['equityCny'])-D(bond['daily'][-1]['equityCny'])
                self.assertEqual(D(attribution['netPnlDifferenceCny']),expected)
                self.assertEqual(sum(map(D,attribution['totalComponentsCny'].values())),expected)
        unsealed=label_pnl_attribution(dict(accounting,status='diagnostic_marks_only'))
        self.assertIsNone(unsealed['scenarios'])
        cases['bond_100']['base']['daily'][-1]['day']='2027-01-01'
        with self.assertRaisesRegex(ValueError,'identical trading sessions'):
            label_pnl_attribution(accounting)

    def test_scheduled_archive_retains_actual_ready_clock_and_rejects_damage(self):
        with tempfile.TemporaryDirectory() as directory:
            root,store=Path(directory)/'research',Path(directory)/'store'
            root.mkdir()
            calendar=root/BASE_PATH
            calendar.parent.mkdir(parents=True)
            calendar.write_bytes((ROOT/BASE_PATH).read_bytes())
            stamp=instant(read(PROOF)['observedAt'])
            good=dict(mode='scheduled_candidate',entryDay=str(DAY),status='evidence_complete',
                      notBefore='2026-11-27T16:00:00+08:00',observedAt=stamp.isoformat(),
                      decision={'path':'sealed eligible sample in this isolated test'},labels={'synthetic':True},gaps={})
            clock=instant('2026-11-27T21:00:00+08:00')
            with (patch.object(sealer,'now',return_value=clock),patch.object(sealer,'BINDINGS',()),
                  patch('etf_research.evidence_archive.datetime') as archive_clock):
                archive_clock.now.return_value=clock
                receipt=sealer.archive_label(root,store,'a'*32,good)
                self.assertEqual(receipt['labelReadyAt'],clock.isoformat())
                path=root/receipt['path']
                self.assertEqual(sealer.check_label(root,store,path),receipt)
                (path/'records/label.json').write_bytes(b'{}')
                with self.assertRaisesRegex(ValueError,'Bundle hash mismatch'):
                    sealer.check_label(root,store,path)
