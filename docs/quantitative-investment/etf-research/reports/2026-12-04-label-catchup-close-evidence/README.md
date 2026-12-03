# 五日标签核验补发批次中的收盘

持有期某日缺少单独发布时，五日标签可以检查首份覆盖该交易日的正式账户补发。该日须在新浪、搜狐已准入的独立日历序列内，还必须存在于两只 ETF 的上交所日线，并逐项对上开高低收。整批末日继续核对官方收盘快照。补发证据按该批次的实际完成时间才可用，证据记录同时列出该批次末日。重建单日输入时剔除之后的行情和以后公告的事件。[收盘核验入口](../../scripts/observation_price_inputs.py) · [冻结五日协议](../../PROTOCOL_OBSERVATION_V1.md)

盘前锚定收盘继续按当时封存的证据查找。新标签记录取证版本，旧标签依原口径复算。开盘限制、分红版本对账、五日持有和费用都沿用登记口径，缺少相应证据仍保留缺证状态。[标签和独立权益复算](../../scripts/observation_label_accounting_audit.py)

用 2026 年 11 月 23 日公开发布的原始三源行情，在隔离目录演练包含 11 月 20 日的两日补发。封存前一微秒仍无该日证据。封存时，两只 ETF 在 11 月 20 日的四个行情字段都与原单日发布相同。移除该日的交易所日线条目会使核验失败。测试用的合并回执仅用于演练。[实际原件的回归用例](../../tests/test_observation_label_catchup.py)

截至 12 月 3 日的正式公开批次仍可重算首个五日窗口的前四个收盘。第五个收盘和正式标签属于 12 月 4 日实际定时流程。[截至原时点的复算凭证](verification.json)

```bash
export PYTHONPATH=src:scripts:tests
python -m unittest test_observation_label_catchup test_observation_label_readiness test_observation_labels test_observation_label_status test_observation_repository test_observation_inputs test_exchange_calendar test_observation_closeout
python scripts/audit_observation_repository.py --label-accounting 2026-11-30 --as-of 2026-12-03T22:20:00.673760+08:00
```
