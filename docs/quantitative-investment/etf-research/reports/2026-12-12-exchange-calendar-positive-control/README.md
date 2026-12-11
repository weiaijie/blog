# 2027 年交易日历的同源正对照

北京时间 2026 年 12 月 12 日 00:59，独立 Ubuntu 用同一版日历发现工具同时查询 2026 年和 2027 年。2026 年两所均返回各自的年度通知全文，工具从两份原件复核出相同的七段休市区间。2027 年查询的两份目录响应均为 HTTP 200，各自返回零份符合规则的年度通知。两年使用相同的上交所目录，深交所定向查询只换年份。[上交所 2026 年通知](https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml) · [深交所 2026 年通知](https://www.szse.cn/disclosure/notice/general/t20251222_618087.html)

| 查询 | 上交所 | 深交所 | 工具结论 |
| --- | --- | --- | --- |
| 2026 年对照 | 找到并复核全文 | 找到并复核全文 | 年度通知成对核验通过 |
| 2027 年目标 | 目录未列出年度通知 | 定向结果为空 | 等两所正式原件 |

工作台和 Agent 的日历仍核验至 2026 年 12 月 31 日。若 12 月 11 日在登记后成为第一个合格交易日，年内可排 15 个交易日，另外 15 个日期仍待 2027 年正式日历。正式日历监控上次于 12 月 11 日 21:35 完成，下一次排在 12 月 12 日 08:05。08:15 扩容登记是另一项定时任务，实际回执仍待收齐。[Agent 日历进度](http://10.1.1.120:18766/api/v1/research/etf-expansion/status) · [2026 年对照](calendar-2026/result.json) · [2027 年查询](calendar-2027/result.json)

两份取证目录均保留实际请求与收报时刻、原始响应和摘要。在项目目录用原工具重放即可校核两年结论。

~~~bash
PYTHONPATH=src python -B scripts/discover_exchange_calendar.py --verify reports/2026-12-12-exchange-calendar-positive-control/calendar-2026
PYTHONPATH=src python -B scripts/discover_exchange_calendar.py --verify reports/2026-12-12-exchange-calendar-positive-control/calendar-2027
~~~
