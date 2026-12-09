# 12 月 9 日正式采集前的官方披露核对

北京时间 18:37–18:38 在隔离目录用注册的官方接口取证。主板 A 股和科创板成交额为 **6,864.49 亿元**，与 17:57 原始响应逐字节一致。两融当天数据、两只 ETF 的当日清算份额和净值仍缺。前一交易日的份额和净值均可复核。[逐源复算](verification.json) · [上交所市场接口原件](../../data/snapshots/20261209T103736Z-ff6d826f-sse-research-day/requests.json)

| 证据 | 实际返回 |
| --- | --- |
| 上交所两融汇总及逐券明细 | 均 HTTP 200。汇总仅有 12 月 8 日，12 月 9 日逐券明细为零行。 |
| 上交所 12 月 9 日两融下载表 | HTTP 404，错误响应已保存。 |
| 上交所 12 月 9 日清算份额 | HTTP 200，零行。12 月 8 日则有两只 ETF 的已核验份额。 |
| 华泰柏瑞 510300 单位净值 | HTTP 200，净值只截至 12 月 8 日，为 4.0896 元。 |
| 国泰基金 511010 申赎清单 | 12 月 10 日生效、应载 12 月 9 日净值的清单返回 HTTP 404。 |
| 两只 ETF 的上交所申赎清单 | 均 HTTP 200，仍是 12 月 9 日生效和 12 月 8 日估值的清单。两只净值各自与上一估值日一致。 |

[基金原件](../../data/snapshots/20261209T103736Z-95db23a5-policy-etf-day/requests.json) · [510300 两源清单](../../data/snapshots/20261209T103736Z-ca58c3a1-pcf/result.json) · [511010 两源清单](../../data/snapshots/20261209T103736Z-16c7b1df-pcf/result.json) · [两融下载表回执](../../data/snapshots/20261209T103815Z-sse-margin-dec09-pre-evening/requests.json)

基金估算净申购和沪市融资买入占比继续留空。注册发现范围内的 8 份政策正文均与前次已审核版本逐字节一致。18:40 工作台与 Agent 共用接口显示在等 19:40 第一轮正式采集，当日正式归档数为零。本文采用实际收报时间，诊断标记为 `forwardEligible=false`。24 项政策测试和 10 项市场、清单、份额测试通过。[同源接口状态](workbench.json) · [政策审核原时点](../2026-12-09-policy-clock-audit/README.md)

在项目的原 Git 字节上运行，可离线重放五份来源快照。

```bash
PYTHONPATH=src:scripts python reports/2026-12-09-pre-evening-disclosure/reproduce.py
```
