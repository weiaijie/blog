# 12 月 9 日四只 ETF 历史回测版

11 月 30 日、12 月 1–4 日和 12 月 7–9 日共 8 个交易日进入 `verified-2026-12-09`。新版工作台的「模型回测」与「组合比较」默认使用此版。仍可在行情版本菜单选择截至 11 月 27 日的原版，已保存方案继续用各自的数据版本。[模型回测](http://10.1.1.120:18766/workbench/#/research) · [原报告](../2026-11-30-nov27-replay/README.md)

## 证据与范围

- 四只 ETF 各 8 根未复权日 K，128 个 OHLC 字段在交易所行情、新浪和搜狐三源逐项一致。交易所行情与新浪的 32 个日成交量相等，成交额除以成交量都落在同日价格区间。每个来源与 11 月 27 日版都核对重叠行情。交易日来自独立交易所日历，境内两只 ETF 还逐日核对了原日更的三源价格和 18 户封存回执。[准入、原件地址与哈希](admission.json)
- 513500 的 16 条目录记录对应 15 份唯一 PDF，逐份读完正文。12 条溢价风险提示及 4 条停复牌公告均完成审核。跨 UTC 日期采集的上交所全市场登记有 209 条，包含这段期间 4 次 513500 开盘停牌，专项查询逐条相符。11 月 30 日、12 月 1 日、4 日、9 日均至 10:30 复牌，原执行规则会拦住对应的开盘订单。[完整公告与登记原件](../../data/snapshots/20261210T164222Z-backtest-through1209/requests.json)
- 境内两只 ETF 的公告索引与原日更完成核对。四只 ETF 已核验范围内未发现新增分红或份额折算。恒生 ETF 的巨潮目录为空，扩大区间的正对照核到 2 条已知记录。深市独立完整的停复牌历史、旧除息参考价缺口和实际成交能力保留未知。深交所临时公告入口的访问回执也已保存。[公告完整日期查询](../../data/snapshots/20261210T165037Z-catalog-complete1209/requests.json)
- 保留搜狐的 5 个 HTTP 503 响应。511010 原范围复采成功，159920 用同一接口的全年范围复采成功，包含原日期锚点。采用的 159920 响应继续核对交叠行情及 8 个新增日的全字段。[国债复采](../../data/snapshots/20261210T164410Z-notices-and-source-retry1209/requests.json) · [恒生复采](../../data/snapshots/20261210T164738Z-sohu-159920-retries/requests.json)
- 本批次登记查询的 UTC 日期为 12 月 10 日，截止日期为 12 月 9 日。12 月 10 日已有境内前瞻账本，四 ETF 历史回测需等待次个 UTC 日期的登记并完成对应核验。前瞻账户由原定时任务独立发布。

## 回测与验收

保持原模型规则、本金 10 万元和基准费用，重算默认投资方式与技术因子对照。保留原版低换手研究的截止日期和归因细节。[投资方式](default-methods.json) · [技术因子](default-technical.json) · [原低换手研究](../2026-12-10-low-turnover/README.md)

与 11 月 27 日版相比，七个模型各新增 8 个一年窗口和 8 个两年窗口，总数为 1,633 和 1,390。一年新增窗口仅三因子＋ADX 的 8 个盈利，均未达年化 4%。两年新增窗口中，120 日趋势有 1 个、原三因子有 6 个达到年化 4%，其他模型为零。两个期限的最差盈亏均保持原值。

Agent 可查询同版的[准入证据](http://10.1.1.120:18766/api/v7/backtest/evidence)、[行情](http://10.1.1.120:18766/api/v7/market-data)和[模型参数](http://10.1.1.120:18766/api/v7/backtest/options)。发布后检查了四次停牌的独立开盘单、原版可切换、K 线、逐日回放和 Agent 返回的一致性。[上线回执](deployment.json) · [接口验收](api-checks.json) · [桌面与手机验收](browser-checks.json) · [桌面](desktop.png) · [手机](mobile.png)

730 项 Python 测试、15 项前端测试和 29 个构建文件的字节对照通过。12 月 11 日 01:00 巡检因健康锁被占用退出。原归档服务完成后，01:01 通过原服务重新巡检，问题列表为空。14 个原定时器仍在排程。[验证记录](verification.json) · [巡检失败与恢复](post-release-operations.json)

在 Ubuntu 的 Python 3.12 锁定依赖环境复算，输出到新的目录。

```bash
export PYTHONPATH=src:scripts
python scripts/build_recent_results.py --profile verified-2026-12-09 --output ./dec09-reproduced
python -m unittest discover -s tests -p test_dec09_profile.py -v
python scripts/check_trading_workbench.py --base http://10.1.1.120:18766
```
