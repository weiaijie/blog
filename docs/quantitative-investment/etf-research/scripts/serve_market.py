"""Serve the read-only research dashboard, or export its verified data for static viewing."""
import argparse
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import Lock
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from etf_research.admission import load_incremental, sessions_between
from etf_research.forward import digest, prefix_digest
from etf_research.publication import inside, read, sha, verify_bundle
from etf_research.workbench_assets import workbench_assets
import interactive_backtest as interactive
from etf_expansion_api import PATHS as EXPANSION_PATHS
import recent_backtest
import model_replay
import method_windows
import method_gap
import factor_lab
import adx_bond
import adx_trades
import adx_shortfall
from market_evidence import SNAPS
from cross_market_quotes import THROUGH, cross_quotes

SITE = ROOT/'site'
ASSETS = {'/': ('market.html','text/html'), '/market.html': ('market.html','text/html'),
          '/market.css': ('market.css','text/css'), '/market.js': ('market.js','text/javascript'),
          '/vendor-charts/lightweight-charts-5.0.9.js': ('vendor-charts/lightweight-charts-5.0.9.js','text/javascript'),
          '/backtest.html': ('backtest.html','text/html'), '/backtest.css': ('backtest.css','text/css'),
          '/backtest.js': ('backtest.js','text/javascript'), '/backtest-data.json': ('backtest-data.json','application/json'),
          '/vendor-vue/vue-3.5.22.runtime.global.prod.js': ('vendor-vue/vue-3.5.22.runtime.global.prod.js','text/javascript'),
          '/vendor-vue/LICENSE': ('vendor-vue/LICENSE','text/plain'),
          '/adx-bond.js': ('adx-bond.js','text/javascript'),
          '/adx-trades.js': ('adx-trades.js','text/javascript'),
          '/adx-shortfall.js': ('adx-shortfall.js','text/javascript'),
          '/factor-lab.js': ('factor-lab.js','text/javascript'),
          '/factor-shortfall.js': ('factor-shortfall.js','text/javascript'),
          '/method-gap.js': ('method-gap.js','text/javascript'),
          '/method-windows.js': ('method-windows.js','text/javascript'),
          '/strategy-controls.js': ('strategy-controls.js','text/javascript'),
          '/model-replay.js': ('model-replay.js','text/javascript'),
          '/interactive.js': ('interactive.js','text/javascript'), '/interactive.css': ('interactive.css','text/css'),
          '/overlay.js': ('overlay.js','text/javascript'),
          '/entry-windows.json': ('entry-windows.json','application/json'),
          '/vendor-charts/LICENSE.txt': ('vendor-charts/LICENSE.txt','text/plain')}
guard = Lock()


ASSETS['/strategy-catalog.json'] = ('strategy-catalog.json', 'application/json')
ASSETS['/stock-research.json'] = ('stock-research.json', 'application/json')
ASSETS.update(workbench_assets(SITE))


@lru_cache(maxsize=1)
def history():
    _, _, bars, _ = interactive.inputs()
    return bars


@lru_cache(maxsize=1)
def payload(pointer_bytes):
    pointer = json.loads(pointer_bytes)
    folder = inside(ROOT,pointer['bundle'])
    verify_bundle(folder)
    if sha(folder/'manifest.json') != pointer['bundle_manifest_sha256']:
        raise ValueError('Bundle digest mismatch')
    checkpoint = folder/'forward_checkpoint.json'
    if inside(ROOT,pointer['checkpoint']) != checkpoint:
        raise ValueError('Checkpoint outside active bundle')
    state = read(checkpoint)
    checksum = digest({k:v for k,v in state.items() if k!='checkpoint_sha256'})
    if (state['real_money'] is not False or checksum != state['checkpoint_sha256'] or
            checksum != pointer['checkpoint_sha256'] or state['as_of']!=pointer['as_of']):
        raise ValueError('Checkpoint identity mismatch')
    audit = read(folder/'admission.json')
    data, rebuilt = load_incremental(SNAPS, audit['snapshot'])
    as_of = date.fromisoformat(state['as_of'])
    if rebuilt!=audit or data.sessions[-1]!=as_of or prefix_digest(data,as_of)!=state['admitted_prefix_sha256']:
        raise ValueError('Account and market data differ')
    from etf_research.exchange_calendar import calendar_at
    calendar=calendar_at(ROOT,datetime.now(timezone.utc)).ranges
    historical = history()
    extra = cross_quotes(historical, calendar) if as_of >= THROUGH else {}
    candles = {}
    for symbol,old in historical.items():
        prices = dict(old)
        prices.update(extra.get(symbol, {}))
        if symbol in data.bars:
            current = data.bars[symbol]
            if any(prices[d]!=current[d] for d in prices.keys() & current.keys()):
                raise ValueError('Revised OHLC on overlap: '+symbol)
            cutoff = max(old)
            prices.update({d:v for d,v in current.items() if d>cutoff})
        candles[symbol] = [[d.isoformat(),float(b.open),float(b.high),float(b.low),float(b.close)]
                           for d,b in sorted(prices.items())]
    portfolio=state['portfolios']['monthly_50_50_base']
    curve=[[r['date'],float(r['equity'])] for r in portfolio['daily']]
    if len(curve)!=state['forward_sessions'] or curve[-1][0]!=state['as_of']:
        raise ValueError('Forward observations incomplete')
    end=as_of+timedelta(days=31)
    if str(end.year) not in calendar:
        end=date(as_of.year,12,31)
    following=sessions_between(calendar,as_of+timedelta(days=1),end)
    view=dict(asOf=state['as_of'],start=state['forward_start'],sessions=state['forward_sessions'],
              initial=float(portfolio['summary']['initial_cash']),curve=curve,candles=candles,
              nextSession=str(following[0]) if following else None)
    options = interactive.OPTIONS
    coverage = {}
    for symbol,rows in candles.items():
        first = options['domesticFirst'] if symbol in ('510300','511010') else options['overseasFirst']
        windows = [[first,options['last']]]
        if symbol == '513500':
            windows = [[first,options['preSplitLast']],[options['first'],options['last']]]
        coverage[symbol] = dict(quoteStart=rows[0][0], quoteThrough=rows[-1][0], quotes=len(rows),
                                backtestWindows=windows)
    view['coverage'] = coverage
    return json.dumps(view,ensure_ascii=False,separators=(',',':')).encode()


def latest():
    with guard:
        return payload((ROOT/'config/active_run.json').read_bytes())


PROFILE_PATHS = {'/api/'+version: profile for profile,version in recent_backtest.API_VERSIONS.items()}


CALCULATIONS = {'/api/v1/backtest/adx-shortfall': adx_shortfall.compare,
                '/api/v1/backtest/adx-shortfall-detail': adx_shortfall.detail,
                '/api/v1/backtest/adx-trades': adx_trades.compare,
                '/api/v1/backtest/adx-trade-detail': adx_trades.detail,
                '/api/v1/backtest/adx-bond': adx_bond.compare,
                '/api/v1/backtest/adx-bond-detail': adx_bond.detail,
                '/api/v1/backtest/technical-factors': factor_lab.compare,
                '/api/v1/backtest/technical-detail': factor_lab.detail,
                '/api/v1/backtest/method-gap': method_gap.gap_detail,
                '/api/v1/backtest/method-windows': method_windows.compare,
                '/api/v1/backtest/method-detail': method_windows.detail,
                '/api/v1/backtest/replay': model_replay.replay,
                '/api/v1/backtest': interactive.backtest,
                '/api/v1/backtest/windows': interactive.entry_windows,
                '/api/v1/backtest/compare': interactive.compare_windows,
                '/api/v1/backtest/overlay': interactive.same_window}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.reply(True)

    def do_HEAD(self):
        self.reply(False)

    def reply(self, send_body):
        url = urlsplit(self.path)
        path = url.path
        status = 200
        namespace = '/'.join(path.split('/')[:3])
        profile = PROFILE_PATHS.get(namespace)
        prefix = namespace+'/backtest'
        if path in EXPANSION_PATHS:
            kind = 'application/json'
            try:
                from etf_expansion_api import answer
                body = interactive.encode(answer(EXPANSION_PATHS[path], url.query, ROOT, datetime.now(timezone.utc)))
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError, ValueError, KeyError, TypeError, ArithmeticError, ImportError) as exc:
                self.log_error('ETF expansion evidence unavailable: %s', exc)
                status,body = 503,interactive.encode({'error':'ETF 扩容证据暂无法核验。'})
        elif path == '/api/v1/research/observation':
            kind = 'application/json'
            try:
                import observation_status
                from etf_research.policy_events import instant
                params = interactive.request_params(url.query, (), ('day', 'before', 'asOf'))
                if 'day' in params and 'before' in params:
                    raise interactive.InputError('请选择交易日查询或向前翻页。')
                now = datetime.now(timezone.utc)
                cutoff = params.pop('asOf',None)
                try:
                    observed = instant(cutoff) if cutoff is not None else now
                    if observed>now:
                        raise ValueError('核查时点须早于或等于当前时间。')
                    for value in params.values():
                        observation_status.parse_day(value)
                except ValueError as exc:
                    raise interactive.InputError(str(exc)) from exc
                body = interactive.encode(observation_status.report(
                    *observation_status.production_paths(),observed=observed,price_project=ROOT,**params))
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ImportError) as exc:
                self.log_error('Observation status unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'独立采集状态暂无法核验。'})
        elif path == '/api/v1/research/forward-milestones':
            kind = 'application/json'
            try:
                from forward_milestones import active_report, publication_report
                from etf_research.policy_events import instant
                from forward_public_readback import public_summary
                params = interactive.request_params(url.query, (), ('asOf',))
                now = datetime.now(timezone.utc)
                observed = now
                if 'asOf' in params:
                    try:
                        observed = instant(params['asOf'])
                        if observed>now:
                            raise ValueError('核查时点须早于或等于当前时间。')
                    except ValueError as exc:
                        raise interactive.InputError(str(exc)) from exc
                    report = publication_report(ROOT,observed)
                else:
                    report = active_report(ROOT,observed=observed)
                if report is None:
                    status,body = 404,interactive.encode({'error':'该时点没有可核验的前瞻账户发布回执。'})
                else:
                    body = interactive.encode(dict(report,githubReadback=public_summary(ROOT,observed)))
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ArithmeticError,ImportError) as exc:
                self.log_error('Forward milestone report unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'前瞻模拟账户的检查点暂无法核验。'})
        elif path == '/api/v1/research/daily-source-timing':
            kind = 'application/json'
            try:
                from audit_daily_source_timing import daily_source_view
                from etf_research.policy_events import TZ, instant
                params = interactive.request_params(url.query, (), ('day','asOf'))
                now = datetime.now(timezone.utc)
                try:
                    observed = instant(params['asOf']) if 'asOf' in params else now.astimezone(TZ)
                    day = date.fromisoformat(params['day']) if 'day' in params else None
                    if observed>now or (day and (day.isoformat()!=params['day'] or day>observed.astimezone(TZ).date())):
                        raise ValueError('请使用 YYYY-MM-DD 日期，且日期与核查时点均须已到。')
                except ValueError as exc:
                    raise interactive.InputError(str(exc)) from exc
                body = interactive.encode(daily_source_view(ROOT, observed, day))
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ArithmeticError,ImportError) as exc:
                self.log_error('Daily source audit unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'收盘行情原件暂无法核验。'})
        elif path == '/api/v1/research/observation/calendar-watch':
            kind = 'application/json'
            try:
                from observation_calendar_status import calendar_report, parse_year
                from observation_status import production_paths
                from etf_research.policy_events import instant
                params = interactive.request_params(url.query, (), ('year','asOf'))
                now = datetime.now(timezone.utc)
                try:
                    year = parse_year(params['year']) if 'year' in params else None
                    observed = instant(params['asOf']) if 'asOf' in params else now
                    if observed>now:
                        raise ValueError('核查时点须早于或等于当前时间。')
                except ValueError as exc:
                    raise interactive.InputError(str(exc)) from exc
                body = interactive.encode(calendar_report(ROOT,*production_paths(),observed,year=year))
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ImportError) as exc:
                self.log_error('Calendar evidence unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'年度交易日历证据暂无法核验。'})
        elif path == '/api/v1/research/observation/breadth':
            kind = 'application/json'
            try:
                from observation_breadth_status import breadth_view, production_paths as breadth_paths
                from observation_status import parse_day
                from etf_research.policy_events import TZ, instant
                params = interactive.request_params(url.query, (), ('day','asOf'))
                now = datetime.now(timezone.utc)
                try:
                    observed = instant(params['asOf']) if 'asOf' in params else now
                    if observed>now:
                        raise ValueError('核查时点须早于或等于当前时间。')
                    day = parse_day(params['day']) if 'day' in params else observed.astimezone(TZ).date()
                    if day>observed.astimezone(TZ).date():
                        raise ValueError('交易日须早于或等于核查日。')
                except ValueError as exc:
                    raise interactive.InputError(str(exc)) from exc
                body = interactive.encode(breadth_view(ROOT,*breadth_paths(),day,observed))
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ArithmeticError,ImportError) as exc:
                self.log_error('Market breadth unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'沪市广度试点回执暂无法核验。'})
        elif path == '/api/v1/research/observation/runtime-health':
            kind = 'application/json'
            try:
                from observation_runtime_health import health_view
                interactive.request_params(url.query, (), ())
                body = interactive.encode(health_view(ROOT,datetime.now(timezone.utc)))
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ImportError) as exc:
                self.log_error('Independent runtime health unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'独立研究健康记录暂无法核验。'})
        elif path == '/api/v1/research/observation/continuity':
            kind = 'application/json'
            try:
                from observation_continuity import audit
                from observation_status import production_paths
                from etf_research.policy_events import instant
                params = interactive.request_params(url.query, (), ('asOf','decisionTiming'))
                now = datetime.now(timezone.utc)
                try:
                    observed = instant(params['asOf']) if 'asOf' in params else now
                    if observed>now:
                        raise ValueError('核查时点须早于或等于当前时间。')
                    if params.get('decisionTiming','1')!='1':
                        raise ValueError('decisionTiming 须为 1。')
                except ValueError as exc:
                    raise interactive.InputError(str(exc)) from exc
                include_timing = 'decisionTiming' in params
                result = audit(*production_paths(),observed,include_decision_timing=include_timing)
                if include_timing:
                    from observation_source_timing import baseline_view

                    try:
                        baseline = baseline_view(ROOT,observed)
                        result['eveningComparison'] = dict(status='verified',**baseline) if baseline else dict(status='outside_cutoff')
                    except (OSError,ValueError,KeyError,TypeError) as exc:
                        self.log_error('Evening decision comparison unavailable: %s',exc)
                        result['eveningComparison'] = dict(status='unverified')
                body = interactive.encode(result)
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ImportError) as exc:
                self.log_error('Independent continuity audit unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'独立采集连续性暂无法核验。'})
        elif path in ('/api/v1/research/observation/policy-review','/api/v1/research/observation/policy-queue'):
            kind = 'application/json'
            try:
                from observation_status import production_paths
                from etf_research.policy_events import instant
                params = interactive.request_params(url.query, (), ('asOf',))
                now = datetime.now(timezone.utc)
                try:
                    observed = instant(params['asOf']) if 'asOf' in params else now
                    if observed > now:
                        raise ValueError('审核时点须早于或等于当前时间。')
                except ValueError as exc:
                    raise interactive.InputError(str(exc)) from exc
                root,store = (path.resolve() for path in production_paths())
                if not (root/'reports/research-observation').is_dir() or not (store/'snapshots').is_dir():
                    raise FileNotFoundError('Observation review archive unavailable')
                if path.endswith('/policy-queue'):
                    from observation_policy_audit_notes import policy_coverage_audit
                    from observation_policy_queue import queue
                    result = queue(root,store,observed)
                    result['coverageAudit'] = policy_coverage_audit(ROOT,observed)
                    body = interactive.encode(result)
                else:
                    from review_policy_observations import review_progress
                    body = interactive.encode(review_progress(root,store,observed))
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ImportError) as exc:
                self.log_error('Observation policy audit unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'政策审核证据暂无法核验。'})
        elif path == '/api/v1/research/observation/monthly':
            kind = 'application/json'
            try:
                from observation_monthly import parse_month
                from observation_status import production_paths
                from seal_observation_monthly import monthly_research_view
                from etf_research.policy_events import TZ, instant
                now = datetime.now(timezone.utc)
                params = interactive.request_params(url.query, (), ('month','asOf'))
                try:
                    observed = instant(params['asOf']) if 'asOf' in params else now
                    if observed > now:
                        raise ValueError('核查时点须早于或等于当前时间。')
                    current = observed.astimezone(TZ).date().isoformat()[:7]
                    month = params.get('month',current)
                    parse_month(month)
                    if month > current:
                        raise ValueError('所选月份须在核查时点所属月份或之前。')
                except ValueError as exc:
                    raise interactive.InputError(str(exc)) from exc
                body = interactive.encode(monthly_research_view(*production_paths(),month,observed))
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ImportError) as exc:
                self.log_error('Monthly observation coverage unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'月度覆盖暂无法核验。'})
        elif path == '/api/v1/research/observation/training-coverage':
            kind = 'application/json'
            try:
                from observation_status import production_paths
                from observation_training_coverage import training_coverage
                from etf_research.policy_events import instant
                params = interactive.request_params(url.query, (), ('asOf','calendarCapacity'))
                now = datetime.now(timezone.utc)
                try:
                    observed = instant(params['asOf']) if 'asOf' in params else now
                    if observed > now:
                        raise ValueError('核查时点须早于或等于当前时间。')
                    if params.get('calendarCapacity','1') != '1':
                        raise ValueError('calendarCapacity 须为 1。')
                except ValueError as exc:
                    raise interactive.InputError(str(exc)) from exc
                body = interactive.encode(training_coverage(*production_paths(), observed,
                                          include_calendar_capacity='calendarCapacity' in params))
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ImportError) as exc:
                self.log_error('Training coverage unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'训练准入进度暂无法核验。'})
        elif path == '/api/v1/research/observation/sample-ledger':
            kind = 'application/json'
            try:
                from observation_sample_ledger import sample_ledger
                from observation_status import parse_day, production_paths
                from etf_research.policy_events import TZ, instant
                params = interactive.request_params(url.query, ('day',), ('asOf',))
                now = datetime.now(timezone.utc)
                try:
                    observed = instant(params['asOf']) if 'asOf' in params else now
                    day = parse_day(params['day'])
                    if observed > now or day > observed.astimezone(TZ).date():
                        raise ValueError('交易日和核查时点须已到。')
                except ValueError as exc:
                    raise interactive.InputError(str(exc)) from exc
                body = interactive.encode(sample_ledger(*production_paths(), observed, selected_day=day))
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ArithmeticError,ImportError) as exc:
                self.log_error('Observation sample ledger unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'逐日样本台账暂无法核验。'})
        elif path == '/api/v1/research/observation/evaluation':
            kind = 'application/json'
            try:
                from observation_evaluation_status import ARCHIVE_ID, evaluation_view
                from observation_status import production_paths
                from seal_observation_decision import first_archive
                params = interactive.request_params(url.query, (), ('archive',))
                archive = params.get('archive')
                if archive is not None and not ARCHIVE_ID.fullmatch(archive):
                    raise interactive.InputError('评估归档校验值须为 64 位小写十六进制。')
                root,store = (x.resolve() for x in production_paths())
                observed = datetime.now(timezone.utc)
                data = evaluation_view(root,store,observed,first_archive(root,store,observed),
                                       details=True,archive=archive)
                if archive is not None and data['report'] is None:
                    status = 404
                body = interactive.encode(data)
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,TypeError,ImportError) as exc:
                self.log_error('Evaluation unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'评估归档暂无法核验。'})
        elif path in ('/api/v1/research/policy-pilot','/api/v1/research/policy-pilot/as-of'):
            kind = 'application/json'
            try:
                import policy_pilot
                if path.endswith('/as-of'):
                    params = interactive.request_params(url.query,('decision_at',))
                    try:
                        cutoff = policy_pilot.decision_time(params['decision_at'])
                    except ValueError as exc:
                        raise interactive.InputError(str(exc)) from exc
                    result = policy_pilot.as_of(cutoff)
                else:
                    interactive.request_params(url.query,())
                    result = policy_pilot.report()
                body = interactive.encode(result)
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,ImportError) as exc:
                self.log_error('Policy research unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'政策研究证据未通过核验。'})
        elif profile and (path == prefix or path.startswith(prefix+'/')):
            kind = 'application/json'
            operation = path.removeprefix(prefix).removeprefix('/') or 'account'
            try:
                if profile == recent_backtest.RECENT and operation in ('new-window-attribution','new-window-attribution-detail'):
                    import new_window_attribution
                    if operation=='new-window-attribution':
                        interactive.request_params(url.query,())
                        result=new_window_attribution.report()
                    else:
                        result=new_window_attribution.detail(interactive.request_params(url.query,('case',)))
                    body=interactive.encode(result)
                elif profile == recent_backtest.DEC10 and operation in ('data-change-from-nov20','data-change-from-nov20-detail'):
                    import nov20_dec10_change as comparison
                    if operation == 'data-change-from-nov20':
                        interactive.request_params(url.query, ())
                        result = comparison.report()
                    else:
                        result = comparison.detail(interactive.request_params(url.query, ('case',)))
                    body = interactive.encode(result)
                elif profile in (recent_backtest.RECENT, recent_backtest.LATEST, recent_backtest.DEC10, recent_backtest.DEC11) and operation in ('data-change','data-change-detail'):
                    if profile == recent_backtest.DEC11:
                        comparison = recent_backtest.data_module(profile)
                    elif profile == recent_backtest.DEC10:
                        import dec10_change as comparison
                    elif profile == recent_backtest.LATEST:
                        import november_change as comparison
                    else:
                        import data_change_report as comparison
                    if operation=='data-change':
                        interactive.request_params(url.query,())
                        result=comparison.report()
                    else:
                        result=comparison.detail(interactive.request_params(url.query,('case',)))
                    body=interactive.encode(result)
                elif operation in ('options','evidence'):
                    if url.query:
                        raise interactive.InputError('数据版本与证据入口不接受额外参数。')
                    result = recent_backtest.options(profile)
                    body = interactive.encode(result if operation=='options' else result['evidence'])
                elif operation in recent_backtest.OPERATIONS:
                    body = interactive.encode(recent_backtest.calculate(operation,recent_backtest.parameters(operation,url.query),profile))
                else:
                    self.send_error(404)
                    return
            except interactive.InputError as exc:
                status,body = 400,interactive.encode({'error':str(exc)})
            except (OSError,ValueError,KeyError,IndexError,ImportError) as exc:
                self.log_error('Recent research unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'近期数据证据核验未通过，未继续计算。'})
        elif profile and path == namespace+'/market-data':
            kind = 'application/json'
            try:
                provider = recent_backtest.data_module(profile)
                view = json.loads(latest())
                _,_,bars,_ = provider.admitted()[0]
                for symbol,values in bars.items():
                    existing = {row[0]:row for row in view['candles'][symbol]}
                    if profile in (recent_backtest.DEC09, recent_backtest.DEC10, recent_backtest.DEC11):
                        # The live forward bundle can contain newer domestic rows than this research profile.
                        existing = {day: row for day, row in existing.items() if day <= str(provider.THROUGH)}
                    recent = {str(d):[str(d),float(b.open),float(b.high),float(b.low),float(b.close)] for d,b in values.items()}
                    if any(existing[d] != recent[d] for d in existing.keys() & recent.keys()):
                        raise ValueError('Live and versioned quote histories disagree: '+symbol)
                    existing.update(recent)
                    rows = [existing[d] for d in sorted(existing)]
                    view['candles'][symbol] = rows
                    coverage = view['coverage'][symbol]
                    coverage.update(quoteThrough=rows[-1][0],quotes=len(rows))
                    coverage['backtestWindows'][-1][1] = str(provider.THROUGH)
                view['researchDataVersion'] = profile
                body = interactive.encode(view)
            except (OSError,ValueError,KeyError,IndexError) as exc:
                self.log_error('Recent market data unavailable: %s',exc)
                status,body = 503,interactive.encode({'error':'近期行情核验暂不可用。'})
        elif path == '/api/v1/backtest/options':
            body, kind = interactive.encode(dict(interactive.OPTIONS, methodWindowsDefaults=method_windows.DEFAULTS,
                adxBondDefaults=adx_bond.DEFAULTS, adxBondEndpoint='/api/v1/backtest/adx-bond',
                adxTradesDefaults=adx_trades.DEFAULTS, adxTradesEndpoint='/api/v1/backtest/adx-trades',
                adxShortfallEndpoint='/api/v1/backtest/adx-shortfall',
                technicalFactorsDefaults=factor_lab.DEFAULTS, technicalFactorsEndpoint='/api/v1/backtest/technical-factors',
                factorShortfallEndpoint='/api/v1/backtest/factor-shortfall',
                methodGapEndpoint='/api/v1/backtest/method-gap', methodGapCase=method_gap.CASE,
                methodWindowsEndpoint='/api/v1/backtest/method-windows', methodDetailEndpoint='/api/v1/backtest/method-detail')), 'application/json'
        elif path in CALCULATIONS:
            kind = 'application/json'
            try:
                calculate = CALCULATIONS[path]
                keys, optional = interactive.DEFAULTS, ()
                if calculate is adx_shortfall.compare:
                    keys = ()
                elif calculate is adx_shortfall.detail:
                    keys = ('start',)
                elif calculate is adx_trades.compare:
                    keys = adx_trades.DEFAULTS
                elif calculate is adx_trades.detail:
                    keys, optional = (*adx_trades.DEFAULTS, 'fees'), ('episode',)
                elif calculate in (method_windows.compare, method_windows.detail, method_gap.gap_detail):
                    keys = method_windows.DEFAULTS
                elif calculate is adx_bond.detail:
                    keys, optional = adx_bond.DEFAULTS, ('year',)
                elif calculate in (factor_lab.compare, factor_lab.detail, adx_bond.compare):
                    keys = factor_lab.DEFAULTS
                elif calculate is model_replay.replay:
                    keys, optional = (*interactive.DEFAULTS, 'model', 'step'), ('installments',)
                body = interactive.encode(calculate(interactive.request_params(url.query, keys, optional)))
            except interactive.InputError as exc:
                status, body = 400, interactive.encode({'error': str(exc)})
            except (OSError, ValueError, KeyError, IndexError, ImportError) as exc:
                self.log_error('Historical replay unavailable: %s', exc)
                status, body = 503, interactive.encode({'error': '已核验的历史数据暂时不可用。'})
        elif path=='/api/v1/backtest/factor-shortfall':
            if url.query:
                status,body = 400,interactive.encode({'error':'本报告使用已归档的固定样本和基准费用。'})
            else:
                try:
                    body=(ROOT/'reports/2026-11-10-multifactor-shortfall/cohort.json').read_bytes()
                except OSError:
                    self.send_error(503,'Archived cohort unavailable')
                    return
            kind='application/json'
        elif path=='/market-data.json':
            try:
                body,kind=latest(),'application/json'
            except (OSError,ValueError,KeyError,IndexError) as exc:
                self.log_error('Research verification failed: %s', exc)
                self.send_error(503,'Verified research unavailable')
                return
        elif path in ASSETS:
            name,kind=ASSETS[path]
            body=(SITE/name).read_bytes()
        else:
            self.send_error(404)
            return
        self.send_response(status)
        self.send_header('Content-Type',kind+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        if send_body:
            self.wfile.write(body)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--bind',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=18766)
    parser.add_argument('--export',type=Path)
    args=parser.parse_args()
    if args.export:
        args.export.write_bytes(latest())
    else:
        latest()
        ThreadingHTTPServer((args.bind,args.port),Handler).serve_forever()
