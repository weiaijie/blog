# 从公开归档复算首 20 个交易日连续性

`--continuity` 使用工作台和 Agent 同一套核验，直接从公开批次恢复各交易日的归档、来源和下一个交易日 08:55 截止。可指定 `--as-of` 查看较早状态。超出已验证公开批次的时点会报错。

| 实际取证截止（北京时间） | 已跟踪 | 已到截止 | 按时合格 |
| --- | ---: | ---: | ---: |
| 11 月 30 日 22:20，公开回看 | 2 | 1 | 1 |
| 12 月 3 日 22:20，最新公开批次 | 5 | 4 | 4 |
| 12 月 4 日 08:55，Ubuntu 和 Agent | 5 | 5 | 5 |

在 12 月 3 日公开截止，公开复算与 Ubuntu 逐字段一致。12 月 3 日交易数据当时仍缺两只 ETF 的份额净值和沪市两融，次日正式补采后五项来源均按时合格。08:55 的直接复算与在线 Agent 逐字段一致。今晨原件已有独立验收包，待 22:20 接入正式批次链。20 个交易日的连续性验收继续积累。[本次逐日对照](verification.json) · [今晨正式补采](../2026-12-04-scheduled-preopen-recapture/README.md)

```bash
export PYTHONPATH=src:scripts
python scripts/audit_observation_repository.py --continuity
python scripts/audit_observation_repository.py --continuity --as-of 2026-11-30T22:20:00.650615+08:00
```
