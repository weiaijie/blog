"""Verified, buy-and-hold A-share research. The ETF accounts are independent."""
import argparse
from datetime import date, datetime
from decimal import Decimal as D, ROUND_CEILING, ROUND_DOWN, ROUND_HALF_UP
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from compare_three_markets import metrics
from etf_research.accounting import Costs, Dividend, InstrumentRules, Ledger, money
from etf_research.admission import completed_date, sessions_between
from etf_research.baselines import debit, guard_reason
from etf_research.data import RawBar
from etf_research.exchange_calendar import BASE_SHA, calendar_at
from etf_research.official_history import parse_dayk
from etf_research.publication import encoded, read, sha, verify_bundle

SYMBOL = '600900'
START, THROUGH = date(2025, 1, 2), date(2026, 12, 11)
PRICE_SNAPSHOT = ROOT / 'data/snapshots/2026-12-12-changjiang-unadjusted-prices'
NOTICE_SNAPSHOT = ROOT / 'data/snapshots/2026-12-12-a-share-stock-announcements'
USER_CONFIG = ROOT / 'config/a_share_research.json'
SITE_REPORT = ROOT / 'site/stock-research.json'
PRICE_SEAL = '6db9228d2f1a7217a8425bd42286aa9b7fbb2dea722c016921f39f2b9f5d0af0'
NOTICE_SEAL = 'f61a2f27683fd6857c3406f3d3cff4ad9d733de59500efddd9daa77c379690b5'
CAPITAL = D('100000')
LOT = 100
CENT = D('.01')
COSTS = Costs(D('.0003'), D('5'), D('5'), D('.0005'))
TRANSFER_RATE = D('.00001')
SOURCES = {
    'sse': 'https://yunhq.sse.com.cn:32042/v1/sh1/dayk/600900?begin=0&end=-1&period=day',
    'sina': ('https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/'
             'CN_MarketData.getKLineData?symbol=sh600900&scale=240&ma=no&datalen=700'),
    'tencent': 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh600900,day,2025-01-02,2026-12-11,500,',
}


def cny(value):
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP))


def pct(value):
    return str((100 * value).quantize(D('.0001'), rounding=ROUND_HALF_UP))


def checked_source(folder, evidence, name):
    row = evidence[name]
    path = folder / (name + '.body')
    before, after = (datetime.fromisoformat(row[key]) for key in ('requestedAt', 'readyAt'))
    if (row['url'] != SOURCES[name] or row['finalUrl'] != row['url'] or row['status'] != 200
            or row['bytes'] != path.stat().st_size or row['sha256'] != sha(path)
            or before > after or completed_date(before) < THROUGH):
        raise ValueError('The selected quote source does not match the sealed receipt: ' + name)
    return path.read_bytes(), after


def shares_volume(value):
    volume = D(value)
    if not volume.is_finite() or volume <= 0 or volume != volume.to_integral_value():
        raise ValueError('Stock volume must be positive integral shares')
    return int(volume)


def verified_quotes():
    if sha(PRICE_SNAPSHOT / 'manifest.json') != PRICE_SEAL:
        raise ValueError('The stock quote seal differs from the reviewed study')
    verify_bundle(PRICE_SNAPSHOT)
    receipts = read(PRICE_SNAPSHOT / 'requests.json')
    official, sse_ready = checked_source(PRICE_SNAPSHOT, receipts, 'sse')
    sina, sina_ready = checked_source(PRICE_SNAPSHOT, receipts, 'sina')
    tencent, tencent_ready = checked_source(PRICE_SNAPSHOT, receipts, 'tencent')
    ready = max(sse_ready, sina_ready, tencent_ready)
    calendar = calendar_at(ROOT, ready, pinned=BASE_SHA)
    days = sessions_between(calendar.ranges, START, THROUGH)

    official_bars = {day: RawBar(day, **values) for day, values in parse_dayk(official, SYMBOL).items()}
    official_volume = {date.fromisoformat(f'{str(row[0])[:4]}-{str(row[0])[4:6]}-{str(row[0])[6:]}'):
                       row[5] for row in json.loads(official)['kline']}
    sina_rows = json.loads(sina)
    sina_days = [date.fromisoformat(row['day']) for row in sina_rows]
    if sina_days != sorted(set(sina_days)):
        raise ValueError('Sina history is unordered or duplicated')
    open_high_low_close = ('open', 'high', 'low', 'close')
    sina_bars = {day: RawBar(day, *(D(row[key]) for key in open_high_low_close))
                 for day, row in zip(sina_days, sina_rows)}
    sina_volume = {day: row['volume'] for day, row in zip(sina_days, sina_rows)}
    payload = json.loads(tencent)
    if payload['code'] != 0 or set(payload['data']) != {'sh' + SYMBOL}:
        raise ValueError('Tencent did not return the requested stock')
    values = payload['data']['sh' + SYMBOL]
    if 'qfqday' in values or 'hfqday' in values:
        raise ValueError('Tencent returned adjusted stock history')
    tencent_rows = values['day']
    tencent_days = [date.fromisoformat(row[0]) for row in tencent_rows]
    if tencent_days != sorted(set(tencent_days)):
        raise ValueError('Tencent history is unordered or duplicated')
    tencent_prices = {day: RawBar(day, *(D(row[index]) for index in (1, 3, 4, 2)))
                      for day, row in zip(tencent_days, tencent_rows)}
    for source in (official_bars, sina_bars, tencent_prices):
        if tuple(day for day in source if START <= day <= THROUGH) != days:
            raise ValueError('Stock history has a missing or extra exchange session')
    for day in days:
        bar = official_bars[day]
        if bar != sina_bars[day] or bar != tencent_prices[day]:
            raise ValueError(f'Three-source raw OHLC mismatch on {day}')
        if any(value % CENT for value in (bar.open, bar.high, bar.low, bar.close)):
            raise ValueError(f'Price violates the ordinary A-share tick on {day}')
        if shares_volume(official_volume[day]) != shares_volume(sina_volume[day]):
            raise ValueError(f'SSE and Sina volume mismatch on {day}')
    return days, {day: official_bars[day] for day in days}, ready, calendar.digest


def verified_dividends():
    if sha(NOTICE_SNAPSHOT / 'manifest.json') != NOTICE_SEAL:
        raise ValueError('The company announcement seal differs from the reviewed study')
    verify_bundle(NOTICE_SNAPSHOT)
    coverage = read(NOTICE_SNAPSHOT / 'coverage.json')
    if (coverage['symbol'] != SYMBOL or coverage['dateFrom'] != str(START)
            or coverage['dateTo'] != str(THROUGH) or coverage['lastPageHasMore'] is not False
            or coverage['announcedSplitsOrStockDividendsFound'] is not False
            or coverage['implementedCorporateActionCount'] != coverage['implementedCashDividendCount']):
        raise ValueError('The launch study needs reviewed cash-only distributions for its full calendar')
    rows = read(NOTICE_SNAPSHOT / 'events.json')
    dividends = []
    for row in rows:
        source = NOTICE_SNAPSHOT / row['file']
        if (source.parent != NOTICE_SNAPSHOT or not source.is_file()
                or not source.read_bytes().startswith(b'%PDF') or not row['source'].startswith('https://')
                or row['symbol'] != SYMBOL):
            raise ValueError('Cash dividend does not resolve to a sealed issuer PDF')
        dates = (date.fromisoformat(row[name]) for name in ('announcementDate', 'recordDate', 'exDate', 'payDate'))
        dividend = Dividend(SYMBOL, *dates, row['perShare'])
        if not START <= dividend.record_date <= dividend.pay_date <= THROUGH:
            raise ValueError('Sealed dividend lies outside this pilot')
        dividends.append(dividend)
    if len(dividends) != 4 or len(set(item.key for item in dividends)) != len(dividends):
        raise ValueError('Expected four distinct reviewed cash distributions for this pilot')
    if (len(dividends) != coverage['implementedCashDividendCount']
            or sum(event.per_share for event in dividends) != D(coverage['totalPretaxCashPerShare'])):
        raise ValueError('Dividend events do not match their reviewed coverage')
    return tuple(dividends), rows, coverage


def entry_schedule(days, policy, capital):
    if policy == 'single':
        return {days[1]: capital}
    if policy != 'monthly':
        raise ValueError('Unknown buying method')
    changes = [day for previous, day in zip(days, days[1:]) if previous.month != day.month]
    first, second = changes[:2]
    part = (capital / 3).quantize(CENT, rounding=ROUND_DOWN)
    return {days[1]: part, first: part, second: capital - 2 * part}


def transfer_fee(notional):
    return (notional * TRANSFER_RATE).quantize(CENT, rounding=ROUND_HALF_UP)


def execute_entry(ledger, bar, prior_bar, budget):
    fill = (bar.open * (1 + COSTS.slippage_bps / 10000)).quantize(CENT, rounding=ROUND_CEILING)
    reason = guard_reason(bar.open, prior_bar.close, fill, ex_day=any(
        event.ex_date == bar.day and event.announcement_date < bar.day for event in ledger.dividends))
    if reason is None and (bar.low == bar.high or not bar.low <= fill <= bar.high):
        reason = 'modeled_price_unconfirmed_in_daily_range'
    cash = min(budget, ledger.available_cash)
    base = dict(day=str(bar.day), signalDay=str(prior_bar.day), budgetCny=cny(budget),
                rawPrice=cny(bar.open), fillPrice=cny(fill))
    if reason is None:
        units = int(cash // (LOT * fill)) * LOT
        while units and debit(units, fill, COSTS) + transfer_fee(units * fill) > cash:
            units -= LOT
        if units:
            trade = ledger.trade(SYMBOL, 'buy', units, bar.open, signal_date=prior_bar.day)
            if trade['fill_price'] != fill:
                raise ValueError('Budget and ledger disagree on the fill price')
            fee = transfer_fee(trade['notional'])
            ledger.cash -= fee
            return dict(base, reason='modeled_buy', shares=units, notionalCny=cny(trade['notional']),
                        commissionCny=cny(trade['commission']), transferFeeCny=cny(fee),
                        slippageCny=cny((fill - bar.open) * units),
                        totalDebitCny=cny(trade['notional'] + trade['commission'] + fee))
        reason = 'cash_below_one_lot'
    return dict(base, reason=reason, shares=0, notionalCny='0.00', commissionCny='0.00',
                transferFeeCny='0.00', slippageCny='0.00', totalDebitCny='0.00')


def simulate(days, bars, events, capital, policy):
    schedule = entry_schedule(days, policy, capital)
    ledger = Ledger(days, events, cash=capital, holdings={}, costs=COSTS, lot_size=LOT,
                    instruments={SYMBOL: InstrumentRules(LOT, CENT, False)})
    curve, daily, orders = [], [], []
    peak = capital
    for i, day in enumerate(days):
        ledger.open_session(day)
        if day in schedule:
            orders.append(execute_entry(ledger, bars[day], bars[days[i - 1]], schedule[day]))
        ledger.close_session()
        value = ledger.equity({SYMBOL: bars[day].close})
        peak = max(peak, value)
        curve.append((str(day), cny(value), pct(value / peak - 1)))
        daily.append(dict(date=day, equity=value))
    risk = metrics(daily)
    ending_equity = daily[-1]['equity']
    units = ledger.holdings.get(SYMBOL, 0)
    for key in ('commissionCny', 'transferFeeCny', 'slippageCny'):
        if any(D(order[key]) < 0 for order in orders):
            raise ValueError('Invalid negative cost in a purchase')
    commission = sum((D(row['commissionCny']) for row in orders), D(0))
    transfers = sum((D(row['transferFeeCny']) for row in orders), D(0))
    slippage = sum((D(row['slippageCny']) for row in orders), D(0))
    market_value = units * bars[days[-1]].close
    raw_buys = sum((row['shares'] * D(row['rawPrice']) for row in orders), D(0))
    dividends = sum((row['amount'] for row in ledger.journal if row['kind'] == 'dividend_paid'), D(0))
    pending = sum(ledger.receivables.values(), D(0))
    price_pnl = market_value - raw_buys
    pnl = ending_equity - capital
    if pnl != price_pnl + dividends + pending - commission - transfers - slippage:
        raise ValueError('Account equity did not reconcile to price, dividends and costs')
    journal = [dict(day=str(item['day']), amountCny=cny(item['amount']))
               for item in ledger.journal if item['kind'] == 'dividend_paid']
    return dict(id=policy, label={'single': '一次建仓', 'monthly': '按月分三批'}[policy],
                endingEquityCny=cny(ending_equity), pnlCny=cny(pnl), returnPct=pct(risk['total_return']),
                maxDrawdownPct=pct(risk['max_drawdown']), peak=str(risk['peak']), trough=str(risk['trough']),
                recovery=str(risk['recovery']) if risk['recovery'] is not None else None,
                finalShares=units, cashCny=cny(ledger.cash), marketValueCny=cny(market_value), orders=orders,
                dividendPayments=journal, daily=curve,
                attribution=dict(pricePnlCny=cny(price_pnl), dividendsCny=cny(dividends),
                                 pendingDividendCny=cny(pending), commissionCny=cny(commission),
                                 transferFeesCny=cny(transfers), slippageCny=cny(slippage)))


def valuation(study, close):
    basis = study['valuationBasis']
    profits = {row['period']: D(row['netIncomeCny']) for row in study['financials']}
    latest = profits['2026-ytd-09']
    annual = profits['2025-fy']
    ttm = annual + latest - D(basis['priorNineMonthNetIncomeCny'])
    shares = D(basis['shareCount'])
    if min(close, ttm, shares, annual) <= 0:
        raise ValueError('Valuation requires positive price, shares and earnings')
    result = dict(priceDay=str(THROUGH), closeCny=cny(close), reportDate=basis['reportDate'],
                  ttmNetIncomeCny=cny(ttm), ttmPe=str((close*shares/ttm).quantize(D('.0001'))),
                  historyDividendYieldPct=pct(D(basis['fiscalYearDividendPerShareCny'])/close),
                  payoutRatio2025Pct=pct(D(basis['fiscalYearDividendTotalCny'])/annual),
                  source=next(row['source'] for row in study['financials'] if row['period'] == '2026-ytd-09'))
    if basis.get('operatingCashFlowYtdCny'):
        result.update(operatingCashFlowYtdCny=basis['operatingCashFlowYtdCny'],
                      operatingCashFlowYoyPct=basis['operatingCashFlowYoyPct'])
    if basis.get('totalLiabilitiesCny') and basis.get('totalAssetsCny'):
        result['liabilitiesToAssetsPct'] = pct(D(basis['totalLiabilitiesCny'])/D(basis['totalAssetsCny']))
    return result


def research_report(capital):
    capital = money(capital, positive=True)
    if capital % CENT or capital > D('100000000'):
        raise ValueError('本金须精确到分且不超过一亿元')
    days, bars, checked_at, calendar_sha = verified_quotes()
    dividends, records, notices = verified_dividends()
    study = read(USER_CONFIG)
    if (study['symbol'] != SYMBOL or {row['code'] for row in study['banks']} !=
            {'601398', '601288', '601988', '601939'}):
        raise ValueError('The study must use 600900 and only the four named banks')
    candles = [(str(day), float(bar.open), float(bar.high), float(bar.low), float(bar.close))
               for day, bar in bars.items()]
    return dict(study, asOf=str(THROUGH), simulated=True, valuation=valuation(study, bars[THROUGH].close),
        coverage=dict(
        {'from': str(START)}, through=str(THROUGH), sessions=len(days),
        sources=['上交所', '新浪财经', '腾讯财经'], volumeSources=['上交所', '新浪财经'],
        quoteReadyAt=checked_at.isoformat(), calendarSha256=calendar_sha,
        priceManifestSha256=sha(PRICE_SNAPSHOT / 'manifest.json'),
        noticeManifestSha256=NOTICE_SEAL, noticeReadyAt=notices['checkedAt'],
        officialAnnouncementCount=notices['catalogAnnouncements']),
        assumptions=dict(initialCashCny=cny(capital), commissionRate=str(COSTS.commission_rate),
                         minimumCommissionCny=cny(COSTS.minimum_commission),
                         slippageBps=str(COSTS.slippage_bps), transferRate=str(TRANSFER_RATE)),
        candles=candles, dividendEvents=records,
        scenarios=[simulate(days, bars, dividends, capital, kind) for kind in ('single', 'monthly')],
        limitations=[
            '第一个交易日收盘后确定次日买入。分批随后按两个月首个交易日买入，按起始本金等分，各批余款和分红留现金。',
            '收盘权益含已到账税前股息，扣买入佣金、过户费和滑点。期末继续持仓，未发生卖出印花税或股息个人所得税扣缴。',
            '开盘价加模型滑点并向上取整到分。日线价格范围可用于排除不合理价格，盘中停复牌完整性、排队和真实成交未知。',
            '可比水电股和四大行现阶段仅提供正式公告核对的财务对照，各自历史模拟等待同口径行情和公司行动验收。',
        ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capital', type=D, default=CAPITAL)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--verify', action='store_true')
    action.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = research_report(args.capital)
    coverage = result['coverage']
    body = encoded(result)
    if args.verify:
        if body != SITE_REPORT.read_bytes():
            raise ValueError('The stock workbench snapshot differs from offline reproduction')
        print(f"Verified {result['symbol']}, {coverage['sessions']} sessions, {len(result['scenarios'])} paths")
    elif args.output:
        with args.output.open('xb') as stream:
            stream.write(body)
    else:
        sys.stdout.buffer.write(body)


if __name__ == '__main__':
    main()
