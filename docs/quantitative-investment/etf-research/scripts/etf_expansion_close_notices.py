"""Validate the exact official catalog scope of an ETF expansion close capture."""

from datetime import date, datetime, timedelta, timezone
import json
import re
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo


SSE_QUERY = 'COMMON_PL_JJXX_JJGG_NEW_L'
SSE_ENDPOINT = ('https', 'query.sse.com.cn', '/commonQuery.do')
CNINFO_ENDPOINT = ('https', 'www.cninfo.com.cn', '/new/hisAnnouncement/query')
CNINFO_IDS = {'159920': 'jjjl0000031'}
SHANGHAI = ZoneInfo('Asia/Shanghai')
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
SSE_DOCUMENT = re.compile(
    r'/disclosure/fund/announcement/c/new/([0-9]{4}-[0-9]{2}-[0-9]{2})/'
    r'([0-9]{6})_([0-9]{8})_[A-Za-z0-9]+\.pdf'
)
CNINFO_DOCUMENT = re.compile(r'finalpage/([0-9]{4}-[0-9]{2}-[0-9]{2})/([0-9]+)\.[Pp][Dd][Ff]')


def require_scope(fields, expected):
    if parse_qs(fields, keep_blank_values=True, strict_parsing=True) != {
        name: [value] for name, value in expected.items()
    }:
        raise ValueError('Official catalog request scope differs')


def shape(payload, fields):
    if any(type(payload[key]) is not kind for key, kind in fields.items()):
        raise ValueError('Unexpected official catalog response shape')


def checked_date(raw, start, day):
    published = date.fromisoformat(raw)
    if raw != published.isoformat() or not start <= published <= day:
        raise ValueError('Announcement date is outside the catalog request')
    return published


def title(raw):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError('Missing official announcement title')
    return raw.strip()


def sse_rows(job, query, payload, code, start, day):
    if job.get('post') is not None:
        raise ValueError('SSE catalog request must use GET')
    require_scope(query, {
        'sqlId': SSE_QUERY, 'isPagination': 'true',
        'pageHelp.pageSize': '1000', 'pageHelp.pageNo': '1', 'pageHelp.beginPage': '1',
        'pageHelp.endPage': '1', 'pageHelp.cacheSize': '1',
        'SECURITY_CODE': code, 'TITLE': '', 'START_DATE': str(start), 'END_DATE': str(day),
    })
    shape(payload, {'result': list, 'pageHelp': dict, 'actionErrors': list, 'fieldErrors': dict})
    rows = payload['result']
    page = payload['pageHelp']
    shape(page, {'pageNo': int, 'pageCount': int, 'pageSize': int, 'total': int, 'data': list})
    if (payload['actionErrors'] or payload['fieldErrors']
            or payload['sqlId'] != SSE_QUERY or payload['isPagination'] != 'true'
            or page['pageNo'] != 1 or page['pageCount'] != int(bool(rows))
            or page['pageSize'] != 1000 or page['total'] != len(rows) or len(rows) > page['pageSize']
            or page['data'] != rows):
        raise ValueError('Incomplete or inconsistent SSE catalog pagination')
    output = []
    for row in rows:
        published = checked_date(row['SSEDATE'], start, day)
        path = row['URL']
        match = SSE_DOCUMENT.fullmatch(path)
        if row['SECURITY_CODE'] != code:
            raise ValueError('SSE catalog returned a different fund')
        if not match or match.groups() != (str(published), code, published.strftime('%Y%m%d')):
            raise ValueError('SSE announcement document URL does not match its fund and date')
        output.append(dict(title=title(row['TITLE']), date=str(published), url='https://www.sse.com.cn' + path))
    return output


def cninfo_rows(job, query, payload, code, start, day):
    org = CNINFO_IDS.get(code)
    if query or org is None or not isinstance(job.get('post'), str):
        raise ValueError('Unsupported CNINFO fund or request method')
    require_scope(job['post'], {
        'pageNum': '1', 'pageSize': '30', 'column': 'fund', 'tabName': 'fulltext',
        'stock': f'{code},{org}', 'seDate': f'{start}~{day}', 'sortName': 'time',
        'sortType': 'desc', 'isHLtitle': 'false',
    })
    shape(payload, {'hasMore': bool, 'totalAnnouncement': int, 'totalRecordNum': int, 'totalpages': int})
    rows = payload['announcements']
    if rows is None and payload['totalAnnouncement'] == payload['totalRecordNum'] == 0:
        rows = []
    # CNINFO returns totalpages=0 for verified nonempty as well as empty queries.
    if (not isinstance(rows, list) or payload['hasMore']
            or payload['totalAnnouncement'] != len(rows) or payload['totalRecordNum'] != len(rows)
            or payload['totalpages'] not in {0, int(bool(rows))} or len(rows) > 30):
        raise ValueError('Incomplete or inconsistent CNINFO catalog pagination')
    output = []
    for row in rows:
        stamp = row['announcementTime']
        if type(stamp) is not int:
            raise ValueError('Missing epoch timestamp for CNINFO announcement')
        published = (EPOCH + timedelta(milliseconds=stamp)).astimezone(SHANGHAI).date().isoformat()
        checked_date(published, start, day)
        path = row['adjunctUrl']
        match = CNINFO_DOCUMENT.fullmatch(path)
        identity = row['announcementId']
        if row['secCode'] != code or row['orgId'] != org:
            raise ValueError('CNINFO catalog returned a different fund or organization')
        if not match or match.groups() != (published, identity):
            raise ValueError('CNINFO announcement document URL does not match its date and identifier')
        output.append(dict(title=title(row['announcementTitle']), date=published,
                           url='https://static.cninfo.com.cn/' + path, id=identity))
    return output


def catalog_check(job, body, code, start, day):
    """Return complete enumeration of the requested provider scope, including a valid empty catalog."""
    try:
        if (not re.fullmatch(r'[0-9]{6}', code) or type(start) is not date
                or type(day) is not date or start > day or job['name'] != 'catalog_' + code):
            raise ValueError('Invalid official catalog identity or dates')
        if 'effective_url' in job and job['effective_url'] != job['url']:
            raise ValueError('Official catalog source redirected')
        endpoint = urlsplit(job['url'])
        provider = (endpoint.scheme, endpoint.netloc, endpoint.path)
        payload = json.loads(body)
        if not isinstance(payload, dict) or endpoint.fragment:
            raise ValueError('Invalid official catalog body or endpoint')
        if provider == SSE_ENDPOINT:
            name = 'sse'
            rows = sse_rows(job, endpoint.query, payload, code, start, day)
        elif provider == CNINFO_ENDPOINT:
            name = 'cninfo'
            rows = cninfo_rows(job, endpoint.query, payload, code, start, day)
        else:
            raise ValueError('Unrecognized official catalog endpoint')
        if len({row['url'].lower() for row in rows}) != len(rows):
            raise ValueError('Duplicate official announcement document')
        if name == 'cninfo' and len({row['id'] for row in rows}) != len(rows):
            raise ValueError('Duplicate CNINFO announcement identifier')
    except (AttributeError, KeyError, OverflowError, TypeError) as error:
        raise ValueError('Malformed official catalog request or response') from error
    return dict(status='complete', provider=name, code=code, fromDate=str(start), through=str(day),
                count=len(rows), rows=rows)

