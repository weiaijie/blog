# 12 月 9 日第二轮收盘取证

16:40 定时采集及两次重试均被原准入规则阻断。搜狐两只 ETF 的最终响应都是 HTTP 200，最晚日线都是 12 月 8 日。新浪与上交所两只 ETF 的当日开高低收逐项一致。第二轮新增 120 个原始证据文件，均已从隔离候选复验。[逐源响应与回执](verification.json) · [systemd 日志](journal.jsonl)

| 操作结束（北京时间） | 回执 |
| --- | --- |
| 16:40:04.459778 | [定时运行](../operations/20261209T084000Z-158ca7b5/result.json) |
| 16:42:08.416151 | [第一次重试](../operations/20261209T084204Z-9a0aec31/result.json) |
| 16:44:12.453382 | [第二次重试](../operations/20261209T084408Z-889b0ae4/result.json) |

将首轮一并计入，六次行情操作都与实际调用逐一核对，16:16 和 16:46 两次请求触及 systemd 的启动频率限制，均未开始新的行情操作。

16:30 的同源诊断复用 16:10 的两条原请求 URL。510300 首次 HTTP 503，重试后为 200；511010 首次即 200。两份最终响应与 16:10 的对应正文逐字节相同。诊断提供来源时效证据，正式准入仍按定时采集回执判断。[16:30 原件与结果](../../data/snapshots/2026-12-09-sohu-availability-163000/result.json)

截至 16:46，18 户仍为 12 月 8 日的 24 个估值日。第四个五交易日窗口已到期，并已核验前四个收盘。末日日线继续缺正式准入，净收益和最大回撤留空。独立公开批次水位仍为 12 月 8 日 22:20，下一轮正式采集仍为 17:10。

```bash
PYTHONPATH=src:scripts python scripts/audit_daily_source_timing.py \
  --from 2026-12-09 --through 2026-12-09 \
  --as-of 2026-12-09T16:46:18+08:00 --close-deadline 20:15 \
  --service-journal reports/2026-12-09-second-close-attempts/journal.jsonl
```
