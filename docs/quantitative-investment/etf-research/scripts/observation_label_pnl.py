"""Explain the verified difference between the two registered five-session allocations."""
from decimal import Decimal

from etf_research.baselines import SYMBOLS
from etf_research.observation_experiment import CAPITAL, HORIZON


def daily_components(book):
    orders = book['orders']
    opening_values = {
        symbol: Decimal(orders[symbol]['openCny']) * orders[symbol]['filled'] if symbol in orders else Decimal(0)
        for symbol in SYMBOLS
    }
    commission = Decimal(book['commissionCny'])
    slippage = Decimal(book['slippageCny'])
    prior_cash_with_receivable = CAPITAL - sum(opening_values.values()) - commission - slippage
    prior_values = opening_values
    prior_equity = CAPITAL
    rows = []
    for index, mark in enumerate(book['daily']):
        values = {symbol: Decimal(mark['marketValuesCny'][symbol]) for symbol in SYMBOLS}
        cash_with_receivable = Decimal(mark['cashCny']) + Decimal(mark['dividendReceivableCny'])
        equity = Decimal(mark['equityCny'])
        components = {
            **{symbol: values[symbol] - prior_values[symbol] for symbol in SYMBOLS},
            'dividends': cash_with_receivable - prior_cash_with_receivable,
            'commission': -commission if index == 0 else Decimal(0),
            'slippage': -slippage if index == 0 else Decimal(0),
        }
        if sum(components.values()) != equity - prior_equity:
            raise ValueError(f"Daily P&L components disagree with equity on {mark['day']}")
        rows.append((mark['day'], equity, components))
        prior_values, prior_cash_with_receivable, prior_equity = values, cash_with_receivable, equity
    return rows


def label_pnl_attribution(accounting):
    """Decompose actual fills and holdings, using cash plus receivables for dividends."""
    status = accounting['status']
    if status != 'sealed_label_reconciled':
        return dict(status='sealed_label_unavailable', accountingStatus=status, scenarios=None)
    sessions = accounting['verifiedPrefix']
    if len(sessions) != HORIZON:
        raise ValueError('A reconciled P&L attribution requires all five holding sessions')

    scenarios = {}
    for scenario, mix in accounting['cases']['stock_bond_50_50'].items():
        bond = accounting['cases']['bond_100'][scenario]
        mix_rows, bond_rows = daily_components(mix), daily_components(bond)
        daily = []
        total = {name: Decimal(0) for name in (*SYMBOLS, 'dividends', 'commission', 'slippage')}
        for session, (mix_day, mix_equity, mix_pnl), (bond_day, bond_equity, bond_pnl) in zip(
                sessions, mix_rows, bond_rows, strict=True):
            if session != mix_day or session != bond_day:
                raise ValueError('P&L attribution requires identical trading sessions')
            difference = {name: mix_pnl[name] - bond_pnl[name] for name in total}
            for name, amount in difference.items():
                total[name] += amount
            cumulative = sum(total.values())
            if cumulative != mix_equity - bond_equity:
                raise ValueError(f'Paired P&L components disagree with account equity on {session}')
            daily.append(dict(day=session, componentsCny={name: str(value) for name, value in difference.items()},
                              dailyDifferenceCny=str(sum(difference.values())), cumulativeDifferenceCny=str(cumulative)))
        scenarios[scenario] = dict(
            orders={'stock_bond_50_50': mix['orders'], 'bond_100': bond['orders']},
            daily=daily, totalComponentsCny={name: str(value) for name, value in total.items()},
            netPnlDifferenceCny=daily[-1]['cumulativeDifferenceCny'],
        )
    return dict(status='reconciled', scenarios=scenarios)
