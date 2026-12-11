"""Replay the late margin and catalog responses without new requests."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from collect_sse_research_day import verify as verify_market
from etf_expansion_close_notices import catalog_check
from etf_research.policy_events import instant
from etf_research.publication import read, sha, verify_bundle


def audit(folder):
    with TemporaryDirectory(prefix='etf-preregister-verify-') as temp:
        root = Path(temp)
        with ZipFile(folder / 'sources.zip') as archive:
            if any(not Path(name).parts or '..' in Path(name).parts or Path(name).is_absolute()
                   for name in archive.namelist()):
                raise ValueError('Unexpected source archive path')
            archive.extractall(root)
        market, = root.glob('*-sse-research-day')
        reports, = root.glob('*-four-etf-catalog-read')
        now = verify_market(market)
        verify_bundle(reports)
        retry = reports / 'cninfo-correct-referer'
        verify_bundle(retry)
        stored = read(reports / 'result.json')
        previous = read(folder.parent / '2026-12-11-etf-late-clearing-evidence/verification.json')
        day = instant(stored['checkedAt']).date()
        through = day.replace(day=14)
        rows = read(reports / 'requests.json')
        retried, = read(retry / 'requests.json')
        new_catalogs = {}
        for original in rows:
            code = original['name'].removeprefix('catalog_')
            directory, row = (retry, retried) if code == '159920' else (reports, original)
            if code == '159920' and (original['status'], original['bytes']) != (200, 0):
                raise ValueError('Unexpected first CNINFO response')
            source = directory / (row['name'] + '.body')
            if sha(source) != row['sha256'] or row['status'] != 200:
                raise ValueError('Catalog response verification failed: ' + code)
            result = catalog_check(row['scope'], source.read_bytes(), code, day, through)
            if result['status'] != 'complete' or result['rows'] != previous['officialNotices'][code]['rows']:
                raise ValueError('Catalog addition or incomplete query must be reviewed: ' + code)
            new_catalogs[code] = dict(result, receivedAt=row['receivedAt'], sha256=row['sha256'])
        table = read(market / 'margin.body')['result']
        details = read(market / ('detail_' + day.strftime('%Y%m%d') + '_1.body'))['result']
        return dict(
            marketDay=str(day), margin=now, marginDates=[row['opDate'] for row in table],
            targetMarginDetailRows=len(details), catalogs=new_catalogs,
            firstCninfoAttempt=stored['firstAttemptControl'],
            catalogManifestSha256=sha(reports / 'manifest.json'),
            marginManifestSha256=sha(market / 'manifest.json'),
            evidenceArchiveSha256=sha(folder / 'sources.zip'),
        )


if __name__ == '__main__':
    print(json.dumps(audit(Path(__file__).resolve().parent), indent=2, ensure_ascii=False))
