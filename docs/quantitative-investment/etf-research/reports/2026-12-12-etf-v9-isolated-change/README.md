# v9 同起点比较预验收

在隔离 Ubuntu 复算了 v7 至 v8 的既有比较。重建的 JSON 为 61,930 字节，与 Git 已封存报告逐字节一致。SHA256 为 `fc21c1ca5f661a5ecb63b0246b62350e70a16c82229a7f0bca723259db23ce86`。七个模型和四个基准各新增一个一年、一个两年到期窗口，共 22 个。既有样本、达标变化、最差盈亏、停牌拦单与两个未满期正对照都由原输出核对。 [原比较报告](../2026-12-11-dec10-version-change/comparison.json)

北京时间 2026 年 12 月 12 日 03:29:27 实际运行 v9 比较入口，返回 `awaiting_scheduled_registration`。当时预定登记为 08:15，回执与就绪时间均为空，输出目录未生成。只有正式定时回执、对应的候选与默认报告、同一登记后的公告刷新均复验通过，才会独立封存比较。 [登记前证据](../2026-12-12-expansion-register-readiness/README.md) · [隔离默认报告](../2026-12-12-etf-v9-isolated-defaults/README.md)

比较复用原本金、配比、费用、周年日和执行规则。先检查旧区间日历、未复权原价、量额输入、分红和开盘规则一致，再用相同起点核对新增到期窗口。停牌反事实只移除本版标普ETF当天开盘限制，其他历史限制继续适用。反事实以日线开盘价建模，真实可成交价和数量保留未知。未满期停牌正对照单列。

```bash
PYTHONPATH=src python -B scripts/prepare_etf_v9_change.py --verify-v8

PYTHONPATH=src python -B scripts/prepare_etf_v9_change.py \
  --candidate "$SEALED_CANDIDATE" --defaults "$SEALED_DEFAULTS" \
  --notice-refresh "$SEALED_NOTICE_REFRESH" --output "$NEW_COMPARISON_DIRECTORY"
```

隔离包中的 `change.json` 同时绑定定时登记、候选、默认报告、登记后的公告回执和比较文件的 SHA256。候选包的研究准入和工作台发布字段均为 `false`。
