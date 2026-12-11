"""Replay the December 10 historical admission using the original evidence gates."""
from datetime import date
from functools import lru_cache
import json

import dec09_market_data as previous
import nov23_market_data as extension
from technical_factors import admit_volume

THROUGH = date(2026, 12, 10)
MARKET = '20261211T070510Z-through1210'
NOTICES = '20261211T070555Z-retry-and-fund-catalogs'
RETRY = '20261211T070616Z-q3-pdf-and-price-retry'
DOMESTIC = '20261210T171001-45ec3e86-prices'
OFFICIAL = '20261210T171001-45ec3e86-official'
SEALS = {
    MARKET: 'ebd1923a6b883591e16751c166197603a01a27bc3efa548adc4e5eb54214eeb1',
    NOTICES: 'cfcb49e10663ba50c169b2734a6736030d6542f9525814d0cea16d3a9514c967',
    RETRY: '1c02e8c14ac1ce497ecec610ffb6f5dcf32b4f842bb022224346672817d03ae4',
    DOMESTIC: '4cb40d04991452ed7e92738169f338b2a095c72923473f5e12e08172062b1f74',
    OFFICIAL: '9d1f4130bc6532baa4815c1e99908be1a3b5b8348d9ea839524b080516129e42',
}
SOHU_START = {'511010': date(2026, 11, 27), '159920': date(2026, 10, 1)}
REPLACEMENTS = {
    'sohu_511010': (NOTICES, 'sohu_511010_20261127'),
    'sohu_159920': (RETRY, 'sohu_159920_20261001'),
}


@lru_cache(maxsize=1)
def admitted():
    batches = previous.checked_batches(SEALS, THROUGH, (DOMESTIC, OFFICIAL))
    attachments = {key: value for key, value in batches[NOTICES].items() if key.startswith('notice_513500_')}
    records, selected, failures = previous.select_responses(batches, MARKET, attachments, REPLACEMENTS)
    previous.check_scopes(records, THROUGH, THROUGH)
    for code in SOHU_START:
        path, _ = records['sohu_' + code]
        payload = json.loads(path.read_bytes().decode('gb18030'))
        if len(payload) != 1 or payload[0]['code'] != 'cn_' + code:
            raise ValueError('Sohu retry returned the wrong ETF: ' + code)
    result, audit, volume = extension.extend(
        previous, THROUGH, records, DOMESTIC, OFFICIAL, SEALS, sohu_starts=SOHU_START,
    )
    _, _, bars, _ = result
    _, _, old_bars, _ = previous.admitted()[0]
    official, sina = {}, {}
    for code in ('513500', '159920'):
        options = {'sohu_start': SOHU_START[code]} if code in SOHU_START else {}
        _, official[code], sina[code], _ = extension.quote_extension(
            code, old_bars[code], (THROUGH,), records, anchor=previous.THROUGH, through=THROUGH, **options,
        )
    shares, checks = admit_volume((THROUGH,), bars, official, sina, symbols=tuple(official))
    audit['offshoreVolumeChecks'] = {code: dict(check, shares=shares[code][THROUGH])
                                      for code, check in checks.items()}
    audit['sources'] = selected
    audit['failedResponses'] = failures
    audit['registerCapturedAtUtc'] = {
        key: records[key][1]['requested_at_utc'] for key in ('register_all', 'register_513500')
    }
    return result, audit, volume
