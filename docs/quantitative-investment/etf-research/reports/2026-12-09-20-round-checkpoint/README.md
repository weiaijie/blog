# 20 轮阶段验收与暂停清单

本阶段完成数据与时点核对、工作台上线和恢复演练。原 18 户模拟账本截至 12 月 8 日，有 24 次收盘估值、23 个收益区间。独立研究共有 8 个应采交易日，7 日通过，7 份盘前决策，3 份正式五日结果，四组样本外成对结果均为 0。[工作台首页](http://10.1.1.120:18766/workbench/#/) · [独立研究 Agent](http://10.1.1.120:18766/api/v1/research/observation)

用已读回的 Git 提交从干净目录验收，639 项 Python 测试和 6 项前端测试全通过，核对 506 份行情及来源清单。重建的 22 个前端文件与 Git 逐字节一致，线上桌面、手机和 Agent 的数字相同。模型回放从第一天逐步走到第二天，首日结果、K 线渲染和 Agent 参数均通过检查。[验收回执](verification.json)

首轮训练的量价基线、ETF 和两融各有 3 个合格日期，政策与组合各为 0。每组正式门槛为 40 日。12 月 8 日独立资料采集仍待正式补采，2027 年交易日历仍待核验，长期效果继续按冻结协议积累。[首折训练 Agent](http://10.1.1.120:18766/api/v1/research/observation/training-coverage?calendarCapacity=1) · [冻结协议](../../PROTOCOL_OBSERVATION_V1.md)

## 每轮交付

| 轮次 | 本轮验收 | Git 提交 |
| --- | --- | --- |
| 1 | [沪市两融工作簿与正式封存输入](../2026-12-09-margin-workbook-extension/README.md) | `3a6a3fa0` |
| 2 | [首折训练进度接入工作台和 Agent](../2026-12-09-first-fold-training-coverage/README.md) | `904a29d7` |
| 3 | [经济会议标题的离线候选规则](../2026-12-09-policy-agenda-shadow-audit/README.md) | `89c11fe8` |
| 4 | [三次沪市广度原始采集的公开复算包](../2026-12-09-breadth-public-replay/README.md) | `8d752ea5` |
| 5 | [工作台首页前瞻研究清单](../2026-12-09-workbench-research-checklist/README.md) | `6e5e7eff` |
| 6 | [活动目录、Git 发布和第二盘恢复核验](../2026-12-09-live-runtime-verification/README.md) | `e35260b2` |
| 7 | [Ubuntu 定时器、服务及关键源码对照](../2026-12-09-runtime-deployment-audit/README.md) | `fa8b1865` |
| 8 | [月报与跨月五日结果对账](../2026-12-09-monthly-label-reconciliation/README.md) | `6291c6a8` |
| 9 | [18 户成交范围敏感性延伸至 12 月 8 日](../2026-12-09-forward-range-extension/README.md) | `68ad67ad` |
| 10 | [346 条来源数值的版本复核](../2026-12-09-source-versions-extension/README.md) | `142c07f8` |
| 11 | [7 个交易日的开盘与正式日线对账](../2026-12-09-opening-timeline-replay/README.md) | `a74fbd59` |
| 12 | [14 个盘前 ETF 输入的原件及封存时点](../2026-12-09-fund-flow-decision-clock/README.md) | `c68b386b` |
| 13 | [49 项量价基线与官方收盘价核对](../2026-12-09-baseline-price-clock/README.md) | `b1bd0d1e` |
| 14 | [沪市广度与下一交易日行情对齐](../2026-12-09-breadth-next-session/README.md) | `1314ef14` |
| 15 | [首轮训练的已知日历容量及缺口](../2026-12-09-first-fold-known-calendar-capacity/README.md) | `e180f461` |
| 16 | [训练日历容量正式上线](../2026-12-09-training-calendar-workbench/README.md) | `6db88153` |
| 17 | [12 批公开证据的四种失败阻断演练](../2026-12-09-public-evidence-fail-closed/README.md) | `06f26cf1` |
| 18 | [原 18 户最新风险及预警解除检查](../2026-12-09-forward-risk-window/README.md) | `9dc923a5` |
| 19 | [12 月 7–8 日收盘数据及实际定时重试](../2026-12-09-close-source-retries/README.md) | `a3fd0c23` |
| 20 | [干净 Git 版本、上线页面和定时状态的总验收](verification.json) | 本报告提交 |

本阶段以 20 轮为执行上限。Ubuntu 现有定时器独立运行，下一次独立采集排在 12 月 9 日 08:25，盘前封存排在 08:52。统计仍以实际回执为准。
