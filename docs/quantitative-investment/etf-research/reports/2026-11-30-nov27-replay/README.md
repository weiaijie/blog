# 11 月 27 日四只 ETF 回测准入

11 月 27 日的 18 户模拟账户由 Ubuntu 定时任务于北京时间 17:03 发布。以 11 月 26 日检查点重放后，每户增加一个估值日，新增模拟成交 0 笔。[已发布回执、三源境内行情和逐户对账](../2026-11-27-forward-publication/README.md)

## 收盘证据

先使用 11 月 27 日 17:18 保存的未复权日线。新浪、搜狐和交易所行情三源的四只 ETF 的 16 个 OHLC 字段逐项一致。交易所行情与新浪的成交量一致，成交额除以成交量落在当日价格区间内。11 月 30 日北京时间 10:56 复采绑定相同截止日，复核行情和公告，并取得跨 UTC 日期的正式停复牌查询。该复采实际发生于 11 月 30 日。

| ETF | 收盘价（元） | 成交量（份） |
| --- | ---: | ---: |
| 510300 沪深300 | 4.162 | 3,028,034,519 |
| 511010 国债 | 141.301 | 18,324,260 |
| 513500 标普500 | 2.543 | 131,203,942 |
| 159920 恒生指数 | 1.325 | 290,791,000 |

[当日请求与哈希](../../data/snapshots/20261127T171800-close1127/requests.json) · [跨日复查与哈希](../../data/snapshots/20261130T105657-close1127/requests.json) · [回测准入结果](admission.json)

## 公告与登记

- 513500 两条目录记录对应同一份 PDF。完整正文提示二级市场溢价风险，并说明可能申请临停，实际安排以届时公告为准。正文未宣布 11 月 27 日临停、分红或份额折算。11 月 26 日因感恩节暂停的一级赎回按已审公告于 27 日恢复。[交易所公告一](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-11-27/513500_20261127_UODE.pdf) · [交易所公告二](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-11-27/513500_20261127_9FA5.pdf) · [原赎回公告](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-11-25/513500_20261125_BRCY.pdf)
- 上交所全市场登记返回 151 条，513500 专项登记返回 10 条，逐条与全市场结果一致。11 月 27 日范围内无新增 513500 停复牌登记。原 11 月 27 日 16:01、16:17、16:48、17:18 的收盘请求均封存，保留未跨 UTC 日期的原始证据。[同日登记请求](../../data/snapshots/20261127T171800-close1127/requests.json) · [跨日登记请求](../../data/snapshots/20261130T105657-close1127/requests.json)
- 159920 巨潮当日目录无记录，扩大区间正对照返回并匹配两份旧公告。独立完整的深市停复牌历史、公告精确首次发布时间、实际可成交数量与价格仍未知。分红与折算表未发现新增，旧除息参考价缺口保留。[当日目录和请求](../../data/snapshots/20261127T171800-close1127/requests.json) · [正对照](../../data/snapshots/20261127T171800-control1127/request.json)

## 固定方案结果

默认本金 10 万元，原基准费用与各模型入场规则。相较 11 月 26 日版，七个境内模型各新增 1 个一年窗口和 1 个两年窗口，总数为 1,625 和 1,382。新增一年窗口只有三因子＋ADX 盈利，七个模型均未达到年化 4%。新增两年窗口有五个模型盈利，原三因子达到年化 4%。七个模型两个期限的最差盈亏均保持原值。[投资方式](default-methods.json) · [技术因子](default-technical.json) · [接口验收](api-checks.json)

## 回放与复现

工作台的研究设置默认提供 `verified-2026-11-27`。Agent 同查 `/api/v6/backtest/options`、`/api/v6/backtest/replay` 和 `/api/v6/market-data`。原 11 月 26 日版仍由 `/api/v5` 提供，原模拟账户继续由每日账本独立发布。 桌面 1440 像素和手机 390 像素均验证了四只 ETF 行情、逐日回放和页面生成的 Agent 链接。[浏览器结果](browser-checks.json)

```bash
export PYTHONPATH=src:scripts
python scripts/build_recent_results.py --profile verified-2026-11-27 --output /tmp/etf-nov27-reproduced
python -m unittest discover -s tests -p test_nov27_profile.py -v
python scripts/check_trading_workbench.py --base http://10.1.1.120:18766
```
