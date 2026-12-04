# 2027 年交易日历检查与 2026 年正对照

北京时间 12 月 4 日 11:42，上交所官方休市目录和深交所官方标题查询均返回 HTTP 200，均未找到 2027 年年度通知。紧接着用同一流程取得 2026 年两份年度原文，解析出的 7 段休市安排与已登记日历逐条一致。行情和独立研究两处生产副本读取同一份日历，2026 年有 242 个交易日，2027 年仍待两家交易所公告和正式登记。[2027 原始响应](../../data/snapshots/20261204T034201Z-exchange-calendar-discovery-2027/result.json) · [2026 对照原文及解析](../../data/snapshots/20261204T034202Z-exchange-calendar-discovery-2026/annual/calendar.json) · [核验明细](verification.json)

工作台和 Agent 的跨年结果仍列出 12 月 28 日至 31 日起算的四个窗口，依次缺 1 至 4 个交易日，12 月月报的封存时点也待核定。11 月 30 日起算的首窗使用 2026 年日历，仍按 12 月 4 日收盘与标签归档查验。样本外区间的可用交易日总数等 2027 年日历准入后再核对。[已上线的跨年查询](../2026-12-04-cross-year-calendar-workbench/README.md)

```bash
export PYTHONPATH=src:scripts
python scripts/discover_exchange_calendar.py --verify data/snapshots/20261204T034201Z-exchange-calendar-discovery-2027
python scripts/discover_exchange_calendar.py --verify data/snapshots/20261204T034202Z-exchange-calendar-discovery-2026
```
