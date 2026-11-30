# 11 月 30 日独立研究盘后来源核验

北京时间 18:30 在隔离目录用现有收集器复查 11 月 30 日。上交所 A 股及科创板同范围成交额为 **10,955.33 亿元**。政府网和证监会索引取得 11 份原文，全部匹配此前已审的 URL 和正文哈希，这个时点没有需要重新审核的原文版本。

| 来源 | 18:30 取得的响应 |
| --- | --- |
| 上交所清算份额 | HTTP 200，11 月 30 日返回零行 |
| 510300 管理人净值 | HTTP 200，只有 11 月 27 日 |
| 511010 管理人 PCF | 12 月 1 日清单返回 HTTP 404，11 月 30 日估值的单位净值尚待核验 |
| 沪市两融汇总 | HTTP 200，只有 11 月 27 日 |
| 沪市两融当日明细 | HTTP 200，首批请求返回零行 |

两只 ETF 的同日净值和清算份额、沪市同日两融因此留空。此次为盘后复查，资格字段为 `forwardEligible=false`。19:40 生产采集仍按原时点运行，后续披露按实际请求、收报和归档时刻分别记录。[逐项核验](verification.json) · [市场原始请求](../../data/snapshots/20261130T103020Z-559efac0-sse-research-day/requests.json) · [政策与基金原始请求](../../data/snapshots/20261130T103020Z-7f2fbde5-policy-etf-day/requests.json)

```bash
export PYTHONPATH=src:scripts
python scripts/collect_sse_research_day.py --verify data/snapshots/20261130T103020Z-559efac0-sse-research-day
python scripts/collect_policy_etf_day.py --verify data/snapshots/20261130T103020Z-7f2fbde5-policy-etf-day
```
