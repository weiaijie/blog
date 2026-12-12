# 个人量化投资研究系统

在 ETF 扩围工作台的隔离候选版，点“查指数权重与重叠”可对照基金净值、股票市值和指数权重，或查看港股重叠。页面和 Agent 支持分别查询当时已知、事后核实的材料。生产原址仍按原发布顺序更新。[桌面与手机实拍、使用方法](reports/2026-12-12-index-weight-workbench/README.md)

查看基金买了哪些股票时，可以把同一批证券分别按基金净资产、直接股票市值和指数总权重对照。三只可对齐的 ETF 已列出 30 行证券及差额来源。恒生指数、恒生科技另有 12 月 4、7、11 日的收盘快照。[基金与指数持仓对照](reports/2026-12-12-etf-index-weight-gaps/README.md) · [港股指数调样前后](reports/2026-12-12-hk-index-daily-weights/README.md)

[打开研究工作台](http://10.1.1.120:18766/workbench/#/etf-expansion) · [桌面实拍](reports/2026-12-12-next-cohort-workbench/browser-live-1440.jpg) · [手机实拍](reports/2026-12-12-next-cohort-workbench/browser-live-390.jpg) · [Agent 接口及核验](reports/2026-12-12-next-cohort-workbench/README.md)

最差一期可以先在 GitHub 按候选查看。表中列出每种组合投入 10 万元后期末净盈亏最低的一年、两年，以及基准在同一段时间的收益和回撤。[七个最差持有期](reports/2026-12-12-next-cohort-worst/README.md) · [新按钮桌面预演](reports/2026-12-12-next-worst-workbench/browser-1440.jpg) · [手机预演](reports/2026-12-12-next-worst-workbench/browser-390.jpg)

选「ETF 扩容」可比较不同资产的股债组合；选「股票专题」可看长江电力实际使用的行情、分红和模拟委托。长江电力逐日起步有 229 个一年期，分三批盈利 122 次，一次投入盈利 110 次；可点报告按日期查到每笔模拟买入。[全部起点与最差期](reports/2026-12-12-stock-daily-entry/README.md)加入恒生 ETF 后，还能按同一家银行合并 A 股和 H 股敞口。[股票建仓与银行重复持仓](reports/2026-12-12-etf-equity-research-sources/README.md) · [第二批 ETF 的收益和回撤](reports/2026-12-12-next-cohort-dec11/README.md)

打开「ETF 扩容」，点「看首批候选续接」，能按 1 年、2 年比较中证 500、中证 1000、上证红利及短债组合，回放候选和同期基准。研究报告另列低于本金的日数，以及在同一股债预算下加入长江电力或四大行后的公司敞口。[原工作台](http://10.1.1.120:18766/workbench/#/etf-expansion) · [七组持有期与恢复](reports/2026-12-12-pilot-pairs-workbench/DURATION.md) · [十个个股持仓情景](reports/2026-12-12-research-scope-expansion/STOCK_SLEEVE.md)

在 115 个沪深 300 与国债同跌日里，按日收益率比较，加 10% 黄金有 66 天跌得少、8 天避免当日亏损、41 天跌得更多。若直接比较亏损金额，对应为 60、8、47 天。 [看净值图与逐日证据](reports/2026-12-12-gold-downside/README.md)

新增「股票专题」，以长江电力 600900 为首个可独立复算的 A 股案例。含 K 线、一次及按月分三批模拟、四家水电同业和工农中建财务对照。 [股票研究](reports/2026-12-12-stock-research/README.md)

[当前进度](docs/CURRENT_STATUS.md)可查看原 18 户、独立采集、五日标签和样本外评估。工作台和 Agent 使用同一组归档与检查点。

[工作台首页](http://10.1.1.120:18766/workbench/#/)先显示前瞻账户估值、回测行情和独立研究各自的日期，随后是独立研究时间表及采集、盘前输入、五日标签、样本外检验进度。Agent 链接沿用页面的数据时点。[桌面与手机验收](reports/2026-12-10-workbench-data-status/README.md)

已核对模拟交易、前瞻、风控、回测与运维共 34 项。[功能清单与验收证据](reports/2026-11-27-system-audit/README.md)

11 月 27 日四只 ETF 的行情、成交量与公告已核验，并在跨 UTC 日期登记复验后准入独立回测版。[准入和证据](reports/2026-11-30-nov27-replay/README.md)

11 月 24–26 日的 18 户前瞻账户已逐日重放并恢复，该阶段建立了 11 月 26 日版。[审核、日报与回测准入](reports/2026-11-27-admission/README.md)

11 月 23 日的四只 ETF 已准入独立回测版本，18 个前瞻账户完成第 13 个交易日。[11 月 24 日核验报告](reports/2026-11-24-admission/README.md)

2026-11-23：[11月12日与20日版结果对比](reports/2026-11-23-six-session-change/README.md)覆盖七个模型、四组基准与132个新增到期结果。三次标普开盘停牌对满期结果影响为零，六笔未满期建仓拦单另列。看板入口为 `/workbench/#/changes/nov20`，Agent 使用 v3 对比接口。

研究ETF配置与交易规则，以一至两年观察评估长期年化净收益4%～5%的可行性。仅研究模拟，不接实盘、不使用真实资金，不为达到目标调参。

## 从这里开始

- [新增9个两年窗口归因](reports/2026-11-14-new-window-attribution/README.md)：同起点比较多因子与一次建仓，逐日核对股票、国债、分红及费用。

- [新增9天前后的结果对比](http://10.1.1.120:18766/workbench/#/changes)：旧新赚钱/4%达标次数、最差盈亏及停牌条件影响。
- [当前进度与缺口](docs/CURRENT_STATUS.md)：数据、回测、模型、前瞻与原规划分别说明。
- [ETF 持仓穿透与扩容对照](http://10.1.1.120:18766/workbench/#/etf-expansion)查看 12 只基金的披露、重复敞口、已准入组的同窗回测及 30 日运行进度。
- [新版量化工作台](http://10.1.1.120:18766/workbench/)：总览、行情、模型回测、比较与报告；仅在可访问该Ubuntu内网地址的网络使用，未声明公网部署。
- [工作台操作与验收范围](docs/WORKBENCH_PLAN.md)：保存/恢复方案、逐日回放、最差期解释、Agent同参数请求。
- [自主接续](CONTINUATION.md)、[项目计划](PROJECT_PLAN.md)、[原规划逐项对照](docs/PLAN_ALIGNMENT.md)。
- [长期研究计划与 GitHub 结题复算](docs/LONG_TERM_RESEARCH.md)。
- [数据来源](DATA_SOURCES.md)、[冻结协议](PROTOCOL_V1.md)、[运行与恢复](docs/OPERATIONS_CLOSURE.md)。

Ubuntu 的 18 个前瞻账户已估值至 12 月 11 日，每户 27 次。工作台默认使用独立准入到 12 月 10 日的四 ETF 历史回测版，旧版仍可选。扩容的 12 月 11 日收盘已取证，首日跨日登记仍待核验。[前瞻账户日更](reports/2026-12-11-forward-after-close/README.md) · [12 月 10 日回测准入](reports/2026-12-11-dec10-replay/README.md) · [ETF 扩容与 30 日验收](docs/ETF_EXPANSION_RESEARCH.md)

## 使用方式

在「模型回测」页面设置模型、日期、本金、费用和配比，选择逐日回放或计算完整区间。在回测和比较页面均可通过「研究设置与保存」保存、导入方案或生成 Agent 请求清单。方案默认只保存在当前浏览器，复现链接携带数据版本和方案参数。旧方案恢复为原冻结样本；近期版含公告开盘停牌约束，见[近期数据准入与操作验收](reports/2026-11-13-recent-data/README.md)。

旧 [行情页](http://10.1.1.120:18766/market.html) 和 [完整研究页](http://10.1.1.120:18766/backtest.html) 保留。报告使用其自身归档参数，不能当作新方案运行结果。

## 本地验证

全项目验证在独立 Ubuntu 的 Python 3.12.16 环境中进行。分析依赖和 PDF 证据解析依赖分别锁在 `requirements-lock.txt` 和 `requirements-evidence.txt`，完整性检查、公开证据复算和全量测试均使用两份锁文件。跨主机复制时按[结题复算](docs/LONG_TERM_RESEARCH.md#结题复算)导出原始 Git 字节。

```bash
python -m pip install -r requirements-lock.txt -r requirements-evidence.txt
python verify_snapshot.py
python scripts/verify_project.py
PYTHONPATH=src:scripts python -m unittest discover -s tests -v
python scripts/reproduce.py
```

前端在 `frontend/` 使用 Node 22.12 以上，执行 `npm ci`、`npm test`、`npm run build`。

build_risk_report.py默认使用固定research.json，不会猜测最新前瞻目录；新检查点须显式指定输入。旧清单应在对应提交核验。

历史记录完整保留于 [整理前README](docs/history/20261112-before-workbench-README.md)。项目是重建后持续保存的版本，不声称恢复了最早旧项目。
