# ETF 扩容启动与隔离试跑

本轮验收目标是连续 30 个真实交易日运行。候选池设为 12 只，包含原四只与八只新增。该轮的 12 月 10 日补证和取证试跑保留为历史工程证据，30 日计数仍等待新版流程的首对真实定时回执。[目标、时间和准入](../../docs/ETF_EXPANSION_RESEARCH.md) · [候选池](../../config/etf_expansion.json)

- 12 月 10 日的原四只 ETF 通过原行情、成交量与事件门槛。新增历史版本 v8 中，标普 ETF 停牌拦下拟买的 19,600 份，国债仍独立模拟成交 300 份。原 18 户仍按独立账户流程发布。[准入、原件和隔离验收](../2026-12-11-dec10-replay/README.md)
- 12 只基金同期实际披露共复算 113 行。标普500与纳斯达克100样例核到 9 家重复，恒生指数与恒生科技样例核到 3 家。组合逐 ETF 贡献、前十大披露比例和同一期国债结果均可复算。[持仓试点](../2026-12-11-etf-holdings-pilot/README.md)
- 指数证据优先按 2026 年 9 月 30 日核验。纳斯达克100十个证券的指数权重合计 46.86%，同组证券在基金 513100 中为 42.31%，两者使用各自分母。其余七个股票指数当日逐项权重仍未知。[指数对照与缺口](../2026-12-11-etf-index-coverage/README.md)
- 12 只基金做了两轮真实收盘查询及一轮跨 UTC 登记。从两个试跑中，5 只新增候选各至少有一轮三源 OHLC 对齐。搜狐的 503、重试未取到及行情证据不足继续保留。本试跑没有核签新增候选的全期历史价格、分红及交易门槛。[第一轮收盘](../../data/snapshots/etf-expansion-2026-12-10-close-20261211T071351Z-56075539/result.json) · [第二轮收盘](../../data/snapshots/etf-expansion-2026-12-10-close-20261211T071426Z-f12085ca/result.json) · [登记](../../data/snapshots/etf-expansion-2026-12-10-register-20261211T071354Z-a6f72a52/result.json)

扩容服务已在独立 Ubuntu 启用。按北京时间工作日 17:30 取当日收盘，次日 08:15 取跨 UTC 登记，国内已验证交易日历决定跳过日期。启用后读取到 12 月 11 日 17:30 为首个排程，原 14 个定时器均保持原启用状态。两段记录使用独立证据目录，不改前瞻指针。正式回测由另一条准入流程核签。人工试跑、缺证或失败不代替定时回执。[排程读回](timer-install.json) · [隔离试跑计数](pilot-status.json)

发布后的短时 systemd 日历探针暴露时间戳格式错误。修正后以同一生产函数验证实际服务调用、计时器时钟和目标日期，结论通过。实际定时取证仍等待原 17:30 排程。[修复前后源码哈希](clock-fix.json) · [真实触发复测](fixed-clock-probe.json)

12 月 10 日四 ETF 的 v8 回测已在 Ubuntu 原网址启用。实际浏览器验收 1440、390 和 320 像素，核对 v7 回切、K 线、真实模拟拦单和 Agent 回包。前瞻账户仍独立估值到 12 月 10 日。[线上切换](deployment.json) · [接口](live-api-checks.json) · [浏览器](browser-checks.json) · [桌面](desktop.png) · [手机](mobile.png)

隔离全量 Python 测试 742 项通过，前端 15 项通过。时钟修正后，扩容采集的 5 项定向测试及线上 systemd 真实触发探针均通过。

```bash
export PYTHONPATH=src:scripts
python scripts/etf_expansion_status.py
python -m unittest discover -s tests -p test_etf_expansion_capture.py -v
```
