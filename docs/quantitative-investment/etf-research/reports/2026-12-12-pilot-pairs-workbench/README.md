# 首批四只候选的 12 月 11 日窗口与回放

从「ETF 扩容」页首的「看首批候选续接」进入，按候选和持有期限选择「本次新增窗口」或「候选最差窗口」。两条曲线共用起止日，可以查看含分红的收盘净资产、相对前高的回撤以及逐笔模拟委托。短债 511160 尚无完整两年窗口。[工作台](http://10.1.1.120:18766/workbench/#/etf-expansion) · [七个新增窗口及原始数据门槛](../2026-12-12-pilot-dec11-pairs/README.md)

## 同一天到期，沿途经历了什么

两侧均从 10 万元现金开始，按月以股票 50%、国债 50% 为目标。股票侧分别换为中证 500、中证 1000、上证红利，短债组合只替换原五年国债。比较使用人民币未复权行情、官方分红、原费用和执行规则。下表的回撤是从窗口内前高到随后谷底的最大收盘跌幅，恢复指账户收盘权益重新达到该前高。

| 候选组合 | 新增一年盈亏 / 最大回撤 | 新增两年盈亏 / 最大回撤 | 上述回撤到期时的状态 |
| --- | ---: | ---: | --- |
| 中证 500 加五年国债 | −1,318.57 元 / 18.09% | +9,158.91 元 / 17.94% | 两期均未恢复 |
| 中证 1000 加五年国债 | −5,236.19 元 / 19.47% | +2,590.03 元 / 19.46% | 两期均未恢复 |
| 上证红利加五年国债 | +7,786.62 元 / 6.63% | +8,080.96 元 / 6.64% | 两期均于 2026-08-18 恢复，谷底后 35 个交易日 |
| 沪深 300 加短债 | −4,624.35 元 / 11.35% | 尚未到期 | 一年期未恢复 |

七个最新窗口及其同日起点基准共复核 4,860 个收盘账户记录。七个候选最差期及其基准另核 4,858 个。最差期按候选的**到期人民币盈亏**选取，每个期限独立从现金起步。七期的日期、两条净值曲线、所有订单和恢复结果都与旧回放逐字节相同，因此新版直接引用已核实的原件。中证 500 最差两年期仍赚 5,827.69 元，期间也经历了 16.95% 的最大回撤。[回放索引及每份文件的 SHA256](replays/index.json)

最新七期共有 265 条模拟委托，均有模拟成交。最差七期的 248 条委托中有 3 条零成交，均在上证红利两年最差期的 2024-10-08。候选和基准的股票卖单分别由既有 9% 开盘保护拦截，基准侧一笔买入 100 份国债的委托受可用现金约束。逐日与盘口完全独立的停复牌覆盖以及真实订单可成交量仍为未知。[该窗口双方订单及回撤](../2026-12-11-expansion-first-pairs/worst/sse_dividend-2.json)

## Agent 查询与证据时间

想了解持有过程，可以另查低于本金的总天数、最长连续低于前高的天数，以及期末尚未结束的回撤。14 对回放、28 条账户路径已分别按净值逐日复算，附独立计数。[时长对照表](DURATION.md) · [Agent 数据](underwater.json)

- [候选、期限和前后计数](http://10.1.1.120:18766/api/v1/research/etf-expansion/pilot-pairs) 返回各组合盈利次数、净年化达到 4% 次数、最差盈亏、最深回撤和新增到期窗口。
- [中证 500 两年新增窗口](http://10.1.1.120:18766/api/v1/research/etf-expansion/pilot-pair-window?case=csi_500&years=2&kind=latest) 和[同一组合的最差窗口](http://10.1.1.120:18766/api/v1/research/etf-expansion/pilot-pair-window?case=csi_500&years=2&kind=worst) 均返回候选和基准两条逐日曲线、模拟订单、回撤前高和谷底以及恢复时间。

行情截止日为 2026-12-11。次晨输入核查、当日下午研究复算、候选公告正对照完成、GitHub 公开文件读回分别保留实际时间。查询可用 `asOf` 选择证据日期、用带时区的 `observedAt` 复查当时可见的研究内容。早于公开门槛时只返回状态。此范围与原四只 ETF 正式 v9、前瞻账户和 30 日运行统计分别记录。[登记后的实收公告](../2026-12-12-pilot-post-register-notices/README.md)

## 生产验收

北京时间 12 月 12 日 16:20:14 完成公开研究原件读回，16:31:35 完成原 Ubuntu 网址的上线验收，16:32:04 完成桌面与手机复核。91 份运行文件均从公开提交逐件读回，归档程序实际列出全部 91 件。23 项候选接口检查、36 个静态访问路径以及原 v9、模拟账户、股票等 15 项保护检查均通过。15 个定时器的排程复核一致，17:45 双盘实收另按原任务核验。[生产验收](deployment.json) · [GitHub 文件读回](deployment-github-readback.json)

首次切换时，旧 v9 接口冷启动超过验收客户端的 45 秒，回退脚本跨文件系统移动内容寻址资产时失败。恢复原入口并逐项核验旧版后，改用同盘恢复、串行冷启动核验，在同一公开代码版本上再次验收。首次失败、原版恢复和成功记录分别保存。[首次失败和恢复](deployment-first-attempt.json) · [发布前实际状态](deployment-preflight.json)

桌面 1440 像素及手机 390、320 像素实测均能选择候选、查看双线回撤与模拟订单。桌面与手机截图展示同一个中证 500 两年到期窗口。[桌面实拍](browser-live-1440.jpg) · [手机实拍](browser-live-390.jpg) · [浏览器与时间门槛验收](browser-live.json)

## 复算

12 月 12 日 16:36，从公开 Git 原提交恢复 512100 和 511160 的两批搜狐补采，包含两份清单和全部成功、失败响应等 30 个文件。原请求时间仍为 12 月 11 日，恢复时刻另记。Ubuntu 归档程序的实际库存已含全部 30 件。16:44 核对时，原双盘任务排在 17:45，该次实收尚待核验。[两批原件、失败、恢复与复算时刻](supplemental-recovery.json)

线上服务目录第一次直接运行两条复算命令均因缺离线研究工具而退出。随后在独立 Ubuntu 副本核对固定公开提交的 4,075 个 Git 对象，将刚恢复的 30 件从运行盘逐件独立复制，并核对五份运行标记与回执。16:43，两条命令均退出成功，候选汇总和 14 份同窗回放逐字节复现。运行盘保留历史失败、研究发布和模拟账户各自的时间。

从完整 Git 检出复算时，使用项目时点的 Python 3.12 锁定依赖。在独立副本中，按下表将已发布原件复制到程序读取的位置。表中后三行的源和目标均位于 `reports/2026-12-12-etf-v9-scheduled-release/`。本次逐份从固定 [GitHub 提交](https://github.com/weiaijie/blog/commit/9dac1ff3b8af49fff477f07718fa1053c8e88e3a) 读回，五份 SHA256 均与回执中的 `fixedProductionV9Artifacts` 相同。已有同名文件时先核摘要，避免替换其他版本的活动指针。

| 已封存的原件 | 独立副本的读取位置 |
| --- | --- |
| [approved-marker.json](../2026-12-12-etf-v9-scheduled-release/approved-marker.json) | 项目根目录下 `config/etf_backtest_v9.json` |
| [publication-admission.json](../2026-12-12-etf-v9-scheduled-release/publication-admission.json) | 原文件同目录下 `production-admission.json` |
| [runtime-options-readback/manifest.json](../2026-12-12-etf-v9-scheduled-release/runtime-options-readback/manifest.json) | `production-readback/manifest.json` |
| [runtime-options-readback/receipt.json](../2026-12-12-etf-v9-scheduled-release/runtime-options-readback/receipt.json) | `production-readback/receipt.json` |
| [runtime-options-readback/response.body](../2026-12-12-etf-v9-scheduled-release/runtime-options-readback/response.body) | `production-readback/response.body` |

~~~bash
python -B reports/2026-12-12-pilot-dec11-pairs/reproduce.py
python -B reports/2026-12-12-pilot-pairs-workbench/reproduce_windows.py --check
~~~
