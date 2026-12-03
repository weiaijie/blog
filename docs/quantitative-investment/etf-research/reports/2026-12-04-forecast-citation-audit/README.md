# 预测归档的模型组与政策事件复核

评估逐日引用现在逐组匹配实际封存的预测。预测日、归档哈希和模型哈希相同时，也必须确认该组确实产出了预测，并且引用的政策事件 ID 与预测原件逐项相同。结题复算会列出每份预测所支持的比较组。工作台和 Agent 共用的预测核验会从冻结决策重新计算预测分数、模型哈希和事件 ID，并识别与当折训练重复的事件。样本外不同折之间的去重继续使用既定规则。[预测核验](../../scripts/observation_forecast_status.py) · [公开评估复算](../../scripts/audit_observation_repository.py)

隔离验收先封存训练、盘前决策和预测，再从证据包恢复。ETF 和两融两组已产出预测，共用原件只恢复一次。政策组因训练事件重叠被排除，组合组训练样本不足。将同一份有效归档改引为政策组或组合组，或者给 ETF 组附加事件 ID，均拒绝通过。另验证在线查询会把分数相同但事件 ID 不符的预测列为待核验。34 项预测、评估、样本台账和公开复算相关测试通过。当前真实观察仍在初期训练阶段。[验收用例](../../tests/test_seal_observation_forecasts.py)

12 月 4 日北京时间 06:33 人工复查 12 月 3 日沪市两融。三项请求均为 HTTP 200。汇总只返回 12 月 2 日，明细为零行。12 月 3 日同范围成交额为 7,292.69 亿元，融资买入占比仍留空。三份响应与 05:02 的记录逐字节一致。本次为盘前手工取证，实际准入按 08:25、08:34 和 08:55 的正式回执核对。[06:33 请求和原件](../../data/snapshots/20261203T223301Z-fb96bb2f-sse-research-day/requests.json) · [复算结果](../../data/snapshots/20261203T223301Z-fb96bb2f-sse-research-day/result.json) · [交易所两融说明](https://www.sse.com.cn/market/othersdata/margin/detail/)

```bash
export PYTHONPATH=src:scripts:tests
python -m unittest test_seal_observation_forecasts test_observation_sample_ledger test_observation_evaluation_status test_observation_out_of_sample test_observation_repository test_observation_closeout
python scripts/audit_observation_repository.py --evaluation --as-of 2026-12-03T22:20:00.673760+08:00
python scripts/collect_sse_research_day.py --verify data/snapshots/20261203T223301Z-fb96bb2f-sse-research-day
```
