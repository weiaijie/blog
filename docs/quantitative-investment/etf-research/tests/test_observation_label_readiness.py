from dataclasses import dataclass
from datetime import date
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

import observation_label_readiness as readiness
from etf_research.observation_decision_receipt import DECISIONS
from etf_research.observation_experiment import Window
from etf_research.policy_events import instant
from etf_research.publication import create


@dataclass(frozen=True)
class Dividend:
    announcement_date: date
    record_date: date
    ex_date: date


class LabelReadinessTests(unittest.TestCase):
    def test_conflicting_published_prices_and_dividends_are_dated_independently(self):
        anchor, entry, last = map(date.fromisoformat,('2026-11-27','2026-11-30','2026-12-04'))
        sessions = (anchor,entry,last)
        base = dict.fromkeys(sessions,'first published close')
        dividend = Dividend(anchor,entry,last)
        later = Dividend(last,last,last)
        def dataset(closes, dividends=()):
            return SimpleNamespace(sessions=sessions,bars={'510300':closes,'511010':base},dividends=dividends)
        original = dataset(base,(dividend,))
        amended = dataset({**base,anchor:'amended close'},(later,))
        single = readiness.window_consistency({anchor:original},entry,last)
        self.assertEqual(single['status'],'single_version')
        view = readiness.window_consistency({anchor:original,entry:original,last:amended},entry,last)
        self.assertEqual(view,dict(status='conflict',basisDay=str(last),checkedDays=3,conflicts={
            str(anchor):['published_price_revision_or_missing_day','published_dividend_version_conflict'],
            str(entry):['published_dividend_version_conflict'],
        }))
        new_information = readiness.window_consistency({anchor:dataset(base),last:dataset(base,(later,))},entry,last)
        self.assertEqual(new_information['status'],'consistent')

    def test_future_close_is_never_read_and_anchor_uses_sealed_input_cutoff(self):
        anchor, entry, *holding = map(date.fromisoformat,
            ('2026-11-27', '2026-11-30', '2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04'))
        window = Window(anchor, (entry, *holding))
        observed = instant('2026-12-04T16:09:00+08:00')
        cutoff = '2026-11-30T08:52:00+08:00'
        path_id = 'a'*32
        refs = [dict(root='prices', path='proof', sha256='b'*64)]
        decision = dict(status='eligible_inputs', latest=dict(id=path_id))
        label = dict(status='mature_unsealed', sessions=list(map(str, window.sessions)))
        sessions = (anchor,*window.sessions)
        data = SimpleNamespace(sessions=sessions,dividends=(),
                               bars={'510300':dict.fromkeys(sessions,'stock'),
                                     '511010':dict.fromkeys(sessions,'bond')})

        def evidence(_project, day, as_of, *, allow_catchup):
            self.assertEqual(as_of, instant(cutoff) if day == anchor else observed)
            self.assertEqual(allow_catchup,day != anchor)
            return (dict(data=data, availableAt=cutoff, evidence=refs)
                    if day != window.last else None)

        with TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root/DECISIONS/str(entry)/path_id/'records'
            create(folder/'inputs.json', dict(anchorDay=str(anchor), cells={
                key:dict(evidence=refs) for key in ('stockReturn5','bondReturn5')}))
            create(folder/'decision.json', dict(startedAt=cutoff))
            with (patch.object(readiness, 'label_window', return_value=window),
                  patch.object(readiness, 'admitted_prices', side_effect=evidence) as price,
                  patch.object(readiness, 'check_opens', return_value=({'510300':[{}], '511010':[{}]}, [{}], [])),
                  patch.object(readiness, 'match_opening', return_value=({'510300':'tradable','511010':'tradable'}, {}))):
                current = readiness.input_readiness(root, root, root, entry, observed, decision, label)
                self.assertEqual(current['holdingClosesVerified'], 4)
                self.assertEqual(current['prices'][-1]['status'], 'awaiting_publication')
                self.assertEqual(current['opening']['status'], 'opening_matched')
                self.assertEqual(current['versionConsistency'],
                                 dict(status='consistent',basisDay='2026-12-03',checkedDays=5,conflicts={}))
                before_floor = instant('2026-12-04T15:59:59+08:00')
                price.side_effect = None
                price.return_value = dict(data=data, availableAt=cutoff, evidence=refs)
                price.reset_mock()
                before = readiness.input_readiness(root, root, root, entry, before_floor, decision, label)
                self.assertEqual(before['prices'][-1]['status'], 'before_close_check')
                self.assertNotIn(window.last, [call.args[1] for call in price.call_args_list])
