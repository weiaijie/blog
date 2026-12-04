# 12 月 4 日独立采集前的官方披露核验

北京时间 18:39 在隔离目录复查 12 月 4 日。上交所当日主板 A 股和科创板同口径成交额为 **9,346.82 亿元**，已取得当日原始响应。融资融券、两只 ETF 的清算份额和单位净值仍有披露缺口。 [市场原件](../../data/snapshots/20261204T103915Z-a7c52e90-sse-research-day/requests.json) · [逐项复算](verification.json)

| 来源 | 18:39 取得的证据 |
| --- | --- |
| 上交所两融汇总 | HTTP 200，只返回 12 月 3 日 |
| 上交所两融逐券明细 | HTTP 200，12 月 4 日总行数为 0 |
| 上交所清算份额 | HTTP 200，12 月 4 日为 0 行。12 月 3 日的正对照为 940 行 |
| 510300 管理人净值 | HTTP 200，估值日仅有 12 月 3 日 |
| 511010 管理人申赎清单 | 12 月 7 日生效、应载 12 月 4 日估值的清单返回 HTTP 404 |
| 两只 ETF 的交易所申赎清单 | HTTP 200，仍为 12 月 3 日估值、12 月 4 日生效 |

两只 ETF 12 月 4 日估算净申购和沪市同日融资买入占比因此留空。 [基金与政策原件](../../data/snapshots/20261204T103914Z-bc50f4df-policy-etf-day/requests.json) · [510300 清单](../../data/snapshots/20261204T103914Z-9816300a-pcf/result.json) · [511010 清单](../../data/snapshots/20261204T103914Z-04a56d02-pcf/result.json)

政府网和证监会的候选原文中，当前发现的 10 份全数匹配既有全文审核。此前审核的一份原文未在本次证监会首页出现，18:41 直取该官方链接返回 HTTP 200，正文 SHA256 与 11 月 27 日审核原件一致。保留首页变化和直接访问回执。 [原文复核](../../data/snapshots/20261204T184128-2088e322-omitted-policy-link/result.json) · [原审核回执](../research-policy-reviews/2026-11-27-capture-092054/receipt.json)

工作台和 Agent 在 18:42 仍显示等待本日第一轮正式采集，预计北京时间 19:40 启动。本次属于人工复查，`forwardEligible=false`。后续按真实收报和正式归档回执登记。 [同源状态](workbench.json)

```bash
export PYTHONPATH=src:scripts
python scripts/collect_sse_research_day.py --verify data/snapshots/20261204T103915Z-a7c52e90-sse-research-day
python scripts/collect_policy_etf_day.py --verify data/snapshots/20261204T103914Z-bc50f4df-policy-etf-day
python scripts/probe_exchange_etf_pcf.py --verify data/snapshots/20261204T103914Z-9816300a-pcf
python scripts/probe_exchange_etf_pcf.py --verify data/snapshots/20261204T103914Z-04a56d02-pcf
```
