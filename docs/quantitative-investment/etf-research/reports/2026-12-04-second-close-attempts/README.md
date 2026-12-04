# 12 月 4 日第二轮收盘核验与搜狐查询对照

北京时间 16:40 启动第二轮收盘采集，随后两次自动重试。两个来源均已返回当天行情，搜狐两只 ETF 仍缺当天日线，三次运行均阻断。 新浪和上交所对两只 ETF 的开高低收逐项一致，实际返回明细按运行列示。 [来源及服务复算](source-timing.json)

| 完成时刻（北京时间） | 结果 | 原始回执 |
| --- | --- | --- |
| 16:40:04.402999 | 搜狐缺当日行情 | [定时原始回执](../operations/20261204T084000Z-62c8d44c/result.json) |
| 16:42:08.455163 | 搜狐缺当日行情 | [定时原始回执](../operations/20261204T084204Z-a1d23947/result.json) |
| 16:44:12.357500 | 搜狐缺当日行情 | [定时原始回执](../operations/20261204T084408Z-ce268dd4/result.json) |

截至 2026-12-04T16:46:35+08:00，当天共有 6 次实际采集，6 次阻断。系统日志引用已逐次对上封存回执。统一发布验收覆盖本次新增 120 个文件。 [系统日志摘录](daily-journal.jsonl) · [准备回执](preparation.json) · [验收结果](verification.json)

## 更换日期范围的同源诊断

16:21 和 16:32 分别用正式的 2026 年起始日、现有采集器的 2024 年备用起始日及当日单日查询，取两只 ETF 的同一搜狐日线接口。两次合计 12 份最终响应均没提供 12 月 4 日行。备用查询为两只 ETF 各返回 707 行，末日仍是 12 月 3 日。与 16:10 正式查询重合的 222 个交易日，两只 ETF 每个开高低收均一致。单日请求返回 HTTP 200，但没有可解析日线。511010 的标准查询在两次独立诊断中均返回 503，正式采集中的 200 缺行另外按原时间记录。

- [16:21 查询回执](../../data/snapshots/2026-12-04-sohu-query-window-162129/query-comparison.json)
- [16:32 查询回执](../../data/snapshots/2026-12-04-sohu-query-window-163200/query-comparison.json)

两轮查询只定位迟到或响应错误，同源的不同日期范围仍属于同一个来源。 [同源原件复核](sohu-verification.json)

18 户仍记账到 12 月 3 日。首个五日窗口的四个已核收盘可复算权益，第五日待正式收盘准入，净收益和最大回撤继续留空。下一次定时采集为 17:10。 [独立权益复算](label-accounting.json)

在 ETF 项目目录用原工具复算本次收盘和两次诊断。

```bash
export PYTHONPATH=src:scripts
python scripts/audit_daily_source_timing.py --from 2026-12-04 --through 2026-12-04 --as-of 2026-12-04T16:46:35+08:00 --close-deadline 16:45 --service-journal reports/2026-12-04-second-close-attempts/daily-journal.jsonl
python reports/2026-12-04-second-close-attempts/verify-sohu.py data/snapshots
```
