# 12 月 4 日收盘与 18 户前瞻账本

北京时间 17:10:15.545438，定时采集完成正式发布。新浪、搜狐、上交所对两只 ETF 的未复权开高低收逐项一致。12 月 4 日已在原交易日历、公告及分红规则下续接。 [逐源对账与时点](source-timing.json) · [正式准入](../daily/20261204T171001-25a961c9/admission.json) · [运行回执](../operations/20261204T091000Z-d26dacb8/result.json)

| ETF | 开盘（元） | 最高（元） | 最低（元） | 收盘（元） |
| --- | ---: | ---: | ---: | ---: |
| 510300 | 4.152 | 4.154 | 4.069 | 4.080 |
| 511010 | 141.591 | 141.623 | 141.588 | 141.595 |

18 户各追加一个估值日，逐日账户记录由 378 增至 396 条，当日新增 0 笔模拟成交。月度 50/50 基准费用账户当日盈亏 -594.90 元，期末权益 99574.98 元，累计净收益 -0.42502%，最大收盘回撤 2.25135%，累计成本 89.72 元。 [独立会计核验](extra/forward-and-window.json) · [检查点](../daily/20261204T171001-25a961c9/forward_checkpoint.json) · [当日日报](../daily/20261204T171001-25a961c9/site/index.html)

独立实验使用 11 月 30 日两份正式开盘取证和五个收盘。在 17:10:15.545437 仍只能复算四个收盘，公布时点核验到五个。按固定组合和三档成本复算逐日权益，正式标签以 20:15 的实际封存为准。 [按微秒的账户与窗口复算](extra/forward-and-window.json)

截至 2026-12-04T17:10:28+08:00 共匹配 7 份当日系统日志和封存回执，统一发布验收逐文件核对本次增量 264 项。 [统一发布验收](verification.json) · [日志字段摘录](daily-journal.jsonl) · [首轮失败](../2026-12-04-first-close-attempts/README.md) · [第二轮失败和同源查询](../2026-12-04-second-close-attempts/README.md)

17:00 使用与正式采集相同的搜狐查询进行一次独立观察。日线已经返回两只 ETF 的当日行情。 此回执记录来源状态，正式可用时点沿用定时三源和账户准入。 [17:00 原始响应与判定](../../data/snapshots/2026-12-04-sohu-before-last-timer-170000/comparison.json)

准入报告中的两份公告变化均匹配已封存的全文审核。工作台和 Agent 在同一个微秒边界切换账本和五日输入。 [工作台与 Agent 回读](extra/workbench.json)

```bash
export PYTHONPATH=src:scripts
python scripts/check_session_transition.py --day 2026-12-04 --require-timer
python scripts/audit_forward_ledger.py --as-of 2026-12-04T17:10:15.545438+08:00
```
