# 夜间发布的五日标签严格核验

夜间候选完成独立会计复算后，可用 `--require-preseal-match` 检查正式五日标签。命令退出码为 0 时，选中的封存前结果已与正式标签匹配。公开证据截止尚早、正式标签或输入缺失、证据版本变化、数值有差异时，退出码为 2，同时保留 `presealComparison` 的完整 JSON 诊断。日间检查早期候选时，可继续使用普通核验模式读取这些状态。

用 12 月 9 日下午实际验收的 266 个候选文件演练，原账户已进至 12 月 9 日，独立证据仍截止前一晚 22:20。[该候选的原准备回执](preparation.json) · [退出码与比较回执](verification.json)

| 核验场景 | 退出码 | 实际输出 |
| --- | ---: | --- |
| 12 月 2 日入场的正式标签与独立复算匹配 | 0 | 6 个配置与费用情景、36 条权益标记匹配 |
| 同一结果的副本中把基准费股债各半应收分红加 0.01 元 | 2 | 明确定位应收分红差异，36 条权益标记仍匹配 |
| 严格核验 12 月 3 日入场，但当日收盘证据晚于候选独立截止 | 2 | `preseal_evidence_after_cutoff` |
| 对同一个较早候选做普通诊断 | 0 | 同一截止不足原因仍可读取 |

Ubuntu 完整回归 648 项通过。命令级测试另覆盖未取得正式标签、未提供预期文件和保留诊断的普通模式。

在本报告所在 Git 提交上可重放已匹配的 12 月 2 日入场标签。

```bash
export PYTHONPATH=src:scripts
python scripts/build_observation_preseal.py --entry 2026-12-02 \
  --market-as-of 2026-12-08T09:10:16.084589+00:00 \
  --publication-manifest 4872bbb51ab0c0f8dc73f69a78f0f9499da77e98e11e5a2ed6b55a8ff95df04b \
  > "$ETF_PRESEAL_CHECK"
python scripts/prepare_research_release.py \
  --verify-prepared reports/2026-12-09-release-preseal-gate/preparation.json \
  --preseal-expectation "$ETF_PRESEAL_CHECK" --require-preseal-match
```

用于 12 月 3 日入场窗口的封存前结果已从 GitHub 读回。正式夜间标签和导出按 Ubuntu 原排程核对。[第四窗独立复算](../2026-12-09-forward-publication/preseal.json)

从公开链重放 12 月 8 日 20:45 评估，输出与原归档一致。四组的正式样本外成对日期仍为 0，按既定的 120 日和两个样本外季度积累，含政策两组另有 20 个独立事件的门槛。[公开评估复现](../2026-11-30-public-evaluation-replay/README.md)

```bash
export PYTHONPATH=src:scripts
python scripts/prepare_research_release.py --project "$ETF_CANDIDATE" \
  --verify-prepared "$ETF_DELTA/preparation.json" --spool "$ETF_EXPORT_SPOOL" \
  --label-journal "$ETF_LABEL_JOURNAL" \
  --preseal-expectation reports/2026-12-09-forward-publication/preseal.json \
  --require-preseal-match
```
