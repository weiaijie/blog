# 12 月 12 日 08:05 两所交易日历巡检

北京时间 **2026 年 12 月 12 日 08:05:00.572880**，Ubuntu 的原 systemd 定时器触发日历巡检。服务正常退出，退出码 0。上交所于 08:05:00.768227、深交所于 08:05:00.993530 回应 HTTP 200，本轮两个官方目录都未检出 2027 年年度休市安排。两份正文逐字节等于前一晚 21:35 的原件。工作台查询截至 08:08:41 仍只核验到 **2026 年 12 月 31 日**。[本轮原结果](records/result.json) · [原请求](records/requests.json) · [前晚巡检](../2026-12-11-calendar-precheck-evening/README.md)

已复核实际服务调用 `bbb64fee80c84164a377afd22c529b18`。原回执内继承的计时器数值换算为前一日 21:35:00.573455，照原样保存。本轮调用时间由定时器实际触发记录和同一实例日志确认。下次日历巡检排在北京时间 21:35。[运行时间与日志](runtime.json) · [封存回执](receipt.json)

本轮目录内的原件、准备记录和原结果已逐字节保存。Ubuntu 的独立归档复核通过，共 18 份文件。归档清单中的 10 份本次取证文件与随报告原件独立对账，清单及两份官方响应的 SHA-256 与原回执一致。[归档清单](archive-manifest.json) · [取证清单](records/manifest.json)

从项目根运行：

```bash
python -B reports/2026-12-12-calendar-watch-0805/verify.py --check
PYTHONPATH=src:scripts python -B scripts/discover_exchange_calendar.py --verify reports/2026-12-12-calendar-watch-0805/records
```
