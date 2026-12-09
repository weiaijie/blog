# 12 月 9 日沪市收盘广度复核

Ubuntu 的 18:10 原定任务于北京时间 **18:10:08.021078** 完成镜像核验。正式档案 `bb66eb6be34061864e35a1c5b4290709a44df62d5c3bff9f0323a1b8c658ca77` 的 68 份文件已从第二盘隔离恢复。正式行情截面为 **16:29:00**，股票范围及涨跌交叉表均与独立预查一致。[定时日志摘录](timer-receipt.json) · [恢复与复算](verification.json)

18:35 原定任务以独立的 systemd 调用复用同一快照，最近复核时间为 **18:35:00.908413**。首次可用仍为 **18:10:08.021078**，当天计一个正式样本。复核时点前一微秒和当时的工作台与 Agent 同源读回均与归档一致。[两轮日志](recheck-journal.jsonl) · [前后一微秒读回](recheck-verification.json)

工作台与 Agent 的同源接口在镜像核验前一微秒返回等待回执，在核验时显示 **2,316** 只可比股票、**508** 只上涨。公开回执保留请求路径、查询值、响应哈希与状态。12 月 9 日正式逐股原件已制成公开证据包，12 月 8 日复用已发布的人工参考包。断网恢复两日共 136 份文件，复算与正式回执一致。[同源接口读回](agent-readback.json) · [12 月 9 日正式证据包](breadth-evidence.zip) · [离线复算](public-verification.json)

北京时间 17:51 的独立预查按上交所收盘报文复算，沪市主板 A 股和科创板合计 2,316 只可比股票，上涨 **508** 只、下跌 **1,772** 只、平盘 **36** 只。上涨占比为 **21.9344%**。Pandas 从原始报价和日期适用的股票名录独立重建入选范围，逐板块核对名单和方向计数。[独立预查](preflight.json) · [双盘核验](preflight-archive.json)

两天共同样本为 2,315 只。12 月 8 日上涨的 2,127 只中，12 月 9 日有 1,659 只转为下跌。两日名单仅新增一只可比股票，为 12 月 8 日全天停牌的 603778。12 月 9 日收盘报文显示该证券恢复成交，成交量为 758,100 股。[停复牌公告](https://static.cninfo.com.cn/finalpage/2026-12-08/1225712843.PDF)

17:57 使用预登记的成交额接口取得主板 A 股和科创板统计合计 **6,864.49 亿元**。逐股闭市快照的金额字段合计 **6,858.38691246 亿元**。逐股求和纳入两个板块报文中的全部证券，包括在广度分母中排除的存托凭证。[成交额原件](../../data/snapshots/20261209T095715Z-breadth-turnover-crosscheck/requests.json)

| 板块 | 统计接口（元） | 闭市报文逐股合计（元） | 差额（元） |
| --- | ---: | ---: | ---: |
| 主板 A 股 | 448,459,000,000 | 448,052,103,171 | 406,896,829 |
| 科创板 | 237,990,000,000 | 237,786,588,075 | 203,411,925 |
| 合计 | 686,449,000,000 | 685,838,691,246 | 610,308,754 |

18:09:20 通过 Ubuntu 收齐上交所当日大宗成交明细，共两页 46 笔。主板 A 股 21 笔、103,174,100 元，科创板 20 笔、103,312,000 元，其余 5 笔为基金。此前 Windows 上四次请求均因证书吊销检查失败，实际回执已保存。[上交所披露](https://www.sse.com.cn/disclosure/diclosure/block/deal/dzjyxx/) · [两页原件](../../data/snapshots/20261209T100920Z-sse-block-trades-crosscheck/requests.json) · [Windows 首轮](../../data/snapshots/20261209T100729Z-sse-block-trades-crosscheck/requests.json) · [Windows 第二轮](../../data/snapshots/20261209T100805Z-sse-block-trades-crosscheck/requests.json)

只计大宗成交后，条件差额仍有 **403,822,654 元**。18:12:51 至 18:12:53 补收同一 16:29:00 截面两板的盘后固定价格字段，覆盖 10 页共 2,319 条报价。每条记录的盘后金额均等于收盘价乘以盘后成交量，按板块求和的普通金额也与 18:10 正式档案各自一致。补收保留实际时点。[大宗复算](block-trades.json) · [盘后原件](../../data/snapshots/20261209T101251Z-sse-closing-amounts-crosscheck/requests.json) · [上交所交易规则](https://www.sse.com.cn/lawandrules/sselawsrules2025/stocks/exchange/c/c_20260424_10816482.shtml)

| 板块 | 大宗成交（元） | 盘后固定价格成交（元） | 逐股金额加两类成交（元） | 统计减合计（元） |
| --- | ---: | ---: | ---: | ---: |
| 主板 A 股 | 103,174,100 | 303,241,693.42 | 448,458,518,964.42 | 481,035.58 |
| 科创板 | 103,312,000 | 100,257,694.26 | 237,990,157,769.26 | −157,769.26 |

按统计接口的板块发布精度换算成亿元并保留两位小数，两板分别复算为 **4,484.59 亿元**与 **2,379.90 亿元**，与统计原件逐项一致。舍入前合计差额为 **323,266.32 元**，两个板块各自在发布精度内。这是 12 月 9 日两板的数值对账。接口金额字段的书面定义仍待取得，生产量价基线继续使用正式归档的统计接口值。[逐板对账结果](turnover-reconciled.json)

17:51 预查的 68 份原件已恢复验证，提前一微秒的复算请求被拒绝。13 项广度、停牌与回执测试通过。预查属于独立诊断，正式取证按 18:10 回执登记。次日对照待下一交易日行情准入。

在项目的原 Git 字节上运行以下命令，可从公开原件离线复算正式收盘及两日差异。

```bash
PYTHONPATH=src:scripts python reports/2026-12-09-breadth-closing-reconciliation/reproduce_public.py
```

在有正式运行回执和双盘归档权限的 Ubuntu 环境复验两轮定时。加上 `--api-base` 可同时核对工作台和 Agent 的同源接口。

```bash
PYTHONPATH=src:scripts python scripts/audit_sse_breadth_recheck.py \
  --day 2026-12-09 --as-of '2026-12-09T18:35:11.398187+08:00' \
  --journal reports/2026-12-09-breadth-closing-reconciliation/recheck-journal.jsonl
```

用有正式回执和双盘归档权限的 Ubuntu 环境在项目目录复算。

```bash
PYTHONPATH=src:scripts python reports/2026-12-09-breadth-closing-reconciliation/reproduce.py \
  --as-of '2026-12-09T18:10:13+08:00' \
  --turnover-snapshot data/snapshots/20261209T095715Z-breadth-turnover-crosscheck
```

大宗对账可使用仓库内的统计原件和已验证的沪市广度结果直接复算。

```bash
PYTHONPATH=src python reports/2026-12-09-breadth-closing-reconciliation/reproduce_block_trades.py \
  --block-snapshot data/snapshots/20261209T100920Z-sse-block-trades-crosscheck \
  --breadth-result reports/2026-12-09-breadth-closing-reconciliation/verification.json
```

逐股盘后对账使用仓库内的十页留存报价、广度结果和大宗对账结果。

```bash
PYTHONPATH=src python reports/2026-12-09-breadth-closing-reconciliation/reproduce_quote_amounts.py \
  --quote-snapshot data/snapshots/20261209T101251Z-sse-closing-amounts-crosscheck \
  --breadth-result reports/2026-12-09-breadth-closing-reconciliation/verification.json \
  --block-result reports/2026-12-09-breadth-closing-reconciliation/block-trades.json
```
