# 五日标签验收核对所引用的公开归档

夜间发布用 `--require-preseal-match` 核验现行第二版对账时，所引用的独立批次要与已验收的归档链一致。工具核对批次清单哈希、实际证据截止和封存时间，并按该批次的截止重放盘前决定和开盘回执，确认当时已有这两类原件、正式标签尚不可见。归档核验失败时，严格模式退出码为 2，JSON 保留具体原因和原本的账目比较结果。

用 12 月 3 日入场的第四个正式五日标签和原夜间发布候选验收。原文件以及三个仅用于验证的副本均比较了 6 个配置与费档和 36 条权益标记。[原候选](../2026-12-09-night-publication/preparation.json) · [原对账](../2026-12-09-forward-publication/preseal.json) · [本轮验收](verification.json)

| 引用情况 | 严格验收退出码 | 结果 |
| --- | ---: | --- |
| 原对账所用的第 12 批 | 0 | 引用、截止和原件一致 |
| 批次清单哈希不存在 | 2 | `preseal_public_prefix_unknown` |
| 批次真实，填入的证据截止与回执不一致 | 2 | `preseal_public_prefix_cutoff_mismatch` |
| 引用入场前的真实批次 | 2 | `preseal_public_prefix_decision_mismatch` |

12 月 4 日入场的第五窗已核对两只 ETF 开盘及前四个持有日收盘。12 月 10 日末日收盘最早 16:00 后进入核验，正式标签继续按 20:15 运行回执查验。当前收益与回撤为空。15 项发布与封存前对账测试和项目完整性检查通过。

```bash
export PYTHONPATH=src:scripts
python scripts/prepare_research_release.py \
  --verify-prepared reports/2026-12-09-night-publication/preparation.json \
  --preseal-expectation reports/2026-12-09-forward-publication/preseal.json \
  --require-preseal-match
```
