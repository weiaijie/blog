"""Align archived cross-border prices and reference values to their documented clocks."""
from decimal import Decimal
from hashlib import sha256
import json

from etf_research.policy_events import instant

US_READY = instant('2026-12-11T19:32:34+08:00')
HK_READY = instant('2026-12-11T19:44:20+08:00')
FX_READY = instant('2026-12-11T18:08:25.022646+08:00')
US_NAV = 'reports/2026-12-11-us-etf-nav-public-chronology/observations.json'
HK_NAV = 'reports/2026-12-11-hk-etf-nav-public-chronology/observations.json'
US_FIRST = 'reports/2026-12-11-us-etf-nav-after-close/observations.json'
FX = 'reports/2026-12-11-etf-cross-border-timing/fx.json'
HK_UPDATE = 'reports/2026-12-11-hk-etf-nav-evening/nav.json'
US_UPDATE = 'reports/2026-12-11-us-etf-nav-evening/nav.json'
DAYS = ('2026-12-10', '2026-12-11')
NAMES = {'159920':'恒生指数 ETF', '513180':'恒生科技 ETF', '513500':'标普500 ETF', '513100':'纳斯达克100 ETF'}


def read_checked(root, path, expected):
    body = (root / path).read_bytes()
    if sha256(body).hexdigest() != expected:
        raise ValueError(f'Cross-border evidence changed: {path}')
    return json.loads(body)


def gap_pct(close, reference):
    return f'{(Decimal(close) / Decimal(reference) - 1) * 100:.6f}'


def project_quote(code, day, source, evidence, prior):
    is_us = code in ('513500', '513100')
    gap_key = 'synchronizedPremiumAt1500Pct' if is_us else 'preciseRealtimeNavPremiumAt1500Pct'
    if evidence['latestPublicNavAt1500Cny'] is not None or evidence[gap_key] is not None:
        raise ValueError('Timed official NAV needs its own documented publication proof')
    close = evidence['closeCny']
    nav = evidence['officialSameValuationDayNavCny']
    same = None
    if nav is not None:
        actual = (prior['quotes'][code][day]['matchedAvailableBy'] if is_us
                  else max((evidence['camcReceivedAt'], evidence['csrcReceivedAt']), key=instant))
        same = dict(valueCny=nav, observedAt=actual, gapPct=gap_pct(close, nav), independentMatch=True)
        if same['gapPct'] != evidence['retrospectiveNavPremiumPct']:
            raise ValueError('Archived same-day NAV gap differs')
    basket = evidence['creationRedemptionList'] if is_us else evidence['pcf']
    official_iopv = evidence['exchangeDailyIopvCny'] if is_us else evidence['dailyIopvCny']
    basket_gap = gap_pct(close, basket['unitNavCny'])
    iopv_gap = gap_pct(close, official_iopv)
    if basket_gap != evidence['closeVsPcfNavPct'] or iopv_gap != evidence['closeVsDailyIopvPct']:
        raise ValueError('Archived basket or indicative value gap differs')
    creation = dict(navCny=basket['unitNavCny'], valuationDay=basket['valuationDay'], gapPct=basket_gap,
                    lastModifiedAt=basket['fileLastModifiedAt' if is_us else 'exchangeFileLastModifiedAt'])
    minute = evidence.get('nativeMinuteAt1500')
    native = None
    if minute is not None:
        amount = minute['minuteIopvCny']
        native = dict(valueCny=amount, gapPct=gap_pct(close, amount), minuteLabel=minute['labelledMinute'],
                      disseminatedAt=minute['iopvDisseminationSecond'], observedAt=minute['receivedAt'])
        if (native['gapPct'] != minute['closeVsMinuteIopvPct'] or minute['priceCny'] != close
                or instant(native['minuteLabel']) != instant(day + 'T15:00:00+08:00')):
            raise ValueError('Minute price or indicative value differs')
    return dict(code=code, name=NAMES[code], tradingDay=day, localCloseAt=day + 'T15:00:00+08:00',
                closeCny=close, sameValuationNav=same, navKnownAtClose=None, closingNavPremiumPct=None,
                creationBasket=creation, minuteIopv=native,
                dayIopv=dict(valueCny=official_iopv, gapPct=iopv_gap, disseminatedAt=None),
                sourcePath=source.replace('observations.json', 'README.md'))


def apply_evening(rows, evidence, allowed, source):
    day = evidence['tradingDay']
    if set(evidence['funds']) != allowed or day not in DAYS:
        raise ValueError('Unexpected evening NAV evidence scope')
    matched = set()
    for entry in rows:
        code = entry['code']
        if code not in allowed or entry['tradingDay'] != day:
            continue
        nav = evidence['funds'][code]
        if (entry['sameValuationNav'] is not None or not
                instant(entry['localCloseAt']) < instant(nav['previousEmptyAt']) < instant(nav['observedAt'])
                <= instant(evidence['availableBy'])):
            raise ValueError('Unexpected evening NAV observation sequence')
        entry['sameValuationNav'] = dict(valueCny=nav['valueCny'], observedAt=nav['observedAt'],
                                        gapPct=gap_pct(entry['closeCny'], nav['valueCny']),
                                        independentMatch=nav['independentMatch'], previousEmptyAt=nav['previousEmptyAt'],
                                        sourcePath=source.replace('nav.json', 'README.md'))
        matched.add(code)
    if matched != allowed:
        raise ValueError('Evening NAV does not match a sealed quote')


def timing_report(root, observed):
    rows = []
    sources = []
    rates = []
    if observed >= FX_READY:
        fx = read_checked(root, FX, 'f8f7bdcbe2d21ec326b5c747de31decad92a7b8e8e06c704fb2bc0389229283b')
        rates = [row for row in fx['rates'] if instant(row['observedAt']) <= observed]
        sources.append(dict(label='中国外汇交易中心人民币汇率', path=FX.replace('fx.json', 'README.md')))
    for ready, source, digest, label in (
        (US_READY, US_NAV, '09397756e99687b6ec231961ee0f97725ac55c2c63367d391578e12e5a509dfa', '标普与纳指原始时点记录'),
        (HK_READY, HK_NAV, 'a00a74afa482675d18ae2e00327902e332c37f8e195260383f48da19aad62a1b', '恒生与恒生科技原始时点记录'),
    ):
        if observed < ready:
            continue
        chronological = read_checked(root, source, digest)
        prior = (read_checked(root, US_FIRST, '35a21b290b41ae0e052908a4d8e40892b16bc66b386c4d5f39a98dbec26f0461')
                 if source == US_NAV else None)
        for code, daily in chronological['quotes'].items():
            rows.extend(project_quote(code, day, source, daily[day], prior) for day in DAYS)
        sources.append(dict(label=label, path=source.replace('observations.json', 'README.md')))
    for ready, source, digest, codes, label in (
        (instant('2026-12-11T20:20:29.777354+08:00'), HK_UPDATE,
         '4fd4a8b5290f1bfb115634158ce851fcf2cf994c93c4e57b6a5eec621356b2b3',
         {'159920', '513180'}, '港股 ETF 晚间正式净值'),
        (instant('2026-12-11T12:21:11.094765+00:00'), US_UPDATE,
         'c8e246a38ab36340777649bd37f9eec10b9b6bdfd611b3424d35c82e7868e216',
         {'513100'}, '纳指 ETF 晚间正式净值'),
    ):
        if observed < ready:
            continue
        evidence = read_checked(root, source, digest)
        if instant(evidence['availableBy']) != ready:
            raise ValueError('Unexpected evening NAV evidence timestamp')
        apply_evening(rows, evidence, codes, source)
        sources.append(dict(label=label, path=source.replace('nav.json', 'README.md')))
    rows.sort(key=lambda item: (item['tradingDay'], item['code']))
    return dict(asOf=observed.isoformat(), rows=rows, fxRows=rates, sources=sources)
