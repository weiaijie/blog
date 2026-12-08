"""Offline admission of November 27 using same-day quotes and a later SSE register."""
from datetime import date
from functools import lru_cache

import nov23_market_data as extension
import nov26_market_data as previous
from technical_factors import admit_volume

THROUGH = date(2026, 11, 27)
MARKET = '20261127T171800-close1127'
CONTROL = '20261127T171800-control1127'
RECHECK = '20261130T105657-close1127'
RECHECK_CONTROL = '20261130T105657-control1127'
DOMESTIC = '20261127T170315-58f85234-prices'
OFFICIAL = '20261127T170315-58f85234-official'
SEALS = {
    MARKET: '1e7f0b522eb084f52e091cd9242ae09a88e58b4d076db259afee334efc1f7a73',
    CONTROL: '57636158633913197f578d44190f56a9672857fe42277616b911bcfef43d7620',
    RECHECK: '7c12ede76864882bc726de10564d5b06d1038caec9d7d7eef4c229ff7d8ecd4d',
    RECHECK_CONTROL: '5270e246ec7158c72e34411ae8dcbdcbe29a8a562636632d1a97939d976317d0',
    DOMESTIC: '0351719fe6ce15d4fec284cb6d180eae68e9a4c634ccccd896234f32d117dbaf',
    OFFICIAL: 'a38f67bad96d20e9126d1268c79650ef158bd41ef26a4411df721ed7d8d22001',
}
EXPECTED_NOTICE = '4e2dfe055e8288a010ebb1fe7682577fbfe7782be6b4abfd8c2d609605676193'


@lru_cache(maxsize=1)
def admitted():
    same_day = extension.extension_records(THROUGH, THROUGH, MARKET, CONTROL, SEALS)
    rechecked = extension.extension_records(THROUGH, THROUGH, RECHECK, RECHECK_CONTROL, SEALS)
    records = dict(same_day)
    for name in ('register_all', 'register_513500'):
        records[name] = rechecked[name]
    result, audit, volume = extension.extend(previous, THROUGH, records, DOMESTIC, OFFICIAL, SEALS)
    if len(audit['notices']) != 2 or any(
        (row['kind'], row['sha256']) != ('premium_warning', EXPECTED_NOTICE)
        for row in audit['notices']
    ):
        raise ValueError('November 27 notice identity differs from the complete PDF review')
    if extension.review_notices(rechecked, THROUGH, THROUGH) != extension.review_notices(records, THROUGH, THROUGH):
        raise ValueError('November 27 notice or register review changed at recheck')

    _, _, bars, _ = result
    _, _, old_bars, _ = previous.admitted()[0]
    official, sina = {}, {}
    offshore = ('513500', '159920')
    for symbol in bars:
        historical = old_bars[symbol]
        for source in (rechecked, same_day):
            new, official[symbol], sina[symbol], _ = extension.quote_extension(
                symbol, historical, (THROUGH,), source, anchor=previous.THROUGH, through=THROUGH,
            )
            if new[THROUGH] != bars[symbol][THROUGH]:
                raise ValueError('November 27 OHLC changed at recheck: ' + symbol)
    offshore_volume, offshore_audit = admit_volume((THROUGH,), bars, official, sina, symbols=offshore)
    audit['offshoreVolumeChecks'] = {
        symbol: dict(offshore_audit[symbol], shares=offshore_volume[symbol][THROUGH])
        for symbol in offshore
    }
    audit['registerCapturedAtUtc'] = {
        name: records[name][1]['requested_at_utc'] for name in ('register_all', 'register_513500')
    }
    return result, audit, volume
