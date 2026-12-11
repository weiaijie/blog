"""Read original ETF filings and reconcile the disclosed restricted active positions."""
import argparse
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SNAPSHOT = 'data/snapshots/20261211T070616Z-q3-pdf-and-price-retry'
HOLDINGS = 'reports/2026-12-11-etf-holdings-pilot/holdings.json'
PERIOD_END = '2026-09-30'
PAGES = {'510500': (12, 14), '512100': (9, 12), '510880': (11, 13), '511160': (7, 9)}
DATE = r'(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日'
AMOUNT = r'([\d,]+\.\d{2})'
PERCENT = r'(\d+\.\d{2})'


def require(valid, message):
    if not valid:
        raise ValueError(message)


def exact(text, pattern):
    matches = re.findall(pattern, text, flags=re.MULTILINE)
    require(len(matches) == 1, f'Expected one match for {pattern}, found {len(matches)}')
    return matches[0]


def cny(raw):
    return Decimal(raw.replace(',', ''))


def date_text(parts):
    return date(*(int(part) for part in parts)).isoformat()


def section(text, number, next_number):
    return text.split(number, 1)[1].split(next_number, 1)[0]


def active_table(text, nav):
    block = section(text, '5.3.2 ', '5.4 ')
    require('数量（股）' in block, 'The active table does not declare its shares unit')
    rows = re.findall(
        rf'^\s*([1-5])\s+(\d{{6}})\s+([^\n]+?)\s+([\d,]+)\s+{AMOUNT}\s+{PERCENT}[ \t]*$',
        block, flags=re.MULTILINE,
    )
    require([rank for rank, *_ in rows] == list('12345'), 'The active table does not contain all five ranks')
    values = {}
    for _, code, name, quantity, fair_value, printed_percent in rows:
        amount = cny(fair_value)
        exact_percent = (100 * amount / nav).quantize(Decimal('0.01'))
        require(exact_percent == cny(printed_percent) and code not in values,
                f'Active holding proportion or identity differs: {code}')
        values[code] = dict(name=name.strip(), holdingQuantityShares=int(quantity.replace(',', '')),
                            holdingFairValueCny=str(amount))
    return values


def restriction_rows(text, nav, holdings):
    block = section(text, '5.11.5.2 ', '§6')
    require('数量' not in block and re.search(r'流通受限部分的公\s*允价值', block),
            'The restriction disclosure table has a different quantity or value scope')
    rows = re.findall(
        rf'^\s*([1-5])\s+(\d{{6}})\s+([^\n]+?)\s+{AMOUNT}\s+{PERCENT}\s+([^\n]+)',
        block, flags=re.MULTILINE,
    )
    require([rank for rank, *_ in rows] == list('12345'), 'The restriction table does not contain all five ranks')
    result = []
    for rank, code, name, fair_value, printed_percent, reason in rows:
        reason = reason.strip()
        require(reason in ('新股锁定期', '新股锁定期内', '暂停转让'), f'Unknown restriction wording: {reason}')
        kind = 'transfer_suspended' if reason == '暂停转让' else 'ipo_lockup'
        amount = cny(fair_value)
        fraction = amount / nav
        holding = holdings[code]
        require(holding['name'] == name.strip() and cny(holding['holdingFairValueCny']) == amount
                and (100 * fraction).quantize(Decimal('0.01')) == cny(printed_percent),
                f'Restriction does not reconcile to the same holding or NAV: {code}')
        result.append(dict(rank=int(rank), code=code, **holding, restrictedQuantityShares=None,
                           restrictedFairValueCny=str(amount), restrictedNavFraction=str(fraction),
                           reportedNavPercent=printed_percent, restrictionType=kind, restrictionAsReported=reason))
    require({row['code'] for row in result} == holdings.keys(), 'The active and restriction table security sets differ')
    return result


def source_filing(code, request, manifest, original):
    filename = f'q3_{code}.body'
    path = ROOT / SNAPSHOT / filename
    payload = path.read_bytes()
    digest = sha256(payload).hexdigest()
    require(request['status'] == 200 and request['bytes'] == len(payload) and payload.startswith(b'%PDF-')
            and request['sha256'] == manifest[filename] == original['sha256'] == digest
            and request['url'] == original['url'],
            f'Quarterly report does not match the confirmed original receipt: {code}')
    pdf = PdfReader(path)
    cover = pdf.pages[0].extract_text()
    dated = date_text(exact(cover, rf'^\s*{DATE}[ \t]*$'))
    sent = date_text(exact(cover, rf'送出日期\s*[:：]\s*{DATE}'))
    require(dated == PERIOD_END and sent == original['published_date'],
            f'Report date or sending date differs: {code}')
    source = dict(path=f'{SNAPSHOT}/{filename}', sha256=digest, url=request['url'], byteCount=len(payload),
                  httpStatus=request['status'], officialSubmitDate=sent,
                  requestStartedAt=request['requested_at_utc'], receivedAt=None, firstPublishedAt=None)
    return pdf, source


def fund_record(code, request, manifest, original):
    pdf, source = source_filing(code, request, manifest, original['source'])
    nav = cny(exact(pdf.pages[2].extract_text(), r'期末基金资产净值\s+' + AMOUNT))
    require(nav == cny(original['net_assets_cny']), f'NAV differs from the same-period holdings: {code}')
    active_page, restriction_page = PAGES[code]
    source['page'] = restriction_page
    restriction = pdf.pages[restriction_page - 1].extract_text()
    index_block = section(restriction, '5.11.5.1 ', '5.11.5.2 ')
    active_block = pdf.pages[active_page - 1].extract_text()
    if original['kind'] == 'government_bonds':
        require('期末未持有股票' in index_block and '期末未持有股票' in section(restriction, '5.11.5.2 ', '5.11.6 ')
                and '期末未持有股票' in section(active_block, '5.3.2 ', '5.4 '),
                'Short-government-bond report does not establish the stock disclosure boundary')
        return dict(kind=original['kind'], netAssetsCny=str(nav), source=source,
                    reportPages=dict(nav=3, activeHoldings=active_page, restrictions=restriction_page),
                    indexTopTenStatus='not_applicable_no_stocks',
                    activeRestrictedPositions=dict(rows=[], knownFairValueCny=None, knownNavFraction=None),
                    totalFundStockRestrictions=None)

    require(re.search(r'(?:^\s*无。\s*$|不存在流通受限情况。)', index_block, flags=re.MULTILINE),
            f'Index investment top-ten restriction statement differs: {code}')
    holdings = active_table(active_block, nav)
    rows = restriction_rows(restriction, nav, holdings)
    prior = {row['code']: (int(row['quantity']), cny(row['fair_value_cny']))
             for row in original['positions'] if row['role'] == 'active'}
    require(prior == {row['code']: (row['holdingQuantityShares'], cny(row['holdingFairValueCny'])) for row in rows},
            f'Restricted security values and actual share counts differ from original holdings: {code}')
    total = sum(cny(row['restrictedFairValueCny']) for row in rows)
    return dict(kind=original['kind'], netAssetsCny=str(nav), source=source,
                reportPages=dict(nav=3, activeHoldings=active_page, restrictions=restriction_page),
                indexTopTenStatus='no_restricted_stock_reported',
                activeRestrictedPositions=dict(rows=rows, knownFairValueCny=str(total),
                                               knownNavFraction=str(total / nav)),
                totalFundStockRestrictions=None)


def build():
    receipt_file = ROOT / SNAPSHOT / 'requests.json'
    manifest_path = ROOT / SNAPSHOT / 'manifest.json'
    receipts = receipt_file.read_bytes()
    manifests = manifest_path.read_bytes()
    manifest = json.loads(manifests)
    require(manifest['requests.json'] == sha256(receipts).hexdigest(), 'Official batch request receipt changed')
    by_name = {row['name']: row for row in json.loads(receipts)}
    archived_holdings = (ROOT / HOLDINGS).read_bytes()
    original = json.loads(archived_holdings)
    require(original['period_end'] == PERIOD_END, 'The base holding report date differs')
    funds = {code: fund_record(code, by_name[f'q3_{code}'], manifest, original['funds'][code]) for code in PAGES}
    return dict(
        schemaVersion=1, scope='q3_disclosed_underlying_stock_transfer_restrictions', periodEnd=PERIOD_END,
        secondaryMarketEtfExecutableShares=None, secondaryMarketEtfLiquidity=None,
        inputs=dict(holdings=dict(path=HOLDINGS, sha256=sha256(archived_holdings).hexdigest()),
                    requestReceipts=dict(path=receipt_file.relative_to(ROOT).as_posix(),
                                         sha256=sha256(receipts).hexdigest()),
                    snapshotManifest=dict(path=manifest_path.relative_to(ROOT).as_posix(),
                                          sha256=sha256(manifests).hexdigest())),
        funds=funds,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--record', action='store_true')
    mode.add_argument('--check', action='store_true')
    args = parser.parse_args()
    rebuilt = build()
    result = HERE / 'evidence.json'
    if args.record:
        rebuilt['checkedAt'] = datetime.now(timezone.utc).isoformat()
        with result.open('x', encoding='utf-8', newline='\n') as handle:
            handle.write(json.dumps(rebuilt, ensure_ascii=False, indent=2) + '\n')
    else:
        archived = json.loads(result.read_bytes())
        checked_at = datetime.fromisoformat(archived.pop('checkedAt'))
        require(checked_at.tzinfo is not None and all(
            checked_at > datetime.fromisoformat(fund['source']['requestStartedAt'])
            for fund in rebuilt['funds'].values()
        ), 'Disclosure review clock precedes its sources')
        require(rebuilt == archived, 'Rebuilt restricted positions differ from the archived evidence')
    print(f'PASS: 4 original filings, 15 restricted stock rows, {sha256(result.read_bytes()).hexdigest()}')


if __name__ == '__main__':
    main()
