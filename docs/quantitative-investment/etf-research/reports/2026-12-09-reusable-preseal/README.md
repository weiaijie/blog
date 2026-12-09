# 五日窗口封存前对账

封存前对账可指定任意入场交易日、已发布的独立证据链末端哈希和收盘证据的实际查询时点。脚本从公开档案恢复盘前输入和已核验的开盘回执，再用准入日线、分红、订单、现金和费用逐项复算。可完整复算时输出两种配置、三档费用的逐日权益，供夜间发布验收与正式标签逐项比较。

| 对照场景 | 实测结果 |
| --- | --- |
| 11 月 30 日入场，按 12 月 4 日 17:10 口径重建 | 与公开正式标签的入场、开盘、行情版本完全一致，6 个费用与配置组合、36 条权益标记逐项相符。 |
| 12 月 3 日入场，读取 12 月 9 日 15:51 的原时点 | 4 个收盘已经核验，末日状态为 `before_close_check`，五日净收益与回撤留空。 |
| 12 月 3 日入场，读取 12 月 9 日 16:01:16 的原时点 | 已进入到期核验期。只缺末日日线的准入证据，`price_evidence_not_ready` 保留，五日净收益与回撤继续留空。 |
| 公开证据截止在查询时点之后 | 拒绝选用那批证据。 |
| 所选公开链中已有正式标签 | 返回正式标签的归档引用，供现有复算入口核对。 |

运行时使用同一份冻结协议和原有行情准入。报告里的 `marketAsOf` 是行情证据查询时点，`marketEvidenceAvailableAt` 是所用日线证据的实际就绪时点。两者可用于事后复算。正式标签和真实封存时间由夜间归档提供。

Ubuntu 干净环境的 642 项 Python 测试通过，其中新增三项覆盖公开证据时点、正式标签已存在和末日行情缺证。

## 复现首期对账

```bash
export PYTHONPATH=src:scripts
python scripts/build_observation_preseal.py --entry 2026-11-30 \
  --market-as-of 2026-12-04T17:10:15.545438+08:00 \
  --publication-manifest 42ca8d181cce99bcf5080f61abf0241c631214a7b4fda306446c0813265ce4d1 \
  > "$ETF_PRESEAL_NEW_FILE"
python scripts/audit_observation_repository.py --label-accounting 2026-11-30 \
  --preseal-expectation "$ETF_PRESEAL_NEW_FILE"
```

若收盘已有正式准入而独立夜间批次尚待导出，可通过 `--price-project` 只读接入 Ubuntu 的当前行情版本，盘前和开盘证据仍以指定公开批次为准。仅在生成结果为 `verified_preseal_comparison` 时，将该文件交给[夜间发布验收](../2026-12-04-release-preseal-accounting/README.md)。
