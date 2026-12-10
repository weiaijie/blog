"""Compare daily and entry-only confirmations on independent cash-start accounts."""
from bisect import bisect_left
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import interactive_backtest as work
import technical_factors
from compare_three_markets import SCENARIOS, simulate
from multifactor_strategy import BOND, STOCK
from research_profile import NOV27, using


MODELS = (
    'bonds', 'balanced', 'base', 'volume_daily', 'volume_entry',
    'rise_entry', 'both_entry', 'kdj_daily', 'kdj_entry',
)
ALLOCATIONS = {'balanced': {STOCK: 2, BOND: 2}, 'bonds': {BOND: 1}}


@dataclass(frozen=True)
class Context:
    days: tuple[date, ...]
    initial: Decimal
    bars: dict
    events: tuple
    signals: dict
    halts: set
    fees: str


def prepare(start, end, capital='100000', fees='base'):
    """Share only market observations across windows, including recursive warm-up."""
    params = dict(start=start, end=end, capital=capital, fees=fees,
                  weights='1,0,0,1', rebalance='hold')
    with using(NOV27):
        days, initial, _ = work.configured_replay(params)
        base, _, bars, halts = work.inputs()
        history = base.sessions[:base.sessions.index(days[0])]
        if len(history) < 120:
            raise work.InputError('三因子需要起点前至少 120 个收盘。')
        events = tuple(e for e in base.dividends if e.announcement_date <= days[-1])
        # The existing technical model computes and checks both volume and KDJ.
        observations, _ = technical_factors.technical_schedule(
            history, days, days, bars, events, 'multifactor_volume_v1')
    signals = {}
    for day, item in observations.items():
        metrics = item['gate']['metrics']
        signals[day] = {
            'votes': item['votes'],
            **{f['key']: f['value'] for f in item['factors'][:3]},
            **{key: metrics[key] for key in ('volumeRatio', 'return', 'k', 'd')},
        }
    return Context(days, initial, bars, events, signals, halts, fees)


def _confirmation(model, signal):
    if model == 'volume_entry':
        return signal['volumeRatio'] > 1
    if model == 'rise_entry':
        return signal['return'] > 0
    if model in ('volume_daily', 'both_entry'):
        return signal['volumeRatio'] > 1 and signal['return'] > 0
    if model in ('kdj_daily', 'kdj_entry'):
        return signal['k'] > signal['d']
    return None


def run(ctx, model, days=None):
    """Replay a contiguous window with its own ledger and first target."""
    if model not in MODELS:
        raise work.InputError('未知的入场与持有实验模型。')
    sessions = ctx.days if days is None else tuple(days)
    if not sessions:
        raise work.InputError('回放至少需要一个已核验交易日。')
    start = bisect_left(ctx.days, sessions[0])
    if sessions != ctx.days[start:start + len(sessions)]:
        raise work.InputError('回放区间须为已核验日历中的连续交易日。')

    decisions = {}
    previous = None
    entry_only = model.endswith('_entry')

    def on_close(row):
        nonlocal previous
        day = row['date']
        holding = row['units_' + STOCK] > 0
        signal = ctx.signals[day]
        passed = _confirmation(model, signal)
        if model in ALLOCATIONS:
            regime = model
        else:
            eligible = passed is None or passed or (entry_only and holding)
            regime = 'balanced' if signal['votes'] >= 2 and eligible else 'bonds'
        transition = 'initial' if previous is None else 'hold' if previous == regime else 'switch'
        decisions[day] = dict(regime=regime, transition=transition, passed=passed, holding=holding)
        previous = regime
        # A blocked order leaves actual holdings intact. The next order still
        # requires a new target transition under the original execution policy.
        return ALLOCATIONS[regime] if transition != 'hold' else None

    daily, orders = simulate(
        sessions, ctx.bars, ctx.events, ctx.halts, ALLOCATIONS['balanced'],
        initial=ctx.initial, costs=SCENARIOS[ctx.fees], rebalance='hold', on_close=on_close)
    return daily, orders, decisions
