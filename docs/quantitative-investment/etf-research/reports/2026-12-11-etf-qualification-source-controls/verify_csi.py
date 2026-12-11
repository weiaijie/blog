"""Reproduce the CSI 500 October date control using the two original responses."""
import argparse
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

from pypdf import PdfReader
import xlrd

WORKBOOK = {
    'archiveUrl': 'https://web.archive.org/web/20261107055814/https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/closeweight/000905closeweight.xls',
    'officialUrl': 'https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/closeweight/000905closeweight.xls',
    'requestedAt': '2026-12-11T16:12:47.412824+08:00',
    'sourceReceipt': 'reports/2026-12-11-etf-index-followup/20261211T081247Z-archive-replay/requests.json',
    'httpStatus': 200,
    'sha256': 'ab46334e9c79f6f72eeb090bd3aae751bba72f46c2b84c97addcf99eebfdfee3',
}
MONTHLY = {
    'officialUrl': 'https://www.am-one.co.jp/fund/pdf/313007/20261111/313007_mr.pdf',
    'requestedAt': '2026-12-11T11:37:27.341809+00:00',
    'sourceReceipt': 'reports/2026-12-11-csi-offshore-benchmark-scope/requests.json',
    'httpStatus': 200,
    'sha256': 'b544e6ab54a92e2a144e7b7b97ce907c9fe9d7234f1f5bdcfbf46cdadbd17b7b',
    'reportPeriodEnd': '2026-10-30',
    'issuerArchivePathDate': '2026-11-11',
    'firstPublishedAt': None,
    'pdfPage': 2,
}


def read_original(path, source):
    body = path.read_bytes()
    if sha256(body).hexdigest() != source['sha256']:
        raise ValueError(f'Original response digest differs: {path.name}')
    return body


def load_rows(workbook):
    body = read_original(workbook, WORKBOOK)
    sheet = xlrd.open_workbook(file_contents=body).sheet_by_index(0)
    rows = [sheet.row_values(i) for i in range(1, sheet.nrows)]
    if (len(rows) != 500 or len({row[4] for row in rows}) != 500
            or {(str(row[0]), str(row[1])) for row in rows} != {('20261030', '000905')}
            or sheet.cell_value(0, 9) != '权重(%)weight'):
        raise ValueError('Workbook does not contain the expected official CSI 500 close weights')
    return sorted(rows, key=lambda row: Decimal(str(row[9])), reverse=True)[:10]


def compare(workbook, monthly):
    rows = load_rows(workbook)
    page = PdfReader(BytesIO(read_original(monthly, MONTHLY))).pages[1]
    text = page.extract_text(extraction_mode='layout')
    if not all(needle in text for needle in ('2026年10月30日基準', 'CSI スモールキャップ 500指数の状況',
                                             '組入上位10銘柄', '組入銘柄数      500')):
        raise ValueError('The manager report does not contain the expected index-weight table')
    report_rows = []
    for rank, row in enumerate(rows, 1):
        name = row[6]
        official = Decimal(str(row[9]))
        rounded = official.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)
        match = re.search(rf'^\s*{rank}\s+{re.escape(name)}\s{{2,}}[^\n]+?\s{{2,}}(\d+\.\d)\s*$', text, re.MULTILINE)
        if not match or Decimal(match[1]) != rounded:
            raise ValueError(f'Manager row differs from official October weight: {rank} {row[4]}')
        report_rows.append(dict(rank=rank, ticker=row[4], name=row[5],
                                officialWeightPct=str(official), managerWeightPct=str(rounded)))
    return dict(schemaVersion=1, indexCode='000905', targetWeightDate='2026-09-30',
                targetStatus='unknown', status='confirmed_october_control', matchedWeightDate='2026-10-30',
                indexConstituents=500, matchedRows=10, weightDenominator='full_index_weight',
                officialTotalPct=str(sum(Decimal(row['officialWeightPct']) for row in report_rows)),
                managerDisplayTotalPct=str(sum(Decimal(row['managerWeightPct']) for row in report_rows)),
                officialWorkbook=WORKBOOK, issuerMonthlyReport=MONTHLY, rows=report_rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workbook', required=True, type=Path)
    parser.add_argument('--issuer-report', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.workbook, args.issuer_report), ensure_ascii=False, indent=2))
