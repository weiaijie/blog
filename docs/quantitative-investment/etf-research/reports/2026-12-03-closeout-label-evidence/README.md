# 结题评估引用的五日标签逐项复算

当评估比较或经济对照引用一份标签时，公开复算会用交易日和归档 SHA256 对照还原出的同一份回执。四组引用同一个日期时只重算一次。标签按它实际计算时的证据截止重新核对开盘、收盘、现金、费用和回撤。完整标签与保留的缺证结果都逐字段比较。不同组引用冲突、归档晚于评估、原始会计结果不一致时，结题停止生成并列明对应日期和归档。

在 ETF 项目目录使用锁定依赖运行。

```bash
export PYTHONPATH=src:scripts
python scripts/audit_observation_repository.py --evaluation
python scripts/build_observation_closeout.py --output ./closeout-verification
```

评估复算和结题结果使用同一核验入口。`labelAudit` 给出已复算次数、完整与缺证数量，以及逐日期的归档和证据截止。结题仍依冻结协议等待观察期和样本门槛。现阶段可持续核对数据覆盖，待评估引用具体标签后再列入复算清单。

## 核验

用截至 12 月 3 日北京时间 22:20 的公开归档复算最新评估，结果仍为观察中，引用标签为 0。用同一批行情和开盘原件做隔离演练，模拟复算一份因第五天收盘证据缺失而保留的标签。两组引用同一份归档，原样重算一次。将评估时点移到该隔离归档就绪前 1 微秒时，复算拒绝该引用。回归用例另核对完整标签的引用、重复引用与不同组引用冲突。

[核验记录](verification.json) · [逐日标签复算](../2026-12-03-public-five-session-label-replay/README.md) · [研究协议](../../PROTOCOL_OBSERVATION_V1.md)
