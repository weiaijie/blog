"""Bind each disclosed government bond to a registry-issued ISIN."""
from datetime import datetime
from hashlib import sha256
from html import unescape
from io import BytesIO
import json
from pathlib import Path
import re

from pypdf import PdfReader


ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]
FUNDS = ('511010', '511160', '511130')
MARKET_FIELDS = ('BOND_CODE', 'BANK_CODE', 'BOND_FULL', 'ISSUE_OWNER', 'START_DATE', 'END_DATE')
HKMA_ROW = re.compile(
    r'^CD([0-9]{6,7}) +(CN[A-Z0-9]{10}) +(.+?) +MINISTRY OF FINANCE OF PRC +CNY +'
    r'(\d{4}-\d\d-\d\d) +(\d{4}-\d\d-\d\d) +([0-9.]+)'
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def checked(path, expected):
    body = path.read_bytes()
    require(sha256(body).hexdigest() == expected, 'SHA256 mismatch for ' + path.name)
    return body


def read(path):
    return json.loads(path.read_bytes())


def verify():
    result = read(ROOT / 'identity.json')
    evidence = read(ROOT / 'evidence.json')
    receipt = evidence['sourceReceipt']
    holdings = json.loads(checked(PROJECT / 'reports/2026-12-11-etf-holdings-pilot/holdings.json',
                                  evidence['holdingReportSha256']))
    require(holdings['period_end'] == evidence['holdingPeriodEnd'] == '2026-09-30', 'Unexpected fund report period')
    body = checked(ROOT / 'sources/hkma-bond-connect-2026-12-10.pdf', receipt['sha256'])
    require(receipt['status'] == 200 and receipt['url'] == receipt['finalUrl'] and len(body) == receipt['bytes'],
            'Unexpected Hong Kong registry receipt')
    require(datetime.fromisoformat(receipt['requestedAt']) <= datetime.fromisoformat(receipt['observedAt'])
            <= datetime.fromisoformat(result['checkedAt']), 'Registry chronology differs')
    expected = {}
    for code in FUNDS:
        positions = holdings['funds'][code]['positions']
        require(len(positions) == 5, 'Unexpected quarterly disclosure length: ' + code)
        for position in positions:
            issue = position['government_issue']
            bank = issue['BANK_CODE']
            proof = evidence['issues'][bank]
            path = PROJECT / issue['source']
            require(path.is_relative_to(PROJECT / 'data/snapshots') and issue['source'] == proof['exchangeEvidencePath'],
                    'Unexpected exchange evidence path')
            raw, = json.loads(checked(path, proof['exchangeEvidenceSha256']))['result']
            require(all(raw[k] == issue[k] for k in MARKET_FIELDS) and raw['ISSUE_OWNER'] == '财政部'
                    and position['code'] in (raw['BOND_CODE'], bank), 'Unresolved exchange matching: ' + bank)
            require((raw['BOND_FULL'], raw['START_DATE'], raw['END_DATE'])
                    == (proof['issueName'], proof['valueDate'], proof['maturityDate']), 'Changed issue identity: ' + bank)
            scoped = expected.setdefault(bank, {'market': raw['BOND_CODE'], 'rows': []})
            require(scoped['market'] == raw['BOND_CODE'], 'Conflicting exchange aliases')
            scoped['rows'].append(dict(fund=code, disclosedCode=position['code']))

    pdf = PdfReader(BytesIO(body))
    require(pdf.pages[0].extract_text().splitlines()[:2] == ['List of Bond Connect Securities', evidence['hkmaListDate']],
            'Wrong Bond Connect directory date')
    recomputed = {}
    for page_no, page in enumerate(pdf.pages, 1):
        for line in page.extract_text().splitlines():
            match = HKMA_ROW.match(line)
            if match is None or match[1] not in expected:
                continue
            bank, isin, description, starts, ends, coupon = match.groups()
            proof = evidence['issues'][bank]
            require(bank not in recomputed and proof['reportRows'] == expected[bank]['rows'], 'Ambiguous disclosed issue')
            require((starts, ends, page_no, description, coupon)
                    == (proof['valueDate'], proof['maturityDate'], proof['hkmaPage'], proof['hkmaDescription'],
                        proof['couponPct']), 'Registry row conflicts: ' + bank)
            recomputed[bank] = dict(isin=isin, source=receipt['url'], sourceSha256=receipt['sha256'],
                                    observedAt=receipt['observedAt'], exchangeCode=expected[bank]['market'],
                                    interbankCode=bank)
    require(len(expected) == len({item['isin'] for item in recomputed.values()}) == 13
            and recomputed == result['issues'] and set(evidence['issues']) == set(expected), 'Published identity set differs')
    cross_checks = read(ROOT / 'cross-checks.json')
    require(len(cross_checks) == 3 and {item['code'] for item in cross_checks} == {'260015', '260004', '250023'},
            'Capital market registry coverage differs')
    for record in cross_checks:
        code = record['code']
        raw = checked(ROOT / 'sources' / (record['name'] + '.body'), record['sha256'])
        text = ' '.join(unescape(re.sub(r'<[^>]+>', ' ', raw.decode('utf-8'))).split())
        require(record['status'] == 200 and record['url'] == record['finalUrl'] and len(raw) == record['bytes']
                and re.search(r'ISIN\s*编码[：:]\s*' + recomputed[code]['isin'], text)
                and re.search(r'证券编码[：:]\s*' + code, text)
                and evidence['issues'][code]['issueName'].translate(str.maketrans('（）', '()')) in text
                and '中华人民共和国财政部' in text, 'Capital market registry differs: ' + code)
    return dict(issues=len(recomputed), disclosedRows=sum(len(issue['rows']) for issue in expected.values()),
                crossChecked=len(cross_checks), checkedAt=result['checkedAt'])


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
