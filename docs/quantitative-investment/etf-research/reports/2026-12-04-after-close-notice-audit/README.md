# 12 月 4 日收盘后公告复核

北京时间 15:11 重新取得上交所 510300 和 511010 的完整目录，分别为 261 和 230 条。两份目录与 14:17 取得的原字节一致。重新读取两份最新公告的全部 7 页，核对正文是否涉及分红、份额折算、交易限制或账户记账。[逐项核验](verification.json) · [交易所公告原始请求](../../data/snapshots/20261204T071146094360Z-after-close-notice-audit/requests.json)

| ETF | 最新公告正文 | 模拟账户处理 |
| --- | --- | --- |
| 510300 | 11 月 26 日披露基金获配傲拓科技 1,681 股，金额 30,560.58 元。上交所 PDF 与上午已审核原件同哈希。 | 属于基金内部持仓，无需登记持有人分红或份额变动，模拟交易规则沿用冻结口径。 |
| 511010 | 11 月 2 日起增加华西证券为一级市场申购赎回代理。上交所 511010、589360 和 517090 的同份公告逐字节一致。 | 一级申赎代理的变动无须调整二级市场模拟交易或账本。较早的同 URL 正文版本缺独立哈希。 |

巨潮同一查询返回了 159920 的两条正对照。510300 和 511010 都缺产品身份与公告行，同期的已知正文仍能在上交所找到。国泰基金公告页两次返回 HTTP 302，正文副本继续保留缺证。正式核验使用上交所完整目录与正文。[巨潮取证](../../data/snapshots/20261204T071301151630Z-cninfo-fund-scope-control/result.json) · [基金公司请求](../../data/snapshots/20261204T071436046021Z-issuer-notice-retry/requests.json) · [上交所同份公告对照](../../data/snapshots/20261204T071501958801Z-sse-equivalent-disclosure/result.json)

离线命令分别比较目录与同 URL 正文。正文哈希变化、较早版本缺失和当次正文无效都会保留独立状态。16:00 的行情核验门槛和 16:10 的账户定时采集仍按原安排执行。

```bash
PYTHONPATH=src:scripts python scripts/audit_etf_notice_readback.py --before 20261204T061754545616Z-preclose-etf-notices --after 20261204T071146094360Z-after-close-notice-audit --body-history 20261204T014728Z-8dd7d835-etf-reviewed-notice-readback
```
