# GitHub 原件恢复与工作台验收

北京时间 2026 年 12 月 12 日 01:38，独立 Ubuntu 从 GitHub 的 `redesign-pc` 恢复了提交 `2cc380bf`。以上次验收的 `84b9a6f5` 为基础应用 170 个增量文件，然后对照 GitHub 公共项目树逐个校验其余 30,907 个文件。合计核验 31,077 个 Git 文件、1,925,848,885 字节。项目校验另通过 606 份源清单、9,875 个源文件和 23,182 个不可变条目，归档清单含 30,413 路径。 [GitHub 提交](https://github.com/weiaijie/blog/commit/2cc380bf4577a6885f1b6e3e9364cc7b0f538b96) · [机器回执](verification.json)

## 恢复后的研究进度

| 项目 | 在隔离工作台和 Agent 核到的状态 |
| --- | --- |
| 原 18 户前瞻账户 | 截至 12 月 11 日，每户 27 次估值，检查点摘要与公开读回一致 |
| 独立前瞻观察 | 15 批、3,000 个公开文件。读回时点前一微秒可查 13 批，时点到达可查 15 批 |
| 五交易日标签 | 12 月 7 日的标签在北京时间 12 月 11 日 20:15:04.813186 就绪。12 月 11 日盘前决策与两份开盘记录可复算，模型仍在积累训练样本 |
| ETF 扩容定时观察 | 首次定时收盘有 7/12 只价格三源一致，跨批补证以后有 12/12 只。按北京时间 12 月 12 日 00:06 的截止，定时配对 0 日、五日复盘 0 份，登记排在 08:15 |
| 历史回测 | v8 截至 12 月 10 日。隔离回放逐笔核对标普 ETF 申请买 19,600 份因开盘停牌成交 0 份，国债 ETF 成交 300 份。12 月 11 日请求返回 HTTP 400，v9 入口返回 HTTP 404 |

新版收盘核验脚本用旧版 12 月 11 日 17:30 归档的全部 79 个文件复算得到 72 次请求，其中 24 次为同源备用窗口。价格、成交量和公告目录分别覆盖 7/12、12/12、12/12。收盘采集专项 12 项测试通过。2026 年两所年度公告复算出一致的七段休市区间，2027 年查询均未列出年度公告，正式日历仍待两所原件。 [当日定时回执](../../data/snapshots/etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603/result.json) · [备用窗口上线记录](../2026-12-12-expansion-close-fallback/README.md) · [交易日历取证](../2026-12-12-exchange-calendar-positive-control/README.md)

## 持仓与时点

隔离工作台通过 30 个构建资源和 34 个静态 HTTP 响应的逐字节校验。港股、境内和美股的中报持仓均用官方 PDF 复算，并逐个检查四种接口查询。核验前一微秒以及查询早一日都只返回元数据，到达核验时刻和默认查询则返回完整明细。三个中报结果均列入归档清单。

| 中报样本 | 组合穿透核对结果 |
| --- | --- |
| 港股 | 两只基金 124 行直持，重合 19 只。重合证券已披露贡献合计占组合净值 28.30190% |
| 境内 | 核复四份官方中报。组合示例中指数投资仓无重合，纳入积极投资后有 32 只重合证券 |
| 美股 | 两只基金 602 行直持，重合 88 只。重合证券已披露贡献合计占组合净值 34.83243% |

完整持仓、组合配比及分母见各源报告。另通过纳指成交额与大宗交易口径、长债指数披露精度与官方来源四份补证的离线复算。 [港股持仓](../2026-12-12-hk-h1-full-direct-equity/README.md) · [境内持仓](../2026-12-12-cn-h1-full-direct-equity/README.md) · [美股持仓](../2026-12-12-us-h1-full-direct-equity/README.md)

## 一个生产差异

对照此前上线的 8 个固定查询，恢复端有 7 个响应与生产逐字节一致。按同一截止查询前瞻里程碑，Git 恢复端返回 `githubReadback.clockSource = "ssh_ntp"`，生产缺这个字段。逐字段比较确认其余 JSON 值完全一致。Git 恢复端的时钟字段来自已归档的读回原件。 [机器对账回执](verification.json)

完整模块比对还发现，Git 版读回模块会校验收据里的时钟凭证，支持按运行与就绪时点筛选。登记命令可选用经 NTP 同步的主机取时，并提供只读重验模式。发布整个模块会同时改变读回校验和登记，涉及历史收据兼容性及新收据写入。此次结论来自生产只读检查和隔离复算。 [Git 中的读回模块](https://github.com/weiaijie/blog/blob/2cc380bf4577a6885f1b6e3e9364cc7b0f538b96/docs/quantitative-investment/etf-research/scripts/forward_public_readback.py)

## 复算入口

使用 Git 中的原始文件，在 ETF 项目根目录和 Python 3.12 锁定环境中执行。

```bash
python -B scripts/verify_project.py
python -B scripts/verify_etf_expansion_close.py --bundle data/snapshots/etf-expansion-2026-12-11-close-20261211T093000Z-7a1d7603 --require-scheduled
PYTHONPATH=src python -B scripts/discover_exchange_calendar.py --verify reports/2026-12-12-exchange-calendar-positive-control/calendar-2026
PYTHONPATH=src python -B scripts/discover_exchange_calendar.py --verify reports/2026-12-12-exchange-calendar-positive-control/calendar-2027
PYTHONPATH=src python -B reports/2026-12-12-hk-h1-full-direct-equity/reproduce.py --check
PYTHONPATH=src python -B reports/2026-12-12-cn-h1-full-direct-equity/reproduce.py --check
PYTHONPATH=src python -B reports/2026-12-12-us-h1-full-direct-equity/reproduce.py --check
```
