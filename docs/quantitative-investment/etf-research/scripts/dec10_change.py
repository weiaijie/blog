"""Bridge the December 9 and 10 admissions without changing any frozen replay rules."""
import argparse
from datetime import date
from decimal import Decimal as D
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from build_entry_windows import TARGET, entry_schedule, measure_entry
from compare_three_markets import metrics
import data_change_report as change
import dec09_market_data as before
import dec10_market_data as after
import recent_backtest as api
from research_profile import DEC09, DEC10, data_module, using


PRIOR = before.THROUGH
THROUGH = after.THROUGH
ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'reports/2026-12-11-dec10-version-change/comparison.json'
REPORT_SHA = 'fc21c1ca5f661a5ecb63b0246b62350e70a16c82229a7f0bca723259db23ce86'
NOTES = [
    '七种境内模型按原规则走沪深300和国债。四组基准按股债各半和月度再平衡，三市场组的股票仓位各占三分之一。',
    '每期从10万元现金开始，以基准佣金和滑点计入净盈亏。周年日休市时顺延至首个交易日。相邻窗口有重叠。',
    '新增交易日只增加到期窗口。价格、会计事件、交易日历、成交量和开盘停牌规则在旧截止日内已复核。',
    '条件对照只放开12月10日标普开盘临停，仍按当日日线开盘价模拟。该价格可能来自复牌后，实际可成交价及数量未知。',
]


def checked_versions(previous=before, following=after):
    prior = previous.THROUGH
    old, old_audit, (old_volume, _) = previous.admitted()
    new, audit, (new_volume, _) = following.admitted()
    old_base, old_calendar, old_bars, old_halts = old
    new_base, new_calendar, new_bars, new_halts = new
    if (old_base.sessions != tuple(day for day in new_base.sessions if day <= prior)
            or old_calendar != tuple(day for day in new_calendar if day <= prior)
            or old_base.dividends != new_base.dividends or old_bars.keys() != new_bars.keys()
            or old_volume.keys() != new_volume.keys()
            or old_halts != {event for event in new_halts if event[0] <= prior}):
        raise ValueError('December previous session or accounting scope differs')
    for code, quotes in old_bars.items():
        if quotes != {day:bar for day, bar in new_bars[code].items() if day <= prior}:
            raise ValueError('December prior raw prices differ: ' + code)
    for code, values in old_volume.items():
        if values != {day:value for day,value in new_volume[code].items() if day <= prior}:
            raise ValueError('December prior volumes differ: ' + code)
    if old_audit['through'] != str(prior) or audit['through'] != str(following.THROUGH):
        raise ValueError('December data profile does not match its admitted dates')
    return new_base.sessions, new_calendar, audit, new_halts-old_halts


def metrics_for_home(profile):
    end = str(data_module(profile).THROUGH)
    methods = api.calculate('method-windows', dict(change.method_windows.DEFAULTS, end=end), profile)
    technical = api.calculate('technical-factors', dict(change.factor_lab.DEFAULTS, end=end), profile)
    return default_metrics(methods, technical)


def default_metrics(methods, technical):
    return {year: dict(technical['periods'][year], **methods['periods'][year]) for year in ('1','2')}


def normalize(stats):
    value = dict(stats)
    value.update(worstPnl=D(str(value['worstPnl'])),
                 profitRate=D(value['profitable'])/value['count'], targetRate=D(value['reached'])/value['count'])
    return value


def case_at(cases, scenario, start, end, years, kind, profile):
    code = f'{scenario["id"]}-{years}-{kind}-{start}'
    cases[code] = dict(id=code, scenario=scenario['id'], start=str(start), end=str(end), years=years,
                       kind=kind, dataVersion=profile)
    return code


def market_prior(scenario, days, profile=DEC09):
    rows = []
    with using(profile):
        _, initial, replay = change.work.configured_replay(change.params(scenario, days[0], days[-1]))
        if initial != change.CAPITAL:
            raise ValueError('Unexpected opening capital')
        for session, ends in entry_schedule(days):
            ledger, _ = replay(session)
            rows.extend(measure_entry(ledger, ends, initial))
    return rows


def control(scenario, cases, *, start=PRIOR, halt=THROUGH, prior=PRIOR, through=THROUGH,
            profile=DEC10, replay_context=using):
    with replay_context(profile):
        actual, orders = change.cross_book(scenario, start, through)
        hypothetical, alt_orders = change.cross_book(scenario, start, through, True, prior_end=prior, through=through)
    blocked = [order for order in orders if order['reason'] == 'opening_halt' and order['day'] == halt]
    if not blocked:
        if orders != alt_orders or actual != hypothetical:
            raise ValueError('Non-exposed control changed')
        return None
    order, = blocked
    if order['symbol'] != '513500' or order['filled'] != 0:
        raise ValueError('Unexpected control order')
    difference = actual[-1]['equity']-hypothetical[-1]['equity']
    return dict(case=case_at(cases, scenario, start, through, 0, 'diagnostic', profile),
                scenario=scenario['id'], label=scenario['label'], order=order,
                actualOrders=orders, diagnosticOrders=alt_orders,
                closeEffect=actual[1]['equity']-hypothetical[1]['equity'], endingEffect=difference)


def home_period(baseline, published, rows, prior_maturities):
    old, new = normalize(baseline), normalize(published)
    if old['count'] != prior_maturities or new['count'] != old['count']+len(rows):
        raise ValueError('December domestic maturity count differs')
    if (old['profitable']+sum(row['pnl'] > 0 for row in rows) != new['profitable']
            or old['reached']+sum(row['annualized_return'] >= TARGET for row in rows) != new['reached']
            or min(old['worstPnl'], *(row['pnl'] for row in rows)) != new['worstPnl']):
        raise ValueError('December domestic added-window replay differs from the sealed comparison')
    total = change.delta(new,old)
    return dict(before=old, after=new, withoutNewHalts=dict(new), delta=total, sampleEffect=total,
                haltEffect=change.delta(new,new), oldMaturitiesUnchanged=old['count'], addedMaturities=len(rows),
                haltChangedWindows=0)


def maturity_drawdown(rows):
    risk = metrics(rows)
    return dict(max_drawdown=risk['max_drawdown'],
                peak=risk['peak'] if risk['max_drawdown'] else None,
                trough=risk['trough'] if risk['max_drawdown'] else None,
                recovery=risk['recovery'] if risk['max_drawdown'] else None,
                trough_to_recovery_sessions=risk['trough_to_recovery_sessions'] if risk['max_drawdown'] else None,
                observed_since_trough_sessions=risk['observed_since_trough_sessions'])


def build_comparison(previous, following, prior_profile, next_profile, home_before, home_after,
                     *, notices=None, notes=NOTES, replay_context=using, include_drawdown=False):
    prior, through = previous.THROUGH, following.THROUGH
    domestic_days, common_days, audit, new_halts = checked_versions(previous, following)
    if (audit['priorThrough'] != str(prior) or audit['addedSessions'] != [str(through)]
            or audit['openingHalts'] != [str(through)] or new_halts != {(through,'513500')}
            or tuple(day for day in domestic_days if day > prior) != (through,)
            or tuple(day for day in common_days if day > prior) != (through,)):
        raise ValueError('December new verified date or opening halt differs')
    warnings = [row for row in (audit['notices'] if notices is None else notices)
                if row['symbol']=='513500' and row['kind']=='opening_halt_until_10:30']
    if len(warnings) != 1 or warnings[0]['date'] != str(through):
        raise ValueError('December halt announcement differs')
    cases, results, controls = {}, [], []
    for scenario in change.SCENARIOS.values():
        home = scenario['group'] == 'domestic'
        days = tuple(day for day in (domestic_days if home else common_days) if str(day) >= scenario['start'])
        previous_days = tuple(day for day in days if day <= prior)
        old_dates = {(session[0], session[index], years) for session, ends in entry_schedule(previous_days)
                     for years,index in ends.items()}
        schedule = {(session[0], session[index], years) for session, ends in entry_schedule(days)
                    for years,index in ends.items()}
        difference = sorted(schedule-old_dates)
        if not old_dates <= schedule or len(difference) != 2 or {y for _,_,y in difference} != {1,2}:
            raise ValueError('December maturity schedule did not grow by one per horizon')
        old = [] if home else market_prior(scenario, previous_days, prior_profile)
        periods, blocked_total = {}, 0
        with replay_context(next_profile):
            for start, end, years in difference:
                if end != through:
                    raise ValueError('Unexpected new maturity date')
                if home:
                    ledger = change.model_replay.replay(change.replay_params(scenario,start,end))['frames']
                    actual = alternative = change.measure(start,end,years,ledger[-1]['equity'])
                    name = scenario['model']
                    period = home_period(home_before[str(years)][name],home_after[str(years)][name],
                                         [actual],sum(y==years for _,_,y in old_dates))
                    blocked = []
                else:
                    ledger, orders = change.cross_book(scenario,start,end)
                    relaxed, _ = change.cross_book(scenario,start,end,True,prior_end=prior,through=through)
                    actual = next(measure_entry(ledger,{years:len(ledger)-1},change.CAPITAL))
                    alternative = next(measure_entry(relaxed,{years:len(relaxed)-1},change.CAPITAL))
                    if old_dates != {(r['start'], r['end'], r['years']) for r in old}:
                        raise ValueError('December prior market windows do not match calendar')
                    baseline = [r for r in old if r['years'] == years]
                    period = change.compare_cohorts(baseline,baseline+[actual],baseline+[alternative])
                    blocked = [o for o in orders if o['day'] == through and o['reason'] == 'opening_halt']
                blocked_total += len(blocked)
                code = case_at(cases,scenario,start,end,years,'new',next_profile)
                period['newWindows'] = [dict(actual,case=code,blockedOrders=len(blocked),orders=blocked,
                                             haltEffectPnl=actual['pnl']-alternative['pnl'])]
                if include_drawdown:
                    period['newWindows'][0]['drawdown'] = maturity_drawdown(ledger)
                for label, profile in (('before',prior_profile),('after',next_profile)):
                    point = period[label]
                    point['worstCase'] = case_at(cases,scenario,point['worstStart'],point['worstEnd'],years,
                                                  'worst-'+label,profile)
                periods[years] = period
        if not home:
            diagnostic = control(scenario, cases, start=prior, halt=through, prior=prior, through=through,
                                 profile=next_profile, replay_context=replay_context)
            if diagnostic:
                controls.append(diagnostic)
        results.append(dict(scenario,periods=periods,newHaltBlockedOrders=blocked_total))
    if len(controls) != 2:
        raise ValueError('December halt controls differ')
    return dict(schemaVersion=2,oldThrough=str(prior),newThrough=str(through),newSessions=audit['addedSessions'],
                capital=str(change.CAPITAL),fees='base',annualTarget='0.04',scenarios=results,cases=cases,
                openingHalts=audit['openingHalts'],controls=controls,haltNotices=warnings,notes=notes)


def build(*, include_drawdown=False):
    return build_comparison(before, after, DEC09, DEC10, metrics_for_home(DEC09), metrics_for_home(DEC10),
                            include_drawdown=include_drawdown)


@lru_cache(maxsize=1)
def report():
    body = REPORT.read_bytes()
    if sha256(body).hexdigest() != REPORT_SHA:
        raise ValueError('December version comparison changed')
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
