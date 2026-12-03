# 结题报告的入样和费用复核

从 GitHub 已公开的七个批次恢复至北京时间 2026 年 12 月 3 日 22:20。四份正式盘前决策仍处于首个训练阶段，四个比较的样本外成对日期均为 0。首个五日标签最早在 12 月 4 日 16:00 后具备核验条件。结题周年为 2027 年 11 月 28 日。以这批公开证据运行结题工具，得到 `observation_in_progress`，未生成结题文件。[本次复核凭证](verification.json)

逐日复核从已纳入的日期重新计算每组距离 120 个成对日期和 2 个样本外季度的实际缺口。含政策组另外计算距 20 个经过去重的独立事件的缺口。纳入行同时核对档案哈希、样本外区间、持有期末日、实际预测和标签就绪时间。预测晚于该日 08:55 或标签晚于本次评估截止时拒绝纳入。使用隔离样例验证了晚 1 微秒、同一事件 ID 跨日出现、持有期未结束、缺归档、重复日期和缺口数不符的情形。[冻结预登记](../../PROTOCOL_OBSERVATION_V1.md) · [原逐日证据](../2026-12-04-study-sample-ledger/README.md)

结题报告将四组各自的实际数量和缺口放在同一张表。非重叠窗口经济对照逐行展示低费、基准费和高费，列出收益、回撤、佣金、滑点、期末可用现金以及有未成交的窗口数。部分窗口缺现金证据时显示可核验期数，全部缺证时显示待核验。费用表通过隔离样例验收，真实样本外结果仍需在正式评估到期后生成。

```bash
export PYTHONPATH=src:scripts:tests
python -m unittest test_observation_sample_ledger test_observation_closeout test_observation_evaluation_status test_observation_experiment
python scripts/audit_observation_repository.py --sample-ledger --as-of 2026-12-03T22:20:00.673760+08:00
scratch=$(mktemp -d)
python scripts/build_observation_closeout.py --output "$scratch/closeout"
```
