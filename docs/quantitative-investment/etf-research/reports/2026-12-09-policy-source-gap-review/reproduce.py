"""Reconcile saved official documents outside the frozen V1 policy queue."""

from datetime import datetime
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit

from pypdf import PdfReader

from audit_policy_discovery import manual_capture
from collect_policy_etf_day import usable
from policy_source_watch import INDEXES, TITLE, Page
from review_policy_observations import BodyText, compact
from etf_research.policy_events import TZ, instant
from etf_research.publication import read, sha, verify_bundle


PROJECT = Path(__file__).resolve().parents[2]
SNAPSHOTS = PROJECT / 'data/snapshots'
MINISTRY = SNAPSHOTS / '20261209T104004Z-mof-social-security-order'
DIRECTORIES = SNAPSHOTS / '20261209T104407Z-mof-order-directories'
INDEX = SNAPSHOTS / '20261209T094134Z-policy-dec09-crosscheck'
CSRC = SNAPSHOTS / '20261209T094334Z-csrc-dec09-documents'
SEED = PROJECT / 'reports/2026-11-27-portable-observation/pack/archive/objects'
PARENT_SHA = '4727bc0fc75697e9a47b7a3f040a8cde095d798fc69956d851b7fd3fa73d9ef4'
ORDER_TITLE = '全国社会保障基金境内投资管理办法'
ORDER_TEXT = '完善资本市场稳市机制'
SOURCE_TOKENS = (ORDER_TITLE, '4006050', '4006053')


def body(folder, name):
    return folder / (name + '.body')


def checked_clauses(path, phrases, *, encoding='utf-8-sig'):
    raw = path.read_bytes()
    if encoding != 'utf-8-sig':
        if not re.search(rb'charset[=" ]+' + encoding.encode() + rb'\b', raw[:5000], re.I):
            raise ValueError(f'Declared encoding differs for {path.name}')
        raw = raw.decode(encoding).encode('utf-8')
    text = compact(''.join(BodyText(raw).parts))
    missing = [phrase for phrase in phrases if phrase not in text]
    if missing:
        raise ValueError(f'Official text lacks the expected evidence in {path.name}: {missing}')
    return list(phrases)


def proof(row):
    return {key: row[key] for key in ('url', 'receivedAt', 'sha256')}


def ministry_receipts():
    verify_bundle(MINISTRY)
    run = read(MINISTRY / 'run.json')
    if run['admittedToFrozenInput'] or not run['researchOnly']:
        raise ValueError('Expected the isolated Ministry audit')
    requests = read(MINISTRY / 'requests.json')
    for row in requests:
        canonical = body(MINISTRY, row['name'])
        if (not usable(row) or not row['certificate_verification_enabled']
                or sha(canonical) != row['sha256']
                or canonical.read_bytes() != body(MINISTRY, row['selected_attempt']).read_bytes()
                or not instant(run['startedAt']) <= instant(row['requested_at_utc'])
                <= instant(row['receivedAt']) <= instant(run['finishedAt'])):
            raise ValueError(f'Ministry response does not verify: {row["name"]}')
        for attempt in row['attempts']:
            if sha(body(MINISTRY, attempt['name'])) != attempt['sha256']:
                raise ValueError('Saved attempt differs from the receipt')
    return {row['name']: row for row in requests}, run


def consultation(rows, prefix):
    notice = prefix + '_notice'
    draft = prefix + '_draft'
    location = checked_clauses(body(CSRC, notice), ('征求意见稿', '意见反馈截止时间为2027年1月4日'))
    tail = compact(PdfReader(body(CSRC, draft)).pages[-1].extract_text())
    if not re.search(r'实施日期】本规则自X?年X?月X?日起施行', tail):
        raise ValueError('Saved draft lacks the original effective-date placeholder')
    return dict(disposition='draft_consultation', source=proof(rows[notice]), draft=proof(rows[draft]),
                locators=location, consultationClosesOn='2027-01-04', effectiveOn=None, independentEvent=False)


def shadow_assessment(index, csrc):
    prior_source = SEED / PARENT_SHA[:2] / PARENT_SHA
    if sha(prior_source) != PARENT_SHA:
        raise ValueError('November 27 parent source hash differs')
    parent_words = checked_clauses(prior_source, (ORDER_TEXT, '上市公司加大分红回购力度', '中长期资金入市支持引导政策'))
    agenda_words = checked_clauses(body(INDEX, 'agenda_01'), (ORDER_TEXT, '分析研究2027年经济工作'))
    governance_words = checked_clauses(body(CSRC, 'governance'), (
        '2026年4月以来', '11月27日，国务院常务会议', '开展专项核查180家次', '研究制定更有针对性的独立董事履职指引'))
    return dict(politburo=dict(disposition='same_theme_independence_unconfirmed', source=proof(index['agenda_01']),
                               locators=agenda_words, overlap=dict(sha256=PARENT_SHA, locators=parent_words),
                               independentEvent=False),
                governance=dict(disposition='existing_initiative_progress', source=proof(csrc['governance']),
                                locators=governance_words, independentEvent=False),
                insider=consultation(csrc, 'insider'), nonpublic=consultation(csrc, 'nonpublic'))


def order_evidence(ministry, run):
    new = body(MINISTRY, 'mof_order_117')
    publication = datetime.strptime(Page(new.read_bytes()).meta['pubdate'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=TZ)
    if not publication < instant(ministry['mof_order_117']['receivedAt']):
        raise ValueError('Ministry capture precedes publication')
    official = checked_clauses(new, (
        '2026年11月27日', '建立健全对全国社会保障基金投资运营的长周期考核机制',
        '经国务院批准的股票指数投资、交易型开放式指数基金以及其他产品和工具',
        '境内和境外投资全口径管理', '按成本计算', '汇金债，合计不得低于40%', '银行存款的比例不得低于10%',
        '在一家银行的存款不得高于全国社会保障基金银行存款总额的25%', '资产证券化产品，合计不得高于20%',
        '上市公司优先股，合计不得高于40%', '直接股权投资、非上市公司优先股合计不得高于20%',
        '产业投资基金和股权投资基金合计不得高于10%', '上市公司优先股和非上市公司优先股合计不得高于5%',
        '第五十九条本办法自2027年1月1日起施行', '劳动和社会保障部令第12号）同时废止'))
    older = checked_clauses(body(MINISTRY, 'mof_order_12'), (
        '2001年12月13日', '划入社保基金的货币资产的投资，按成本计算', '银行存款和国债投资的比例不得低于50%',
        '在一家银行的存款不得高于社保基金银行存款总额的50%', '企业债、金融债投资的比例不得高于10%',
        '证券投资基金、股票投资的比例不得高于40%'))
    explanation_words = ('直接股权类产品的比例分别不得高于20%、40%、30%', '长周期考核机制')
    checked_clauses(body(MINISTRY, 'mof_explanation'), explanation_words)
    checked_clauses(body(MINISTRY, 'mof_explanation_mobile'), explanation_words, encoding='gb2312')
    other = checked_clauses(body(MINISTRY, 'mof_order_116'), ('注册会计师行业严重失信主体名单管理办法',))
    order_url = ministry['mof_order_117']['url']
    attachments = {urljoin(order_url, url) for url, _ in Page(new.read_bytes()).links
                   if urlsplit(url).path.lower().endswith(('.pdf', '.doc', '.docx', '.ofd', '.zip'))}
    if attachments != set(run['officialDocumentAttachments']):
        raise ValueError('Official order attachment inventory changed')
    return dict(classification='implementation_rule_candidate_outside_v1_sources',
                signedOn='2026-11-27', publishedAt=publication.isoformat(), effectiveOn='2027-01-01',
                source=proof(ministry['mof_order_117']), locators=official, linkedAttachments=sorted(attachments),
                explanation=dict(desktop=proof(ministry['mof_explanation']), mobile=proof(ministry['mof_explanation_mobile']),
                                 locators=list(explanation_words)),
                superseded=dict(source=proof(ministry['mof_order_12']), locators=older),
                unrelatedOrder116=dict(source=proof(ministry['mof_order_116']), locators=other))


def ministry_directories(order_url):
    directories = manual_capture(DIRECTORIES)
    output = []
    for name, row in directories.items():
        index = body(DIRECTORIES, name).read_text(encoding='utf-8-sig')
        items = re.findall(r'<li\b[^>]*>.*?</li>', index, re.I | re.S)
        item, = (item for item in items if '4006050.htm' in item)
        href, title = next(iter(Page(item.encode('utf-8')).links))
        listed = re.search(r'<span>\s*(\d{4}-\d{2}-\d{2})\s*</span>', item)
        if urljoin(row['url'], href) != order_url or '第117号' not in title or listed is None:
            raise ValueError(f'Order source or listing date is unverified in {name}')
        output.append(dict(**proof(row), locatedOrderUrl=order_url, listedOn=listed[1], datePrecision='day'))
    return output


def reproduce():
    ministry, run = ministry_receipts()
    index, csrc = manual_capture(INDEX), manual_capture(CSRC)
    screens = {}
    for name in (*INDEXES, 'csrc_news_feed'):
        raw = body(INDEX, name).read_text(encoding='utf-8-sig')
        matches = [token for token in SOURCE_TOKENS if token in raw]
        if matches:
            raise ValueError(f'The official Order 117 source appears in the saved directory {name}')
        screens[name] = dict(**proof(index[name]), matchedIdentifiers=matches)
    directories = ministry_directories(ministry['mof_order_117']['url'])
    return dict(schemaVersion=1, admittedToFrozenInput=False, asOf=read(DIRECTORIES / 'run.json')['finishedAt'],
                snapshotManifests={folder.name: sha(folder / 'manifest.json')
                                   for folder in (MINISTRY, DIRECTORIES, INDEX, CSRC)},
                frozenDiscovery=dict(registeredIndexes=INDEXES, orderTitleMatches=bool(TITLE.search(ORDER_TITLE)),
                                     priorDirectoryScreen=screens),
                ministryDirectoryScreen=directories, shadowAssessment=shadow_assessment(index, csrc),
                order117=order_evidence(ministry, run))


if __name__ == '__main__':
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, allow_nan=False))
