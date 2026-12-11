"""Reproduce the dated source and denominator checks from frozen downloads."""
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from pypdf import PdfReader
import xlrd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OCTOBER_WORKBOOK = 'reports/2026-12-11-etf-qualification-source-controls/csi500-october.xls'
OCTOBER_RECEIPT = 'reports/2026-12-11-etf-qualification-source-controls/csi500-october-control.json'
FAMILY = 'reports/2026-12-11-csi-q3-three-index-source-check/capture-official-directory-ubuntu/detail_000905.body'
SHEETS = {
    '2026-08-31': ('xcsi_english_archive_aug', 'august 31, 2026', 'Top 10 index constituents'),
    '2026-09-30': ('xcsi_sep30_archived_english', 'september 30, 2026', 'Top 10 index constituents'),
    '2026-10-30': ('xcsi_dws_danish_portal_pdf', 'october 30, 2026', 'Top 10 index constituents'),
    '2026-11-30': ('xcsi_dws_german_asset', '30. november 2026', 'Die 10 größten Index-Bestandteile'),
}
IDENTITY = {
    'CNE100005VF9':'688498', 'CNE100005GP9':'001309', 'CNE100002Q09':'300604',
    'CNE100006M90':'688347', 'CNE000001JQ1':'002008', 'CNE100000F87':'002281',
    'CNE100000W94':'300136', 'CNE100004173':'300857', 'CNE100005QL7':'688120',
    'CNE1000020T8':'300475',
}
TABLE_ENTRY = re.compile(r'\b(CNE[A-Z0-9]{9})\s*(\d+[,.]\d{2})\s*%')

def read(path):
    return json.loads(path.read_bytes())

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def pdf_text(pdf,page,layout=True):
    return (pdf.pages[page].extract_text(extraction_mode='layout' if layout else 'plain')
            .replace('\u00a0',' '))

def weights_total(rows):
    return str(sum((Decimal(value) for _, value in rows), Decimal(0)))

def build(checked_at):
    requests = read(HERE/'requests.json')
    captures = {row['name']:row for row in requests}
    assert len(captures) == len(requests)
    checked = datetime.fromisoformat(checked_at)
    for row in captures.values():
        assert datetime.fromisoformat(row['requestedAt']) <= datetime.fromisoformat(row['receivedAt']) <= checked
        if row.get('body'):
            assert digest(HERE/row['body']) == row['sha256']

    def pdf(name):
        receipt = captures[name]
        assert receipt['status'] == 200
        return PdfReader(HERE/receipt['body'])

    months, weights = {}, {}
    for date, (source,date_label,table_label) in SHEETS.items():
        doc = pdf(source)
        front, table = (pdf_text(doc,i) for i in (0,1))
        assert date_label in front.lower() and not date_label in table.lower().split(table_label.lower())[0]
        assert all(token in front for token in ('LU2788421340','CSI500 Net Total Return Index','CSIH0310'))
        assert table_label in table
        rows = [(isin,weight.replace(',','.')) for isin,weight in TABLE_ENTRY.findall(table)]
        assert len(rows) == len({isin for isin, _ in rows}) == 10
        assert [Decimal(weight) for _,weight in rows] == sorted((Decimal(weight) for _,weight in rows),reverse=True)
        weights[date] = rows
        months[date] = {
            'source':source,'factsheetDate':date,'weightTableDate':None,
            'creationMetadata':doc.metadata.creation_date.isoformat(),
            'checkedBy':captures[source]['receivedAt'],'totalShownWeightPct':weights_total(rows),
            'rows':[{'isin':isin,'shownWeightPct':weight} for isin,weight in rows],
        }
    august,september,october,november = (weights[date] for date in SHEETS)
    assert august == september == october and november != september
    august_table = pdf_text(pdf(SHEETS['2026-08-31'][0]),1)
    september_table = pdf_text(pdf(SHEETS['2026-09-30'][0]),1)
    october_table = pdf_text(pdf(SHEETS['2026-10-30'][0]),1)
    for table in (august_table,september_table,october_table):
        assert re.search(r'Source: (?:DWS|Deutsche Asset Management), august 31, 2026',table)

    family = read(ROOT/FAMILY)['data']
    assert 'H30310factsheet.pdf' in {row['fileName'] for row in family['指数单张']}
    assert [row['fileName'] for row in family['样本权重']] == ['000905closeweight']
    official_usd = pdf('csi_500_usd_ntr_factsheet')
    fan = pdf_text(official_usd,0)
    assert all(token in fan for token in ('中证500净收益美元指数','H30310','CSIH0310','2018年1月'))
    csi = pdf('csi_500_price_factsheet')
    assert all(token in pdf_text(csi,0) for token in ('000905','SH000905','2026年11月30日'))
    methodology = pdf('csi_500_official_meth')
    assert all(token in pdf_text(methodology,0,False) for token in ('CSI Smallcap 500 Index','000905/399905'))

    workbook_source = read(ROOT/OCTOBER_RECEIPT)['officialWorkbook']
    workbook_file = ROOT/OCTOBER_WORKBOOK
    assert digest(workbook_file) == workbook_source['sha256']
    workbook = xlrd.open_workbook(workbook_file).sheet_by_index(0)
    assert workbook.nrows == 501
    actual = [workbook.row_values(i) for i in range(1,workbook.nrows)]
    assert {(row[0],row[1]) for row in actual} == {('20261030','000905')}
    official = {row[4]:(row[5],Decimal(str(row[-1]))) for row in actual}
    assert len(official) == 500
    compared = []
    for isin, reported in september:
        code = IDENTITY[isin]
        label, weight = official[code]
        assert weight.quantize(Decimal('0.01')) != Decimal(reported)
        compared.append({'isin':isin,'code':code,'name':label,'repeatedDwsWeightPct':reported,
                         'officialOct30WeightPct':str(weight)})
    csi_official = [weight for _,weight in official.values()]
    assert sum(sorted(csi_official,reverse=True)[:10]) == Decimal('7.255')
    official_same_ten = sum(official[IDENTITY[isin]][1] for isin,_ in september)
    assert official_same_ten == Decimal('6.643')

    cgsi = pdf('cgsi_1000_sep')
    cgs_front,cgs_holdings = (pdf_text(cgsi,i,False) for i in (0,1))
    assert '30 September 2026' in cgs_front and 'SGXC89667486' in cgs_front
    assert 'referenced to the parent ETF' in cgs_holdings
    cgs_weights = re.findall(r'(\d{6})\.CH\s+(\d+\.\d{3})',cgs_holdings)
    assert len(cgs_weights) == 10 and weights_total(cgs_weights) == '4.959'

    ashs = pdf('same_day_ashs_dws_fact')
    front, table = (pdf_text(ashs,i) for i in (0,1))
    assert all(token in front for token in ('CSIH0310','498','9/30/26'))
    assert 'Top holdings' in table and 'Holdings-based data is subject to change.' in table
    holding_slice = table.split('Top holdings',1)[1].split('Holdings-based data',1)[0]
    ashs_weights = re.findall(r'(?m)^.{0,64}?(\d+\.\d{2})%',holding_slice)
    assert len(ashs_weights) == 10 and sum(map(Decimal,ashs_weights)) == Decimal('9.71')

    hkex = pdf_text(pdf('same_day_csop_500_hkex_units'),0,False)
    assert all(token in hkex for token in ('30 September 2026','CSOP CSI 500 ETF','No. of units','1,600,000'))
    shd = pdf('shd_fsm_issuer_factsheet_name_check')
    shd_body = ' '.join(pdf_text(shd,0,False).split())
    assert all(token in shd_body for token in ('30 October 2026','Top 10 Holdings',
                                             'HUATAI-PB SSE DIVIDEND ETF 99.93','Company % of NAV'))
    shd_sgx = ''.join(pdf_text(pdf('shd_sgx_identity'),0,False).split())
    assert '8May2026' in shd_sgx and 'CSOPHuatai-PBSSEDividendIndexETF' in shd_sgx
    assert all(term in (HERE/captures['sse_000015_nuode']['body']).read_text(encoding='utf-8')
               for term in ('000015','29.48%','24.31%','9.35%'))
    return {
        'targetDate':'2026-09-30','checkedAt':checked_at,
        'targetTopTen':{code:None for code in ('000905','000852','000015')},
        'firstPublicationAt':None,
        'dws':{'instrumentIsin':'LU2788421340','benchmarkName':'CSI500 Net Total Return Index',
               'benchmarkBloomberg':'CSIH0310','benchmarkProviderCode':'H30310','months':months,
               'repeatedEightThroughTen':True,'novemberChanged':True,'mappableToTargetDate':False},
        'csi500OctoberControl':{'path':OCTOBER_WORKBOOK,'actualDate':'2026-10-30','originalSha256':digest(workbook_file),
                                 'constituentCount':500,'totalWeightPct':str(sum(csi_official)),
                                 'officialTopTenWeightPct':'7.255','matchedDwsTenWeightPct':str(official_same_ten),
                                 'rows':compared},
        'nonqualifying':{'ashsFundTopTenWeightPct':'9.71','cgsiParentFundTopTenWeightPct':weights_total(cgs_weights),
                         'csop500MonthlyReturnUnits':1600000,'shdUnderlyingFundNavPct':'99.93'},
    }

if __name__ == '__main__':
    path = HERE/'evidence.json'
    if sys.argv[1:] == ['--freeze']:
        checked_at = datetime.now(UTC).isoformat(timespec='microseconds')
        result = build(checked_at)
        result['checkedAt'] = datetime.now(UTC).isoformat(timespec='microseconds')
        path.write_bytes((json.dumps(result,ensure_ascii=False,indent=2)+'\n').encode())
    else:
        previous = read(path)
        assert previous == build(previous['checkedAt'])
        print('PASS: source hashes, source dates, denominator checks and October workbook')
