# 扩容观察登记核验与 2027 年日历复查

## 登记接口正对照

北京时间 2026 年 12 月 11 日 17:49:18，独立 Ubuntu 用新版采集器完成了对 **12 月 10 日**的三份上交所查询。三份原始响应都是 HTTP 200，复算确认分页、代码、日期、请求时点和内容哈希。此次是已跨 UTC 日期的人工正对照，定时配对计数与正式研究准入均未增加。[收报摘要](register-2026-12-10-v2/result.json) · [原始请求](register-2026-12-10-v2/primary/requests.json) · [快照清单](register-2026-12-10-v2/manifest.json)

| 上交所查询 | 查询区间内行数 | 12 月 10 日相交登记行 | 核对结果 |
| --- | ---: | ---: | --- |
| 全量基金登记 | 85 | 按基金见下 | 原始登记已封存 |
| 513500 标普500 | 5 | 1 | 全表和定向查询等价，登记为开盘临停 `LSTP`，`stopTime=915` |
| 513100 纳指100 | 13 | 1 | 全表和定向查询等价，登记为开盘临停 `LSTP`，`stopTime=915` |

两份定向结果都来自同一个交易所。上交所基金登记的范围为沪市，复算中深市 159920 的登记区间返回 `null`。深交所提供公开停复牌公告，技术规范也描述了发给基金公司的开盘前证券信息文件。目前仍缺已核实的公开逐日深市基金登记来源。沪市查询为空的日期也保留完整性未知；公告正文提供复牌时刻的独立证据。[上交所基金停复牌入口](https://www.sse.com.cn/disclosure/dealinstruc/suspension/fund/) · [深交所停复牌公告](https://www.szse.cn/disclosure/notice/temp/) · [深交所基金公司数据接口规范](https://www.szse.cn/www/marketServices/technicalservice/interface/P020240809675798875168.pdf#page=10)

新版采集把两个标的分别和全表对上，保存区间行数和目标交易日行数。定向和全表返回有效但冲突时，登记原件和收报仍可复算，该基金的登记区间保留未知。工作台可显示“已收证据 · 部分来源”，Agent 的 `latestScheduledSession.registerChecks` 提供 `targetedFundChecks`、`szseRegisterState` 和 `absenceProvesNoSuspensions`。旧版两份原件按原查询口径继续复算，针对券种仍是 513500。

## 首组五日与跨年边界

12 月 11 日 17:30 的正式收盘回执已经存在，确认了 7/12 只的三源价格、12/12 只的量额与 12/12 只的公告目录，跨日登记按现有计划在 12 月 12 日 08:15。标普500和纳指100两份正式正文均说明当日开盘临停、10:30 复牌，实际登记须另行交叉核对。[正式收盘](../2026-12-11-expansion-first-scheduled-close/README.md) · [四份公告正文审核](../2026-12-11-expansion-close-official-notices/README.md)

若 12 月 11 日成为首个成功配对日，首组五个交易日是 **12 月 11、14、15、16、17 日**，第五日登记计划为 **12 月 18 日 08:15**。登记产生终态回执后达到封存条件。若没有回执，08:25 后达到带缺证的封存条件，实际封存由后续运行触发。

北京时间 12 月 11 日 17:41，两所官方目录检索都返回 HTTP 200，现有检索规则均未找到 2027 年年度休市公告，状态为 `waiting_for_both_exchanges`。交易日历的核验覆盖终点为 2026 年 12 月 31 日。从 12 月 11 日到该日可核 15 个交易日，此后观察日期待交易所日历证据。国务院的放假调休安排供交叉核对。[发现器回执](calendar-2027/result.json) · [原始请求](calendar-2027/requests.json) · [快照清单](calendar-2027/manifest.json) · [上交所休市公告](https://www.sse.com.cn/disclosure/dealinstruc/closed/list/) · [深交所公告入口](https://www.szse.cn/disclosure/notice/general/index.html) · [国务院通知](https://big5.www.gov.cn/gate/big5/www.gov.cn/zhengce/content/202611/content_7085101.htm)

## 复算

采集运行与状态服务的更新涉及 [采集脚本](../../scripts/collect_etf_expansion.py)、[工作台和 Agent 状态](../../scripts/etf_expansion_status.py) 和 [原件复算脚本](../../scripts/verify_etf_expansion_close.py)。本次验收在独立环境完成。线上定时任务和服务仍按原排程，证券和账户准入继续遵循现有门槛。

在项目目录运行下列命令。登记复算的预期是源请求数 3、全表 85 行、两只定向均相符、深市区间 `null`、`scheduled=false` 和 `researchAdmission=false`。日历复算的预期是两所 `not_listed`。Ubuntu Python 3.12 的采集、状态和五日封存、公告校验与 Agent 共 28 项相关测试通过。

```bash
python scripts/verify_etf_expansion_close.py --phase register --bundle reports/2026-12-11-expansion-register-v2/register-2026-12-10-v2
python scripts/discover_exchange_calendar.py --verify reports/2026-12-11-expansion-register-v2/calendar-2027
PYTHONPATH=src python -m unittest discover -s tests -p 'test_etf_expansion_capture.py' -v
PYTHONPATH=src python -m unittest discover -s tests -p 'test_etf_expansion_review.py' -v
PYTHONPATH=src python -m unittest discover -s tests -p 'test_etf_expansion_close_notices.py' -v
PYTHONPATH=src python -m unittest discover -s tests -p 'test_etf_expansion_api.py' -v
```
