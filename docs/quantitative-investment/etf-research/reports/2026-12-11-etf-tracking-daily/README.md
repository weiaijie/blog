# 三只境内 ETF 日频跟踪误差

证监会基金电子披露取得官方单位净值，中证指数取得对应基准的人民币收盘点位。每只基金各有 117 个净值和指数点位，与已核交易日历逐日一致。2025 年 12 月 31 日为期初锚，从 2026 年 1 月 5 日到 6 月 30 日形成 116 个日收益。每只各有一次正式分红，按除息日前净值扣除每份分红后的基数计算该日收益，随后复利连乘。[基金净值原件](tracking-csrc-history/requests.json) · [指数原件](tracking-source-pilot/requests.json) · [分红原件索引](../2026-12-11-etf-official-notices/full-findings.json) · [证监会编报规则第八条](https://fg.amac.org.cn/governmentrules_3854/zcgz_gfxwj/gfxwj_gmjj/gfxwj_gmjj_xxpl/202003/t20200312_24754.html)

| 基金 | 基准 | 半年净值增长 | 半年基准收益 | 取样估计的年化跟踪误差 |
| --- | --- | ---: | ---: | ---: |
| 510500 中证500 ETF | 000905 | 21.87% | 20.97% | 0.5046% |
| 512100 中证1000 ETF | 000852 | 17.11% | 15.99% | 0.4801% |
| 510880 上证红利 ETF | 000015 | −4.26% | −6.00% | 0.8592% |

六个半年净值与基准收益在保留两位小数后均吻合正式中报。日跟踪误差取每日基金净值收益减去基准收益的样本标准差，年化乘以 √252。上证红利 2025 年报披露的 0.059% 属于另一报告期的日跟踪误差。这里用各基金原有价格基准，指数分红如何进入价格基准也会影响收益差和跟踪误差。其余五只候选的独立日频误差继续未知。[正式中报汇总](../2026-12-11-etf-tracking-disclosures/disclosures.json) · [完整计算结果](results.json)

工作台「候选回测准入」和 Agent 的 `/api/v1/research/etf-expansion/qualifications` 显示同一份证据。该项估计使用已公开的事后历史，首发时点未知，计算范围只覆盖 2026 年上半年。候选历史准入仍为七只，单期跟踪误差没有单独设合格门槛。

Ubuntu 对照 26 项扩容接口测试通过。隔离副本完整性核对通过，覆盖 606 份来源清单和 23,184 项不可变条目。首次部署读回时旧行情接口冷启动超时，自动回滚；延长读回等待后重新验证通过。原 18 户、v8 行情、配对比较、纳指旧档、独立研究和工作台入口在部署前后的响应哈希一致，15 个定时器启用状态一致。生产在桌面和两种手机宽度均可查询。[GitHub 原件读回](github-readback.json) · [Ubuntu 读回](deployment.json) · [浏览器回执](browser-live.jsonl)

在 Ubuntu 的项目根目录运行下列命令逐字节复查报告。

```sh
PYTHONPATH=src python -B reports/2026-12-11-etf-tracking-daily/reproduce.py | cmp reports/2026-12-11-etf-tracking-daily/results.json
```
