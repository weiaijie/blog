"""Check public index-source controls without assigning a tracking-error value."""
import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import io
import json
from pathlib import Path
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
PUBLIC_CSI = HERE.parent / '2026-12-11-etf-tracking-supplement/bonds/data/index_950175.body'
PUBLIC_CSI_SHA = '8d1d39349fcef178a2d19cff90e38f583892f59a16151f857f448c4ffd6de057'
CHINA = timezone(timedelta(hours=8))


def checked(body, digest, size=None):
    assert sha256(body).hexdigest() == digest and (size is None or len(body) == size)
    return body


def run(raw_root):
    evidence = json.loads((HERE / 'evidence.json').read_bytes())
    receipts = {row['name']: row for row in evidence['requests']}
    with ZipFile(HERE / 'public-responses.zip') as archive:
        data = {name: checked(archive.read(row['archivedAs']), row['sha256'], row['byteCount'])
                for name, row in receipts.items() if 'archivedAs' in row}
    for name in ('ft-950175-sh', 'ft-950175-bare'):
        row = json.loads(data[name])
        assert receipts[name]['httpStatus'] == row['code'] == 400 and row['data'] is None
    assert 'not indices' in json.loads(data['ft-950175-sh'])['message']
    assert 'missing market suffix' in json.loads(data['ft-950175-bare'])['message']
    assert receipts['ft-950175-csi']['httpStatus'] == 200
    assert json.loads(data['ft-950175-csi']) == {'code': 200, 'message': 'success', 'data': []}
    for name in ('db-catalog-950175', 'db-950175', 'db-000300'):
        assert receipts[name]['httpStatus'] == 401 and json.loads(data[name])['code'] == 401
    for name in ('lix-fund-fitting', 'lix-index-catalog'):
        assert receipts[name]['httpStatus'] == 403
    assert receipts['ths-950175']['httpStatus'] == 404 and data['ths-950175'] == b''
    assert all(receipts[name]['httpStatus'] == 404 for name in ('sse-is124-may', 'sse-is124-big5', 'sse-is124-star'))

    saved = checked(PUBLIC_CSI.read_bytes(), PUBLIC_CSI_SHA)
    exact_dates = [r['tradeDate'] for r in json.loads(saved)['data']]
    control = json.loads(data['ft-000300-control'])['data']
    control_dates = [int(datetime.fromtimestamp(r['ts_millis'] // 1000, CHINA).strftime('%Y%m%d')) for r in control]
    assert len(control_dates) == len(set(control_dates)) == evidence['period']['expectedMarks']
    assert sorted(control_dates) == sorted(map(int, exact_dates))
    assert all(Decimal(row['close']).as_tuple().exponent == -4 for row in control)
    assert (control[0]['close'], control[-1]['close']) == ('4629.9395', '4979.4328')
    assert evidence['targetFineOfficialDailySeries'] is None
    assert evidence['officialSamePeriodAnnualizedTrackingErrorPct'] is None

    if raw_root is not None:
        from pypdf import PdfReader

        additional = {}
        for name, row in receipts.items():
            if row.get('sha256') is not None:
                additional[name] = checked((raw_root / f'{name}.body').read_bytes(),
                                           row['sha256'], row['byteCount'])
        doc_info = evidence['documentedOfficialIndexTransfer']
        pdf = PdfReader(io.BytesIO(additional[doc_info['request']]))
        page = pdf.pages[doc_info['pdfPage'] - 1].extract_text()
        assert doc_info['version'] in pdf.pages[0].extract_text()
        assert '二〇二六年三月' in pdf.pages[0].extract_text()
        assert '第75页' in page and '3.15.' in page and 'csiYYYYMMDD' in page and 'MDGW' in page
        text = additional['morningstar'].decode()
        assert '跟踪指标-近一年' in text and '2026-11-30' in text
        assert '>0.69<' in text and '>2.78<' in text and '上证30年期国债指数' in text
        text = additional['eastmoney-feature'].decode()
        section = text.split('年化跟踪误差</th>', 1)[1].split('</table>', 1)[0]
        assert '上证30年期国债指数' in section and '>0.77%<' in section and '截止至：2026-12-11' in text

    print('PASS: 117 same-calendar four-decimal control points, 950175 access limits, and unknown result')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw-root', type=Path)
    run(parser.parse_args().raw_root)
