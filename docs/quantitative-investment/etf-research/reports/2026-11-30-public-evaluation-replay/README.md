# 从 GitHub 复算观察期间的评估

公开批次中的评估可以在观察期内逐字段复算。核对程序从 GitHub 检出的公开目录恢复证据台账，先按请求时点选择可见回执，再按回执内原始评估截止时点计算。计算结果、归档中的报告和预登记协议哈希均须匹配。结题复算使用同一核验逻辑。

在 ETF 项目目录执行，Python 依赖见两份锁定文件。

```bash
PYTHONPATH=src python scripts/audit_observation_repository.py --evaluation
PYTHONPATH=src python scripts/audit_observation_repository.py \
  --evaluation-archive f6cb19d8e2ecf32a1de71799fb91ffc03197f202121f4f3f181375fc44db8c5f \
  --as-of 2026-11-29T20:45:00.975877+08:00
```

`--evaluation` 复算截至公开链尾可见的最新评估。需要核对指定版本时传入归档 SHA256。可用 `--as-of` 模拟更早读取；晚于公开链尾的时间会被拒绝。输出中的 `evaluationEvidence.status=reproduced` 表示复算与归档一致，研究本身的状态仍在 `evaluationEvidence.report.status` 中。

## 实测

截至 11 月 29 日北京时间 22:20，含三批真实生产增量。当天的评估归档于 20:45:00.975877 可见。核验前一微秒按指定 SHA256 查询时返回等待状态，到达归档核验时间即逐字段复算一致。起点为 11 月 28 日，四组各有 0 个成对样本。评估状态为观察中，仍按 120 个成对交易日、至少 2 个样本外季度和含政策组另需 20 个独立事件的原口径积累。

[时点与复算结果](verification.json) · [公开证据目录](../research-observation-publication/catalog.json) · [预登记协议](../../PROTOCOL_OBSERVATION_V1.md)
