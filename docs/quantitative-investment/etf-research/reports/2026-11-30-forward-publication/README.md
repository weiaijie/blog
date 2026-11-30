# 11 月 30 日前瞻账户核验与发布

Ubuntu 在北京时间 17:10:12.898303 完成定时发布。前两轮因搜狐缺少 11 月 30 日行情被阻断。17:10 运行的新浪、搜狐、上交所对两只 ETF 的当日开盘、最高、最低、收盘逐项一致。两份新增 510300 公告匹配已审全文和审核记录，定时器没有据此新增分红或折算事件。[此前六次失败](../2026-11-30-forward-failure-publication/README.md) · [行情准入](../daily/20261130T171000-4eb67938/admission.json) · [上交所交叉复核](../daily/20261130T171000-4eb67938/official_close.json)

| ETF | 收盘价（元） |
| --- | ---: |
| 510300 沪深300 | 4.183 |
| 511010 国债 | 141.470 |

从 11 月 27 日的检查点独立重放，18 户各追加 1 个估值日，总日记录从 306 条增至 324 条，当日模拟成交 0 笔。逐户按份额、当日收盘、现金和应收复核权益。月度 50/50 基准费用账户当日净增 300.60 元，期末权益 100,775.88 元，前瞻累计净收益 +0.77588%，最大收盘回撤 2.25135%，累计交易成本 84.42 元。现有 18 个估值日、17 个收益区间，年化留空。[逐户复算与可得时间](publication-replay.json) · [检查点](../daily/20261130T171000-4eb67938/forward_checkpoint.json) · [当日日报](../daily/20261130T171000-4eb67938/site/index.html)

公布完成前 1 微秒，独立查询无法使用这批行情。完成时点可恢复行情、上交所证据、日报和操作回执四个清单。运行回执中的环境变量触发时间陈旧，实际定时启动由 systemd 管理器 17:10:00.019433 的定时器时刻、服务调用身份和同身份日志重新核验。原始回执保留。[原始运行回执](../operations/20261130T091000Z-88dd15c5/result.json) · [定时器交叉复核](timer-verification.json) · [逐文件证据清单](preparation.json)

工作台与 Agent 同源回看已在 1440 像素桌面、390 像素手机复核。北京时间 17:10:12 返回 11 月 27 日的 17 个估值日，17:10:13 返回 11 月 30 日的 18 个估值日。

```bash
export PYTHONPATH=src:scripts
python scripts/check_session_transition.py --day 2026-11-30 --require-timer
python scripts/forward_milestones.py --checkpoint reports/daily/20261130T171000-4eb67938/forward_checkpoint.json --observed-at 2026-11-30T17:10:12.898303+08:00
python scripts/verify_project.py
```
