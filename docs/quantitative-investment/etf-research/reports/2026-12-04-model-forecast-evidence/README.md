# 样本外模型和预测的公开归档与复算

夜间证据导出按各类回执实际使用的字段登记就绪时间。模型使用 `modelSealedAt`，预测使用 `forecastSealedAt`，历史各类回执继续按原时点校验。旧导出读取通用字段，遇到首份模型或预测时会中断。本次沿用原始回执和增量归档边界。

公开评估复算按日期和归档 SHA256 查找被引用的预测，重算封存预测值及其政策事件排除。每份被引用的模型从恢复出的盘前决策和五日标签重建训练样本，与原封存的准入、排除、输入、结果和配对拟合对照。恢复时使用模型当时的检查时点，只有折开始前就绪的标签进入训练。在结题 JSON 中，`forecastAudit` 列出逐日预测和模型归档、训练截止、纳入及排除日期数量和各组训练日数。

```bash
export PYTHONPATH=src:scripts
python scripts/audit_observation_repository.py --evaluation
python scripts/build_observation_closeout.py --output ./closeout-verification
```

## 核验

- 隔离测试用 42 条受控训练样例生成模型、盘前输入和预测的封存原件，再按就绪时点导出两批、合并并恢复。模型、预测各自就绪前 1 微秒均不得见，实际就绪时纳入。两组引用同一个预测时只复算一次。隔离测试模拟一条训练记录缺证，模型复算因与封存样本不一致而拒绝通过。
- 生产公开链覆盖截至 12 月 3 日北京时间 22:20。评估处于观察期，正式引用的模型、预测和五日标签均为 0。首个五日窗口的最后一个交易日为 12 月 4 日。
- Ubuntu 夜间导出脚本已替换并通过七批在用归档的只读审计。下次正式导出仍排在 12 月 4 日 22:20。

[核验明细](verification.json) · [五日标签复算](../2026-12-03-closeout-label-evidence/README.md) · [预登记协议](../../PROTOCOL_OBSERVATION_V1.md)
