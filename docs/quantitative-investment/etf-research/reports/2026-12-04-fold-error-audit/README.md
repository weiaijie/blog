# 逐季度复核样本外误差

结题报告按预登记的三个样本外季度列出各组的成对日期、日历可容纳窗口、基线和扩展模型的净收益 MAE、最大回撤 MAE，以及配对误差差值。每个成对日期从已复算的预测封存和基准费用 50/50 五日标签读取原值。各折按成对日期数加权，独立核对已封存的两项总体 MAE。缺少原件、日期不匹配或汇总对不上时拒绝导出结题结果。未达统计门槛的比较继续只显示样本和缺口，零样本季度的误差留空。[冻结协议](../../PROTOCOL_OBSERVATION_V1.md) · [误差复核实现](../../scripts/observation_fold_errors.py)

用 166 个成对日、三个季度的合成数据验收。全量增量的收益误差在第一和第三折分别降低 1 个百分点，第二折增加 3 个百分点。汇总及原区块区间按冻结程序核对，主要检验结论为「未证实改善」。政策组虽有 166 个成对日，只有 19 个独立事件，仍然判为样本不足。另用不等折样本数和一个空折检查加权和缺值。合成证据与生产台账分开。[合成验收结果](verification.json) · [回归用例](../../tests/test_observation_closeout.py)

实际公开链截至 12 月 3 日 22:20 的七个批次可完整恢复并复算。当时仍在初期训练阶段，尚无样本外成对预测，逐季度误差表未生成。[正式研究进度](../2026-12-04-evaluation-schedule/README.md)

```bash
export PYTHONPATH=src:scripts:tests
python -m unittest test_observation_closeout test_observation_out_of_sample test_observation_experiment test_observation_repository test_seal_observation_forecasts test_observation_sample_ledger
python scripts/audit_observation_repository.py --evaluation --as-of 2026-12-03T22:20:00.673760+08:00
```
