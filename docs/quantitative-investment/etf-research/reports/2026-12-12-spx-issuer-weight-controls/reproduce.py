"""Verify the scope and evidence of September SPX issuer-weight controls."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
SPX = HERE.parent / '2026-12-11-spx-quarter-index-weights/index-update.json'
DATE = '2026-09-30'
RANKING = ('nvidia', 'apple', 'microsoft', 'alphabet', 'amazon', 'broadcom', 'meta', 'micron', 'tesla', 'amd')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read_pdf(root, code, receipt, page):
    from pypdf import PdfReader

    path = root / (code + '.pdf')
    body = path.read_bytes()
    require(len(body) == receipt['bytes'] and sha256(body).hexdigest() == receipt['sha256'],
            f'{code} PDF differs from original receipt')
    return PdfReader(path).pages[page - 1]


def verify_pdfs(root, receipts):
    labels = []

    def check_column(text, cm, tm, font, size):
        word = re.sub(r'\s+', '', text).lower()
        if 565 < tm[4] < 590 and 25 < tm[5] < 310 and word in RANKING:
            labels.append((tm[5], word))

    jpm = read_pdf(root, 'jpm', receipts['jpm'], 16).extract_text(visitor_text=check_column)
    require(tuple(word for _, word in sorted(labels)) == RANKING and "41%" in jpm
            and 'on the first day' in jpm and "Oct '26" in jpm
            and re.search(r'September\s+30\s*,\s*2026', jpm),
            'J.P. Morgan chart ordering, period or rounding differs')
    trowe = read_pdf(root, 'trowe', receipts['trowe'], 7).extract_text()
    table = trowe.split('Top 10 Issuers',1)[1].split('Top 5 Over/Underweight',1)[0]
    require('As of September 30, 2026' in trowe and re.search(r'% of\s+Fund\s+% of\s+S&P 500 Index', table)
            and re.search(r'Advanced Micro Devices[^\n]+\s2\.6\s+1\.\s*5\s*$', table, flags=re.M)
            and re.search(r'Alphabet[^\n]+\s6\.4\s+5\.5\s*$', table, flags=re.M),
            'T. Rowe date, index column or displayed values differ')
    bmo = read_pdf(root, 'bmo', receipts['bmo'], 1).extract_text()
    require('September 30, 2026' in bmo and 'Total Net Asset Value' in bmo
            and re.search(r'Advanced Micro Devices, Inc\.[. ]+1\.5', bmo),
            'BMO fund-NAV control differs')


def evidence(receipts):
    prior = json.loads(SPX.read_bytes())['evidence']
    rows = prior['top10']
    weights = {row['ticker']: Decimal(row['weightPercent']) for row in rows}
    require(prior['weightDate'] == DATE and len(weights) == 10 and 'AMD' not in weights
            and {row['issuer'].lower() for row in rows} == set(RANKING[:-1])
            and sum(weights.values()) == Decimal('39.06'), 'Earlier SPX ten-security evidence differs')
    return dict(
        schemaVersion=1, indexCode='SPX', targetWeightDate=DATE,
        scope='issuer_rank_control_and_reported_one_decimal_benchmark_weight',
        existingTopTenSecuritiesWeightPercent=prior['totalTop10WeightPercent'],
        existingTenSecurityIssuerCount=len({row['issuer'] for row in rows}),
        alphabetShareClasses=dict(GOOGL=str(weights['GOOGL']), GOOG=str(weights['GOOG']),
                                  combinedPercent=str(weights['GOOGL'] + weights['GOOG']),
                                  oneDecimalIssuerBenchmarkPercent='5.5'),
        amd=dict(ticker='AMD', name='Advanced Micro Devices', indexWeightPercentAsPrinted='1.5',
                 indexWeightPrecisionDecimalPlaces=1, indexWeightDenominator='sp500_index_total_weight',
                 indexExactWeightPercent=None, indexExactSeptemberCloseRank=None),
        rankingControl=dict(source='jpm', dataThrough=DATE, chartPeriod='2026-10',
                            chartTiming='first_day_of_indicated_month',
                            exactEffectiveTimestamp=None, displayedCombinedTopTenIssuerWeightPercent='41',
                            displayedCombinedPrecisionDecimalPlaces=0, rankOfAmd=10, ascendingRankIssuers=RANKING),
        independentFundControl=dict(source='bmo', code='ZSP', fundNavWeightPercentAsPrinted='1.5'),
        primaryIndexProviderExactIssuerTable=None, exactTopTenIssuersIndexWeightPercent=None,
        domesticFundFullQuarterlyHoldings=None, firstPublicAvailabilityAt=None,
        sourceReceiptSha256=sha256((HERE / 'source-receipts.json').read_bytes()).hexdigest(),
        existingIndexEvidenceSha256=sha256(SPX.read_bytes()).hexdigest(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, help='Folder containing the three original PDFs')
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--record', action='store_true')
    action.add_argument('--check', action='store_true')
    args = parser.parse_args()
    receipts = json.loads((HERE / 'source-receipts.json').read_bytes())
    received_at = max(datetime.fromisoformat(item['receivedAt']) for item in receipts.values())
    require(set(receipts) == {'jpm','trowe','bmo'} and all(
        item['status'] == 200 and item['mime'] == 'application/pdf'
        and datetime.fromisoformat(item['requestedAt']) < datetime.fromisoformat(item['receivedAt'])
        for item in receipts.values()
    ), 'Incomplete official filing receipts')
    if args.source_root is not None:
        verify_pdfs(args.source_root, receipts)
    result = evidence(receipts)
    out = HERE / 'results.json'
    if args.record:
        require(args.source_root is not None, 'The original papers are required to record new evidence')
        result['checkedAt'] = datetime.now(timezone.utc).isoformat()
        with out.open('x', encoding='utf-8', newline='\n') as handle:
            handle.write(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    else:
        sealed = json.loads(out.read_bytes())
        require(datetime.fromisoformat(sealed.pop('checkedAt')) > received_at, 'Evidence precedes receipt')
        require(sealed == json.loads(json.dumps(result)), 'Public summary differs from sealed result')
    print(('PASS: three official PDFs and public summary' if args.source_root else 'PASS: public summary and receipts')
          + ', ' + sha256(out.read_bytes()).hexdigest())


if __name__ == '__main__':
    main()
