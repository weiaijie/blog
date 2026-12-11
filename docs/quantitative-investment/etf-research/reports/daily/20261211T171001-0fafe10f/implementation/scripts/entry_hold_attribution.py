"""Reconcile paired ETF accounts and inspect realized short reentries."""
from decimal import Decimal as D

from multifactor_strategy import BOND, STOCK
from overlay_attribution import PARTS, cumulative_ledger, daily_gap, interval


SYMBOLS = (STOCK, BOND)
STOCK_UNITS = 'units_' + STOCK
EFFECTS = ('capturedUpside', 'extraDownside', 'avoidedDownside', 'missedUpside')


def quick_reentries(daily):
    """Yield actual clearing and first reentry offsets at most five sessions apart."""
    cleared = None
    for i in range(1, len(daily)):
        held_before = daily[i - 1][STOCK_UNITS] > 0
        held_now = daily[i][STOCK_UNITS] > 0
        if held_before and not held_now:
            cleared = i
        elif held_now and not held_before and cleared is not None:
            if i - cleared <= 5:
                yield cleared, i
            cleared = None


def _domestic_breakdown(change):
    return dict(change, byEtf={symbol: change['byEtf'][symbol] for symbol in SYMBOLS})


def _trading_cost(change):
    totals = change['totals']
    return -totals['commission'] - totals['slippage']


def _stock_price_effect(ctx, days, target, reference, clear, buy):
    """Split stock price P&L by relative share exposure and price direction."""
    effects = dict.fromkeys(EFFECTS, D(0))
    for i in range(clear, buy + 1):
        prev, day = days[i - 1], days[i]
        bar = ctx.bars[STOCK][day]
        prev_close = ctx.bars[STOCK][prev].close
        before = target[i - 1][STOCK_UNITS] - reference[i - 1][STOCK_UNITS]
        after = target[i][STOCK_UNITS] - reference[i][STOCK_UNITS]
        for units, price_move in ((before, bar.open - prev_close), (after, bar.close - bar.open)):
            if not (units and price_move):
                continue
            if units > 0:
                key = 'capturedUpside' if price_move > 0 else 'extraDownside'
            else:
                key = 'missedUpside' if price_move > 0 else 'avoidedDownside'
            effects[key] += units * price_move
    return effects


def _static_hold(ctx, days, reference, clear, buy, rows_by_date):
    """Hold the reference's shares from the prior close through the repurchase close."""
    opening, closing = days[clear - 1], days[buy]
    position = reference[clear - 1]
    price = {symbol: position['units_' + symbol]
             * (ctx.bars[symbol][closing].close - ctx.bars[symbol][opening].close)
             for symbol in SYMBOLS}
    dividends = dict.fromkeys(SYMBOLS, D(0))
    for event in ctx.events:
        if event.symbol not in SYMBOLS or not opening < event.ex_date <= closing:
            continue
        if event.record_date <= opening:
            # Existing distribution claims belong to the recorded position,
            # including zero claims for an independent window opened later.
            units = rows_by_date.get(event.record_date, {}).get('units_' + event.symbol, 0)
        else:
            units = position['units_' + event.symbol]
        dividends[event.symbol] += units * event.per_share
    equity = position['equity'] + sum(price.values()) + sum(dividends.values())
    return dict(equity=equity, price=price, dividend=dividends,
                delta=reference[buy]['equity'] - equity)


def _episodes(ctx, model, reference, books, ledgers, days, total_gap):
    target = books[model][0]
    previous = books[reference][0]
    previous_by_date = {row['date']: row for row in previous}
    episodes = []
    for clear, buy in quick_reentries(previous):
        start, end = days[clear - 1], days[buy]
        results = interval(ledgers, start, end)
        delta = _domestic_breakdown(results['differences'][model + '-' + reference])
        effects = _stock_price_effect(ctx, days, target, previous, clear, buy)
        if sum(effects.values()) != delta['byEtf'][STOCK]['price']:
            raise ValueError(f'Short-reentry stock price gap does not reconcile on {end}')
        hold = _static_hold(ctx, days, previous, clear, buy, previous_by_date)
        held_days = sum(row[STOCK_UNITS] > 0 for row in target[clear:buy])
        sessions = buy - clear
        still_held = target[clear - 1][STOCK_UNITS] > 0 and held_days == sessions
        episodes.append(dict(
            exitDate=days[clear], reentryDate=end, flatSessions=sessions,
            startingClose=start, modelHeldSessions=held_days,
            modelHeldAtExit=target[clear][STOCK_UNITS] > 0,
            modelStillHeldThroughout=still_held,
            referenceSharesSold=previous[clear - 1][STOCK_UNITS],
            referenceSharesRepurchased=previous[buy][STOCK_UNITS],
            stockOpenReturn=ctx.bars[STOCK][end].open / ctx.bars[STOCK][days[clear]].open - 1,
            referenceTradingCosts=_trading_cost(results['accounts'][reference]),
            modelTradingCosts=_trading_cost(results['accounts'][model]),
            netPathDifference=delta['accountChange'],
            staticHoldEquity=hold['equity'], staticHoldDelta=hold['delta'],
            staticHoldPrice=hold['price'], staticHoldDividend=hold['dividend'],
            stockPriceEffect=effects, difference=delta,
        ))
    count_model = sum(1 for _ in quick_reentries(target))
    continued = sum(row['modelStillHeldThroughout'] for row in episodes)
    never = sum(row['modelHeldSessions'] == 0 for row in episodes)
    amounts = ('referenceTradingCosts', 'modelTradingCosts', 'netPathDifference', 'staticHoldDelta')
    totals = {k: sum((episode[k] for episode in episodes), D(0)) for k in amounts}
    stock = {k: sum((episode['stockPriceEffect'][k] for episode in episodes), D(0)) for k in EFFECTS}
    return dict(
        count=len(episodes), modelCount=count_model, fewerEpisodes=len(episodes) - count_model,
        modelStillHeldThroughout=continued, modelNeverHeld=never,
        modelHeldPartly=len(episodes) - continued - never,
        outsideEpisodesGap=total_gap - totals['netPathDifference'],
        stockPriceEffect=stock, episodes=episodes, **totals,
    )


def paired(ctx, model, reference, books, *, include_days=True):
    """Use existing simulator books on the identical, cash-start interval."""
    if model == reference:
        raise ValueError('Attribution requires two distinct models')
    target, previous = books[model][0], books[reference][0]
    days = tuple(row['date'] for row in target)
    if (not days or tuple(sorted(set(days))) != days
            or tuple(row['date'] for row in previous) != days):
        raise ValueError('Attribution requires identical ordered account dates')
    if any(rows[0]['equity'] != ctx.initial for rows in (target, previous)):
        raise ValueError('Attribution requires equal opening capital')
    ledgers = {
        name: cumulative_ledger(books[name][0], books[name][1], ctx.bars, ctx.events)
        for name in (model, reference)
    }
    holding = interval(ledgers, days[0], days[-1])['differences'][model + '-' + reference]
    gap = daily_gap(ledgers[model], ledgers[reference], holding)
    result = dict(
        model=model, reference=reference, start=days[0], end=days[-1],
        difference=_domestic_breakdown(holding), increases=gap['increases'], decreases=gap['decreases'],
        shortReentries=_episodes(ctx, model, reference, books, ledgers, days, holding['accountChange']),
    )
    if include_days:
        running = {symbol: dict.fromkeys(PARTS, D(0)) for symbol in SYMBOLS}
        for row, model_day, reference_day in zip(gap['days'], target, previous, strict=True):
            row['byEtf'] = {symbol: row['byEtf'][symbol] for symbol in SYMBOLS}
            for symbol, totals in running.items():
                for k in PARTS:
                    totals[k] += row['byEtf'][symbol][k]
            by_etf = {symbol: dict(**totals, net=sum(totals.values())) for symbol, totals in running.items()}
            cumulative_totals = {k: sum(totals[k] for totals in by_etf.values()) for k in (*PARTS, 'net')}
            if cumulative_totals['net'] != row['cumulative']:
                raise ValueError(f"Cumulative domestic ETF gap does not reconcile on {row['date']}")
            row.update(cumulativeByEtf=by_etf, cumulativeTotals=cumulative_totals,
                       modelEquity=model_day['equity'], referenceEquity=reference_day['equity'])
        result['days'] = gap['days']
    return result
