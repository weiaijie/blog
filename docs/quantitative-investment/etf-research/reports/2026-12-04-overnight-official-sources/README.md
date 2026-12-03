# 12 月 3 日独立样本夜间复查

北京时间 12 月 4 日 **00:59:35** 用正式收集器人工复查 12 月 3 日。两只 ETF 的清算总份额和同估值日单位净值已经核对，沪市两融继续缺 12 月 3 日。11 份政策原文与 12 月 3 日 19:40 的候选版本一致，沪市同口径成交额为 **7,292.69 亿元**。[请求与响应对照](verification.json)

| ETF | 12 月 2 日清算份额 | 12 月 3 日清算份额 | 12 月 3 日单位净值（元） | 份额变化按当日净值折算（元） |
| --- | ---: | ---: | ---: | ---: |
| 510300 | 55,624,087,700 | 55,731,187,700 | 4.1366 | +443,029,860 |
| 511010 | 73,986,300 | 73,926,300 | 141.596 | −8,495,760 |

份额折算使用清算份额差乘当日单位净值。510300 管理人接口由 19:40 的未取得响应变为 HTTP 200，511010 的下一交易日 PCF 由 HTTP 404 变为 HTTP 200，且对齐 12 月 3 日估值。上交所当日清算份额也从零行变为可核验。可用时点按本次收到和验证时间登记。[份额净值原件](../../data/snapshots/20261203T165934Z-ec8e25a5-policy-etf-day/requests.json) · [计算结果](../../data/snapshots/20261203T165934Z-ec8e25a5-policy-etf-day/result.json)

两融汇总和当日明细的响应哈希均与 19:40 完全一致。汇总仅含前一交易日，明细为零行，保留缺证状态。11 月 30 日、12 月 1 日和 12 月 2 日的同类缺证均于各自次晨 08:25 定时补采后通过。12 月 3 日仍待 12 月 4 日 08:25 的正式复采，人工证据的 `forwardEligible=false`。[两融原件](../../data/snapshots/20261203T165934Z-ed3ba604-sse-research-day/requests.json) · [此前定时补采记录](../2026-12-03-forward-evidence-catchup/README.md)

```bash
export PYTHONPATH=src:scripts
python scripts/research_day_coverage.py --verify reports/2026-12-04-overnight-official-sources/coverage.json
```
