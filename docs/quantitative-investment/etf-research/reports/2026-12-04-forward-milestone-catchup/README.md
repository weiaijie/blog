# 前瞻账户周年估值与跨日补发

到期估值仍取周年日或其后第一个已核验交易日。现在核验首份覆盖该日期的正式发布。若同一批次补了多个交易日，以该批次的实际发布时间为可见边界，并把收益、费用和回撤恢复截到周年估值日。报告保留周年估值日、承载它的检查点末日、发布时间和原归档哈希。后续读取时与首份账本前缀核对，出现差异则阻断。[账户复盘工具](../../scripts/forward_milestones.py) · [预登记账户口径](../../PROTOCOL_V1.md)

隔离验收用真实 11 月 25 日、27 日检查点演练连续补入 11 月 26 日与 27 日。把 26 日作为测试估值终点。封存前一微秒没有到期结果，封存时按 26 日收盘给出 18 户指标。基准费用 50/50 组合在 27 日账本中已回到前高，截至 26 日的复盘仍显示尚未恢复。两日合并发布为隔离测试，原生产回执按实际日期保存。[回归用例](../../tests/test_forward_milestones.py)

正式检查点目前覆盖至 12 月 3 日，含 21 个收盘估值日、20 个收益区间。基准费用 50/50 组合累计净收益 +0.16988%，最大收盘回撤 2.25135%，模拟交易成本 89.72 元。6、12、24 个月的日历周年分别为 2027-05-05、2027-11-05、2028-11-05，具体交易日待相应年度日历核验，长期年化等待到期。[实际检查点复算](verification.json)

```bash
export PYTHONPATH=src:scripts:tests
python -m unittest test_forward_milestones test_audit_forward_ledger test_session_transition test_observation_inputs test_observation_closeout
python scripts/forward_milestones.py --observed-at 2026-12-03T22:20:00.673760+08:00
```
