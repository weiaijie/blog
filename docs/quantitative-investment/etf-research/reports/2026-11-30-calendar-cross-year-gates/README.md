# 2027 年交易日历复查和跨年影响

11 月 30 日北京时间 18:36，上海证券交易所休市公告目录及深圳证券交易所官方标题搜索均返回 HTTP 200，按现有匹配规则均未找到 2027 年年度休市公告。已保存实际请求、收报时间和响应哈希。国务院公布的 2027 年放假调休安排可用于交叉核对，年度日历仍按交易所双源原文准入。[沪深搜索的原始响应](../../data/snapshots/20261130T103628Z-calendar-2027-recheck/requests.json) · [上交所休市目录](https://www.sse.com.cn/disclosure/dealinstruc/closed/list/) · [深交所公告入口](https://www.szse.cn/disclosure/notice/general/index.html) · [国务院放假安排](https://big5.www.gov.cn/gate/big5/www.gov.cn/zhengce/content/202611/content_7085101.htm)

主项目和 Ubuntu 独立研究台账使用同一份已核验日历。按已确认的 23 个 12 月交易日核对五日窗口，19 个窗口的五个持有日都在 2026 年。最后一个是 12 月 25 日至 31 日，最早于 12 月 31 日 16:00 可以核验。12 月 28、29、30、31 日起算的四个窗口，需要 2027 年日历才能确认持有期结束时刻。这些是日历核对结果，样本和标签由相应日期的实际定时证据确定。[逐日计算和日历哈希](verification.json)

11 月月报的最早封存时刻仍为 12 月 1 日 08:55。12 月月报保留已确认的交易日，月底后首个交易日以及封存时刻等待交易所年度证据。[跨年准入流程](../2026-11-27-calendar-handoff/README.md)

```bash
export PYTHONPATH=src:scripts
python scripts/discover_exchange_calendar.py --verify data/snapshots/20261130T103628Z-calendar-2027-recheck
python scripts/verify_project.py
```
