"""Rebuild the fourteen-session bridge from the frozen November and December editions."""
import argparse
from collections import Counter
from datetime import date
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from build_entry_windows import TARGET, entry_schedule
import data_change_report as change
from dec10_change import (ROOT, THROUGH, case_at, checked_versions, control, home_period, market_prior,
                          metrics_for_home)
from research_profile import DEC10, LATEST, data_module, using


PREVIOUS = data_module(LATEST)
PRIOR = PREVIOUS.THROUGH
REPORT = ROOT / 'reports/2026-12-11-nov20-dec10-version-change/comparison.json'
REPORT_SHA = '9076132553cbfb53ad42942715368e0c60365ed5af095845559cec51baa81083'
EXTENSIONS = (
    'verified-2026-11-23', 'verified-2026-11-26', 'verified-2026-11-27',
    'verified-2026-12-09', DEC10,
)
NOTES = [
    '原七种模型和四组基准沿用各自既定起点、相同10万元本金和基准交易费用。指数、汇率与资产配置的其他试验不参与这组对照。',
    '逐日起点以相同周年日规则到期。新增14个交易日后，每组各新增14个一年及14个两年窗口。相邻窗口大量重叠。',
    '原到期窗口沿用相同的日线、成交量、日历、分红及开盘限制。新增到期样本与新增停牌条件效应分列，最差盈亏对应的起点可能不同。',
    '条件对照只放开本版新增的七次标普开盘临停。其余交易限制与费用相同。使用日线开盘作条件价格，真实无临停时的成交价和数量未知。',
]


def evidence_scope():
    domestic, common, _, new_halts = checked_versions(PREVIOUS)
    additions, notices, releases = [], {}, []
    previous = PRIOR
    for version in EXTENSIONS:
        _, verdict, _ = data_module(version).admitted()
        through = date.fromisoformat(verdict['through'])
        if verdict['priorThrough'] != previous.isoformat() or through <= previous:
            raise ValueError('Extended admissions do not form a verified chain')
        days = [date.fromisoformat(day) for day in verdict['addedSessions']]
        if not days or days[0] <= previous or days[-1] != through:
            raise ValueError('Invalid addition dates in an admitted version')
        additions.extend(days)
        for row in verdict['notices']:
            if (row['symbol'] == '513500' and row['kind'] == 'opening_halt_until_10:30'
                    and row['date'] in verdict['openingHalts']):
                if row['date'] in notices:
                    raise ValueError('Duplicate opening-halt evidence across admissions')
                notices[row['date']] = row
        releases.append(dict(profile=version, through=verdict['through'], addedSessions=verdict['addedSessions'],
                             openingHalts=verdict['openingHalts']))
        previous = through
    if (len(additions) != 14 or tuple(additions) != tuple(day for day in common if day > PRIOR)
            or tuple(additions) != tuple(day for day in domestic if day > PRIOR)):
        raise ValueError('The extension does not reproduce both admitted trading calendars')
    official_halts = {day.isoformat() for day, _ in new_halts}
    if {code for _, code in new_halts} != {'513500'} or len(official_halts) != 7 or set(notices) != official_halts:
        raise ValueError('Opening-halt notices do not match the added frozen rules')
    return domestic, common, additions, [notices[day] for day in sorted(official_halts)], releases


def maturity_keys(days):
    return {(session[0], session[offset], years) for session, values in entry_schedule(days)
            for years, offset in values.items()}


def matured_pair(scenario, start, end, years, opening_halts):
    if scenario['group'] == 'domestic':
        frame = change.model_replay.replay(change.replay_params(scenario,start,end))['frames'][-1]
        row = change.measure(start,end,years,frame['equity'])
        return row, row, []
    actual, orders = change.cross_book(scenario, start, end)
    hypothetical, _ = change.cross_book(scenario, start, end, True, prior_end=PRIOR, through=THROUGH)
    blocked = [row for row in orders if row['day'] in opening_halts and row['reason'] == 'opening_halt']
    return (change.measure(start,end,years,actual[-1]['equity']),
            change.measure(start,end,years,hypothetical[-1]['equity']), blocked)


def compare_case(scenario, days, added, opening_halts, cases, home_before, home_after):
    home = scenario['group'] == 'domestic'
    days = tuple(day for day in days if day.isoformat() >= scenario['start'])
    old_days = tuple(day for day in days if day <= PRIOR)
    old_keys, all_keys = maturity_keys(old_days), maturity_keys(days)
    if not old_keys <= all_keys:
        raise ValueError('Previously matured windows did not all survive')
    dates = sorted(all_keys-old_keys)
    baseline = [] if home else market_prior(scenario, old_days, LATEST)
    if not home and old_keys != {(row['start'], row['end'], row['years']) for row in baseline}:
        raise ValueError('Previously matured baseline endpoints differ')
    per_year, counts = {}, Counter()
    with using(DEC10):
        for years in (1, 2):
            new_dates = [(start,end) for start,end,y in dates if y == years]
            if len(new_dates) != len(added) or not {end for _,end in new_dates} <= set(added):
                raise ValueError('Added maturity count or venue dates differ from the admitted bridge')
            actuals, counterfactuals, windows = [], [], []
            for start, end in new_dates:
                row, alt, blocked = matured_pair(scenario,start,end,years,opening_halts)
                actuals.append(row)
                counterfactuals.append(alt)
                counts.update((item['day'].isoformat(),item['symbol']) for item in blocked)
                code = case_at(cases,scenario,start,end,years,'new',DEC10)
                windows.append(dict(row,case=code,blockedOrders=len(blocked),orders=blocked,
                                    haltEffectPnl=row['pnl']-alt['pnl'],
                                    withoutHaltAnnualizedReturn=alt['annualized_return'],
                                    haltTargetDelta=int(row['annualized_return'] >= TARGET)
                                                    - int(alt['annualized_return'] >= TARGET)))
            if home:
                model, str_year = scenario['model'], str(years)
                period = home_period(home_before[str_year][model],home_after[str_year][model],
                                     actuals,sum(y==years for _,_,y in old_keys))
            else:
                old = [row for row in baseline if row['years']==years]
                period = change.compare_cohorts(old,old+actuals,old+counterfactuals)
            if period['haltEffect']['reached'] != sum(row['haltTargetDelta'] for row in windows):
                raise ValueError('Individual target changes fail to sum to the cohort count')
            period['newWindows'] = windows
            for label, profile in (('before',LATEST), ('after',DEC10)):
                result = period[label]
                result['worstCase'] = case_at(cases,scenario,result['worstStart'],result['worstEnd'],
                                               years,'worst-'+label,profile)
            per_year[years] = period
    return dict(scenario, periods=per_year, newHaltBlockedOrders=sum(counts.values())), counts


def build():
    domestic, common, added, notices, releases = evidence_scope()
    opening_halts = tuple(date.fromisoformat(row['date']) for row in notices)
    home_before, home_after = metrics_for_home(LATEST), metrics_for_home(DEC10)
    cases, results, controls, totals = {}, [], [], Counter()
    for scenario in change.SCENARIOS.values():
        home = scenario['group'] == 'domestic'
        result, counts = compare_case(scenario,domestic if home else common,added,opening_halts,cases,
                                      home_before,home_after)
        results.append(result)
        totals.update(counts)
        if scenario['id'] in ('market-sp500','market-equal'):
            for halt in opening_halts:
                example = control(scenario,cases,start=common[common.index(halt)-1],halt=halt,prior=PRIOR)
                if example is None:
                    raise ValueError('Expected a short-account opening request')
                controls.append(example)
    breakdown = [dict(day=day,symbol=code,blockedOrders=count) for (day,code),count in sorted(totals.items())]
    return dict(schemaVersion=2, oldThrough=PRIOR.isoformat(), newThrough=THROUGH.isoformat(),
                newSessions=[day.isoformat() for day in added], capital=str(change.CAPITAL), fees='base',
                annualTarget='0.04', scenarios=results, cases=cases, controls=controls, openingHaltBreakdown=breakdown,
                openingHalts=[day.isoformat() for day in opening_halts], haltNotices=notices, releaseEvidence=releases,
                notes=NOTES)


@lru_cache(maxsize=1)
def report():
    body = REPORT.read_bytes()
    if sha256(body).hexdigest() != REPORT_SHA:
        raise ValueError('November to December comparison changed')
    return json.loads(body)


def detail(query):
    return change.case_detail(query, report(), PRIOR, THROUGH)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    body = change.work.encode(build())
    with args.output.open('xb') as stream:
        stream.write(body)
    print(sha256(body).hexdigest())
