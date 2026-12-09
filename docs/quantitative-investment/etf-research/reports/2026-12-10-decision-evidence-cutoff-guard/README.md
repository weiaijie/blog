# 盘前回执的证据截止验收

盘前回执在校验归档和文件哈希后，读取已比对哈希的同一份输入字节，检查实际启动、预登记截止及计算时点。每项有值输入的实收和全部依赖就绪都须达到实际证据截止要求。正式决策在 08:52 实际启动时封住当时可用的数据，08:55 是最晚注册截止。输入清单中的可用组根据通过核验的字段重新计算。

| 验收 | 结果 |
| --- | --- |
| 输入与依赖恰好在截止时可用 | 回执及逐日状态接受该样例 |
| 实收晚 1 微秒，归档和哈希完整 | 回执拒绝，逐日状态记为核验失败 |
| 依赖就绪晚 1 微秒，归档和哈希完整 | 回执拒绝，逐日状态记为核验失败 |
| GitHub 第 13 批离线恢复和重新组装 | 8 次正式决策、83 项有值输入及 5 项未知与原记录一致 |
| GitHub 单独保留的两个历史试跑 | 原清单和时钟通过核验，两份都是试跑 |

两个迟到样例在隔离目录构造。[逐次验收结果](verification.json) 记录原归档哈希、实际启动、证据截止和计算时间。历史正式决策中未发现晚到输入。

北京时间 12 月 10 日 00:57 更新 Ubuntu 独立观察和只读看板的回执读取模块。两个入口各通过 8 次正式回执核验，部署前后的三个固定时点 API 返回和账户发布文件按字节核对一致，原 14 个定时器配置及状态对账通过。[运行核验记录](deployment.json)

在项目目录按锁定依赖准备 Python 后运行。

```sh
PYTHONPATH=src:scripts python reports/2026-12-10-decision-evidence-cutoff-guard/reproduce.py
PYTHONPATH=src:scripts:tests python -m unittest test_observation_decision_status test_seal_observation_decision test_observation_labels test_observation_label_status test_train_observation_models test_observation_training_coverage test_observation_repository
```
